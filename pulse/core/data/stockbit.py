"""Stockbit API client for broker flow data."""

import base64
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from pulse.core.config import settings
from pulse.core.models import (
    AccDistType,
    BandarDetector,
    BrokerSummary,
    BrokerTransaction,
    BrokerType,
)
from pulse.utils.constants import BROKER_CODES, BROKER_TYPES
from pulse.utils.logger import get_logger

log = get_logger(__name__)

# FIOS: token baru hanya dikunci ("LOCKED") bila lolos probe API Stockbit
# dan sisa masa berlakunya masih >= ambang ini (default 3 jam).
TOKEN_MIN_HOURS = float(os.getenv("FIOS_TOKEN_MIN_HOURS", "3"))
TOKEN_VERIFY_CACHE_S = 600.0
# Token harian: LOCKED tidak boleh hilang 30 menit setelah probe.
LOCK_VERIFY_MAX_AGE_S = float(os.getenv("FIOS_LOCK_VERIFY_MAX_AGE_S", str(24 * 3600)))
RS256_SIGNATURE_LEN = 342


def normalize_broker_ticker(ticker: str) -> str:
    """Kode emiten Stockbit: uppercase, tanpa suffix .JK."""
    return str(ticker or "").upper().strip().removesuffix(".JK")


class StockbitClient:
    """Client for Stockbit API to fetch broker summary data."""

    _last_status_code: int = 200
    _verify_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def __init__(
        self,
        secrets_file: Path | None = None,
        auth_state_file: Path | None = None,
    ):
        """
        Initialize Stockbit client.

        Args:
            secrets_file: Path to secrets.json with access token
            auth_state_file: Path to auth_state.json with cookies
        """
        self.base_url = settings.stockbit.api_base_url
        self.secrets_file = secrets_file or (settings.base_dir / settings.stockbit.secrets_file)
        self.auth_state_file = auth_state_file or (
            settings.base_dir / settings.stockbit.auth_state_file
        )
        self._token: str | None = None
        self._token_loaded_at: float | None = None
        self._disk_cache = None
        self.last_status_code: int | None = None
        self.last_error_reason: str | None = None

    @property
    def disk_cache(self):
        """Disk-based cache for immutable past daily broker summaries."""
        if self._disk_cache is None:
            from pulse.core.data.cache import DataCache
            self._disk_cache = DataCache()
        return self._disk_cache

    @staticmethod
    def clean_and_repair_token(token: str | None) -> str | None:
        """Normalisasi token: buang prefix Bearer/kutip/whitespace.

        TIDAK pernah menambah karakter pada signature: signature yang terpotong
        tidak bisa "diperbaiki" dengan menambah 'w' (merusak tanda tangan dan
        memicu HTTP 401). Token cacat ditolak oleh verify_token().
        """
        if not token:
            return None
        token = str(token).strip().strip('"').strip("'").strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        token = token.replace("\r", "").replace("\n", "").replace(" ", "").replace("\t", "")
        return token or None

    def _read_authoritative_token(self) -> str | None:
        """Baca token resmi dari secrets.json (utama) lalu env (fallback).

        TIDAK menulis file dan TIDAK memanggil load_dotenv(override=True).
        Dipakai ulang oleh _load_token() dan deteksi rotasi di property token()
        agar klien lama tidak terus memakai token yang sudah dicabut.
        """
        file_token = None
        if self.secrets_file.exists():
            try:
                with open(self.secrets_file) as f:
                    file_token = self.clean_and_repair_token(
                        (json.load(f) or {}).get("access_token")
                    )
            except Exception as e:
                log.debug(f"Could not read secrets file: {e}")

        env_token = self.clean_and_repair_token(os.getenv("STOCKBIT_TOKEN"))
        return file_token or env_token

    def _load_token(self) -> str | None:
        """Muat token dari secrets.json (rujukan utama) atau .env (fallback)."""
        selected_token = self._read_authoritative_token()
        if not selected_token:
            log.warning(f"No token found. Set STOCKBIT_TOKEN env var or create {self.secrets_file}")
            return None

        expiry = self.get_token_expiry(selected_token)
        self._token = selected_token
        self._token_loaded_at = time.time()
        os.environ["STOCKBIT_TOKEN"] = selected_token

        # Jangan menyentuh _last_status_code di sini. Membaca status oleh
        # endpoint hanya boleh melaporkan hasil request, bukan mereset sinyal
        # HTTP 401 dari request broker yang baru saja gagal.
        if expiry is not None and expiry <= datetime.now():
            log.warning(f"Stockbit token is expired (expired at {expiry})")
        return self._token

    def _save_token(self, token: str, metadata: dict | None = None) -> None:
        """Simpan token beserta metadata lock (opsional) ke secrets.json."""
        self.secrets_file.parent.mkdir(parents=True, exist_ok=True)

        payload: dict[str, Any] = {"access_token": token, "updated_at": time.time()}
        if metadata:
            payload.update(metadata)
        with open(self.secrets_file, "w") as f:
            json.dump(payload, f)

        self._token = token
        self._token_loaded_at = time.time()
        os.environ["STOCKBIT_TOKEN"] = token
        log.info(f"Token saved to {self.secrets_file}")

    def set_token(self, token: str, save: bool = True, metadata: dict | None = None) -> bool:
        """Set access token manually.

        Args:
            token: JWT access token from Stockbit
            save: Whether to save to secrets file (default True)
            metadata: Info lock (fingerprint/verified_at/locked/expires_at)

        Returns:
            True if token is valid and set successfully
        """
        token = self.clean_and_repair_token(token)
        if not token or not token.startswith("eyJ") or len(token.split(".")) != 3:
            log.error("Invalid token format. Token should be a complete JWT starting with 'eyJ'")
            return False

        StockbitClient._last_status_code = 200

        expiry = self.get_token_expiry(token)
        if expiry and expiry <= datetime.now():
            log.error(f"Token is expired (expired at {expiry})")
            return False

        self._token = token
        self._token_loaded_at = time.time()
        os.environ["STOCKBIT_TOKEN"] = token

        if save:
            self._save_token(token, metadata=metadata)

        if expiry:
            hours_left = (expiry - datetime.now()).total_seconds() / 3600
            log.info(f"Token set successfully. Valid for {hours_left:.1f} hours")
        else:
            log.info("Token set successfully")

        return True

    def get_token_expiry(self, token: str = None) -> datetime | None:
        """Get token expiry datetime.

        Args:
            token: JWT token to check (uses current token if None)

        Returns:
            Expiry datetime or None if cannot parse
        """
        token = token or self._token
        if not token:
            return None

        try:
            parts = token.split(".")
            if len(parts) != 3:
                return None

            payload = parts[1]
            # Add padding if needed
            padding = 4 - len(payload) % 4
            if padding != 4:
                payload += "=" * padding

            decoded = base64.urlsafe_b64decode(payload)
            claims = json.loads(decoded)

            exp = claims.get("exp")
            if exp:
                return datetime.fromtimestamp(exp)
            return None
        except Exception:
            return None

    def get_token_status(self) -> dict:
        """Get current token status.

        Returns:
            Dict with token status info
        """
        if not self.token:
            return {
                "has_token": False,
                "source": None,
                "is_valid": False,
                "expires_at": None,
                "hours_remaining": None,
            }

        # Determine source
        env_token = os.getenv("STOCKBIT_TOKEN")
        source = "environment" if env_token and env_token == self._token else "file"

        expiry = self.get_token_expiry()
        # Validitas token ditentukan oleh JWT itu sendiri, bukan status HTTP
        # global dari request lain di thread yang sama.
        is_valid = expiry is None or expiry > datetime.now()
        hours_remaining = None
        if expiry:
            hours_remaining = (expiry - datetime.now()).total_seconds() / 3600

        return {
            "has_token": True,
            "source": source,
            "is_valid": is_valid,
            "expires_at": expiry,
            "hours_remaining": hours_remaining,
        }

    @staticmethod
    def token_fingerprint(token: str) -> str:
        """Sidik jari token (8 hex SHA-256) untuk pembuktian tanpa membocorkan token."""
        return hashlib.sha256(token.encode("utf-8")).hexdigest()[:8]

    @classmethod
    def verify_token(cls, raw_token: str, probe: bool = True) -> dict[str, Any]:
        """Validasi format + expiry + probe live ke API Stockbit.

        Fungsi ini TIDAK menulis file. Lock hanya boleh muncul bila ok=True.
        """
        result: dict[str, Any] = {
            "ok": False,
            "reason": None,
            "message": "",
            "token": None,
            "fingerprint": None,
            "expires_at": None,
            "hours_remaining": None,
        }

        def fail(reason: str, message: str) -> dict[str, Any]:
            result.update({"reason": reason, "message": message})
            return result

        token = cls.clean_and_repair_token(raw_token)
        if not token or "..." in token or "*" in token or not token.startswith("eyJ"):
            return fail("BAD_FORMAT", "Token kosong/tersamar. Tempel JWT lengkap dari Stockbit.")

        parts = token.split(".")
        if len(parts) != 3 or any(not part for part in parts):
            return fail("BAD_FORMAT", "Format JWT tidak lengkap (harus 3 bagian).")

        def pad(value: str) -> str:
            return value + "=" * (-len(value) % 4)

        try:
            header = json.loads(base64.urlsafe_b64decode(pad(parts[0])))
            claims = json.loads(base64.urlsafe_b64decode(pad(parts[1])))
        except Exception:
            return fail("BAD_FORMAT", "Token tidak bisa dibaca (salah ketik / terpotong).")

        if not isinstance(header, dict) or header.get("alg") != "RS256":
            return fail("BAD_FORMAT", "Header token bukan RS256.")
        if not isinstance(claims, dict) or not isinstance(claims.get("exp"), (int, float)):
            return fail("BAD_FORMAT", "Klaim 'exp' tidak ditemukan di token.")
        if len(parts[2]) < RS256_SIGNATURE_LEN:
            return fail(
                "BAD_FORMAT",
                f"Signature terpotong ({len(parts[2])} char). Salin ulang token lengkap.",
            )

        expiry = datetime.fromtimestamp(float(claims["exp"]))
        hours = (expiry - datetime.now()).total_seconds() / 3600
        result.update(
            {
                "token": token,
                "fingerprint": cls.token_fingerprint(token),
                "expires_at": expiry,
                "hours_remaining": hours,
            }
        )

        if hours <= 0:
            return fail("TOKEN_EXPIRED", "Token sudah kedaluwarsa.")
        if hours < TOKEN_MIN_HOURS:
            return fail(
                "TOKEN_TOO_SHORT",
                f"Token tinggal {hours:.1f} jam (minimum {TOKEN_MIN_HOURS:.0f} jam).",
            )

        cached = cls._verify_cache.get(result["fingerprint"])
        if cached and (time.time() - cached[0]) < TOKEN_VERIFY_CACHE_S and cached[1].get("ok"):
            result.update({"ok": True, "message": "Terverifikasi (cache)."})
            return result

        if probe:
            headers = {
                "Authorization": f"Bearer {token}",
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                "Origin": "https://stockbit.com",
                "Referer": "https://stockbit.com/",
            }
            url = f"{settings.stockbit.api_base_url}/keystats/BBCA"
            try:
                with httpx.Client(timeout=10.0) as client:
                    response = client.get(url, headers=headers)
                code = response.status_code
            except Exception as e:
                cls._verify_cache[result["fingerprint"]] = (
                    time.time(),
                    {"ok": False, "reason": "VERIFY_FAILED"},
                )
                return fail("VERIFY_FAILED", f"Tidak bisa menghubungi Stockbit: {type(e).__name__}")

            if code in (401, 403):
                cls._verify_cache[result["fingerprint"]] = (
                    time.time(),
                    {"ok": False, "reason": "TOKEN_REJECTED"},
                )
                return fail("TOKEN_REJECTED", f"Stockbit menolak token (HTTP {code}).")
            if code == 429:
                return fail("RATE_LIMITED", "Stockbit membatasi permintaan. Coba beberapa saat lagi.")
            if code != 200:
                return fail("VERIFY_FAILED", f"Verifikasi gagal (HTTP {code}).")

        cls._verify_cache[result["fingerprint"]] = (time.time(), {"ok": True})
        result.update({"ok": True, "message": "Token terverifikasi."})
        return result

    def get_lock_status(self) -> dict[str, Any]:
        """Lock hanya aktif bila token terverifikasi dan sisa >= TOKEN_MIN_HOURS."""
        base: dict[str, Any] = {
            "locked": False,
            "reason": "NO_TOKEN",
            "fingerprint": None,
            "verified_at": None,
            "expires_at": None,
            "hours_remaining": None,
        }
        token = self.token
        if not token:
            return base

        fingerprint = self.token_fingerprint(token)
        expiry = self.get_token_expiry(token)
        hours = (expiry - datetime.now()).total_seconds() / 3600 if expiry else None
        base.update({"fingerprint": fingerprint, "expires_at": expiry, "hours_remaining": hours})

        metadata: dict[str, Any] = {}
        try:
            if self.secrets_file.exists():
                with open(self.secrets_file) as f:
                    metadata = json.load(f) or {}
        except Exception:
            metadata = {}

        if not metadata.get("locked") or metadata.get("fingerprint") != fingerprint:
            base["reason"] = "NOT_LOCKED"
            return base
        if hours is None:
            base["reason"] = "EXPIRY_UNKNOWN"
            return base
        if hours < TOKEN_MIN_HOURS:
            base["reason"] = "TOKEN_TOO_SHORT"
            return base

        verified_at = metadata.get("verified_at")
        if not isinstance(verified_at, (int, float)):
            base["reason"] = "VERIFY_STALE"
            return base
        if time.time() - verified_at > LOCK_VERIFY_MAX_AGE_S:
            base["reason"] = "VERIFY_STALE"
            return base
        if getattr(StockbitClient, "_last_status_code", 200) == 401:
            base["reason"] = "TOKEN_REJECTED"
            return base

        base.update({"locked": True, "reason": None, "verified_at": verified_at})
        return base

    @property
    def token(self) -> str | None:
        """Get current access token, auto-reloading saat sumber berubah."""
        if not self._token:
            self._load_token()
            return self._token

        expiry = self.get_token_expiry(self._token)
        if expiry and expiry <= datetime.now():
            log.debug("Cached Stockbit token has expired. Reloading...")
            self._load_token()
            return self._token

        # Token harian bisa dicabut sebelum klaim exp lokal lewat. Bandingkan
        # sidik jari sumber resmi, bukan hanya waktu kedaluwarsa lokal.
        authoritative = self._read_authoritative_token()
        if (
            authoritative
            and self.token_fingerprint(authoritative)
            != self.token_fingerprint(self._token)
        ):
            log.debug("Stockbit token fingerprint changed. Reloading...")
            self._load_token()
        return self._token

    @property
    def is_authenticated(self) -> bool:
        """Check if we have a valid token."""
        return self.token is not None

    def _get_headers(self) -> dict[str, str]:
        """Get request headers with authorization."""
        return {
            "Authorization": f"Bearer {self.token}",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Origin": "https://stockbit.com",
            "Referer": "https://stockbit.com/",
        }

    def _parse_accdist(self, value: str) -> AccDistType:
        """Parse accumulation/distribution string."""
        value_lower = value.lower() if value else ""

        if "small acc" in value_lower:
            return AccDistType.SMALL_ACC
        elif "small dist" in value_lower:
            return AccDistType.SMALL_DIST
        elif "acc" in value_lower:
            return AccDistType.ACCUMULATION
        elif "dist" in value_lower:
            return AccDistType.DISTRIBUTION
        else:
            return AccDistType.NEUTRAL

    def _parse_broker_type(self, broker_code: str, raw_type: str | None = None) -> BrokerType:
        """
        Determine broker type.
        Wajib akurat: Broker ritel massal seperti YP, BQ, KK, DR, RG, PD, XC, AZ, KI, XL
        TIDAK boleh diklasifikasikan sebagai Asing/Smart Money, melainkan Ritel/Lokal.
        Big Fund Asing murni: AK, BK, ZP, YU, AI, RX, KZ, CS, MS, BB, ML.
        """
        code = broker_code.upper().strip()
        from pulse.utils.constants import MAJOR_BROKERS, BROKER_TYPES

        # Jika ada di list eksplisit BIG FUND ASING
        if code in MAJOR_BROKERS.get("FOREIGN_BIG", []):
            return BrokerType.ASING

        # Jika ada di list eksplisit RETAIL atau LOCAL
        if code in MAJOR_BROKERS.get("RETAIL", []) or code in MAJOR_BROKERS.get("LOCAL_BIG", []):
            return BrokerType.LOKAL

        if code in BROKER_TYPES:
            return BrokerType(BROKER_TYPES[code])

        if raw_type:
            if "asing" in raw_type.lower():
                # Filter pengaman: jika bursa memberi label asing tapi aslinya sekuritas ritel / lokal market maker
                if code in ("YP", "BQ", "KK", "DR", "RG", "AZ", "XA", "HD", "AG", "CP", "DU", "GI"):
                    return BrokerType.LOKAL
                return BrokerType.ASING
            elif "lokal" in raw_type.lower():
                return BrokerType.LOKAL

        return BrokerType.UNKNOWN

    def _clean_number(self, value: Any) -> float:
        """Clean and convert number from API response."""
        if value is None:
            return 0.0
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return 0.0
        return 0.0

    def _parse_broker_transaction(
        self, data: dict[str, Any], is_buyer: bool = True
    ) -> BrokerTransaction:
        """Parse broker transaction data."""
        broker_code = data.get("netbs_broker_code", "")
        raw_type = data.get("type")

        if is_buyer:
            buy_lot = int(self._clean_number(data.get("blot", 0)))
            buy_value = self._clean_number(data.get("bval", 0))
            sell_lot = 0
            sell_value = 0.0
        else:
            buy_lot = 0
            buy_value = 0.0
            sell_lot = abs(int(self._clean_number(data.get("slot", 0))))
            sell_value = abs(self._clean_number(data.get("sval", 0)))

        net_lot = buy_lot - sell_lot
        net_value = buy_value - sell_value

        return BrokerTransaction(
            broker_code=broker_code,
            broker_name=BROKER_CODES.get(broker_code) or f"{broker_code} Sekuritas",
            broker_type=self._parse_broker_type(broker_code, raw_type),
            buy_lot=buy_lot,
            buy_value=buy_value,
            buy_avg_price=self._clean_number(data.get("netbs_buy_avg_price", 0)),
            sell_lot=sell_lot,
            sell_value=sell_value,
            sell_avg_price=self._clean_number(data.get("netbs_sell_avg_price", 0)),
            net_lot=net_lot,
            net_value=net_value,
        )

    async def fetch_broker_summary(
        self,
        ticker: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> BrokerSummary | None:
        """
        Fetch broker summary for a ticker.

        Args:
            ticker: Stock ticker (e.g., "BBCA")
            start_date: Start date (YYYY-MM-DD), defaults to today
            end_date: End date (YYYY-MM-DD), defaults to today

        Returns:
            BrokerSummary object or None if failed
        """
        if not self.is_authenticated:
            self.last_error_reason = "NO_TOKEN"
            log.error("Not authenticated. Run authentication first.")
            return None

        ticker = normalize_broker_ticker(ticker)
        today = datetime.now().strftime("%Y-%m-%d")
        start_date = start_date or today
        end_date = end_date or today

        url = f"{self.base_url}/marketdetectors/{ticker}"
        params = {
            "start_date": start_date,
            "end_date": end_date,
            # CATATAN: parameter `from`/`to` TIDAK dipakai. Menyertakannya bersama
            # start_date/end_date membuat Stockbit membalas HTTP 400 (bad request),
            # yang membuat seluruh bandarmology gagal (cr3 & modal bandar kosong).
            "transaction_type": "TRANSACTION_TYPE_NET",
            "market_board": "MARKET_BOARD_REGULER",
            "investor_type": "INVESTOR_TYPE_ALL",
            "limit": 100,
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    url,
                    headers=self._get_headers(),
                    params=params,
                )
                self.last_status_code = StockbitClient._last_status_code = response.status_code
                self.last_error_reason = None

                if response.status_code in (401, 403):
                    self.last_error_reason = "TOKEN_REJECTED"
                    log.error("Token expired! Please run authentication again.")
                    return None

                if response.status_code == 429:
                    self.last_error_reason = "RATE_LIMITED"
                    log.error(f"Rate limited for {ticker}: {response.status_code}")
                    return None

                if response.status_code != 200:
                    self.last_error_reason = "UPSTREAM_ERROR"
                    log.error(f"Failed to fetch {ticker}: {response.status_code}")
                    return None

                data = response.json()
                return self._parse_broker_summary(ticker, data)

        except Exception as e:
            log.error(f"Error fetching broker summary for {ticker}: {e}")
            return None

    async def get_company_keystats(self, ticker: str) -> dict[str, Any]:
        """
        Fetch fundamental key stats and financial ratios for a stock from Stockbit.

        Args:
            ticker: Stock ticker (e.g. "ANTM")

        Returns:
            Dict containing key ratios (PE, PB, ROE, ROA, DER, Dividend Yield, Cashflow, Net Income, etc.)
        """
        if not self.is_authenticated:
            return {}

        ticker = normalize_broker_ticker(ticker)
        url = f"https://exodus.stockbit.com/keystats/{ticker}"

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(url, headers=self._get_headers())
                StockbitClient._last_status_code = response.status_code

                if response.status_code != 200:
                    log.warning(f"Failed to fetch keystats for {ticker}: HTTP {response.status_code}")
                    return {}

                data = response.json()
                keystats = {}
                for group in data.get("data", {}).get("closure_fin_items_results", []):
                    for item in group.get("fin_name_results", []):
                        name = item.get("fitem_name")
                        val = item.get("fitem_value")
                        if name and val is not None:
                            keystats[name] = val

                return keystats
        except Exception as e:
            log.error(f"Error fetching keystats for {ticker}: {e}")
            return {}

    async def get_key_ratios(self, ticker: str) -> dict[str, Any]:
        """
        Fetch and parse clean key financial ratios for a stock from Stockbit.
        """
        raw = await self.get_company_keystats(ticker)
        if not raw:
            return {}

        def _clean_float(val_str: str | None) -> float | None:
            if not val_str or val_str in ["-", "N/A", "null"]:
                return None
            try:
                cleaned = val_str.replace("%", "").replace(",", "").strip()
                return float(cleaned)
            except Exception:
                return None

        pe_ratio = _clean_float(raw.get("Current PE Ratio (TTM)")) or _clean_float(raw.get("Current PE Ratio (Annualised)"))
        pb_ratio = _clean_float(raw.get("Current Price to Book Value"))
        roe = _clean_float(raw.get("Return on Equity (TTM)"))
        roa = _clean_float(raw.get("Return on Assets (TTM)"))
        npm = _clean_float(raw.get("Net Profit Margin (Quarter)"))
        der = _clean_float(raw.get("Debt to Equity Ratio (Quarter)"))
        current_ratio = _clean_float(raw.get("Current Ratio (Quarter)"))
        dividend_yield = _clean_float(raw.get("Dividend Yield"))
        eps = _clean_float(raw.get("Current EPS (TTM)"))
        bvps = _clean_float(raw.get("Current Book Value Per Share"))

        return {
            "pe_ratio": pe_ratio,
            "pb_ratio": pb_ratio,
            "roe": roe,
            "roa": roa,
            "npm": npm,
            "debt_to_equity": der,
            "current_ratio": current_ratio,
            "dividend_yield": dividend_yield,
            "eps": eps,
            "bvps": bvps,
            "cash_from_ops": raw.get("Cash From Operations (TTM)"),
            "net_income_ttm": raw.get("Net Income (TTM)"),
            "revenue_ttm": raw.get("Revenue (TTM)"),
            "raw_keystats": raw,
        }

    def _parse_broker_summary(self, ticker: str, data: dict[str, Any]) -> BrokerSummary | None:
        """Parse raw API response into BrokerSummary."""
        try:
            api_data = data.get("data", {})

            # Parse broker transactions
            broker_summary = api_data.get("broker_summary", {})
            top_buyers = [
                self._parse_broker_transaction(b, is_buyer=True)
                for b in broker_summary.get("brokers_buy", [])[:10]
            ]
            top_sellers = [
                self._parse_broker_transaction(b, is_buyer=False)
                for b in broker_summary.get("brokers_sell", [])[:10]
            ]

            # Parse bandar detector
            bandar_data = api_data.get("bandar_detector", {})
            bandar = None

            if bandar_data:
                top1 = bandar_data.get("top1", {})
                top5 = bandar_data.get("top5", {})

                bandar = BandarDetector(
                    average=self._clean_number(bandar_data.get("average", 0)),
                    broker_accdist=self._parse_accdist(bandar_data.get("broker_accdist", "")),
                    top1_accdist=self._parse_accdist(top1.get("accdist", "")) if top1 else None,
                    top1_amount=self._clean_number(top1.get("amount", 0)),
                    top1_percent=self._clean_number(top1.get("percent", 0)),
                    top5_accdist=self._parse_accdist(top5.get("accdist", "")) if top5 else None,
                    top5_amount=self._clean_number(top5.get("amount", 0)),
                    top5_percent=self._clean_number(top5.get("percent", 0)),
                    total_buyer=int(self._clean_number(bandar_data.get("total_buyer", 0))),
                    total_seller=int(self._clean_number(bandar_data.get("total_seller", 0))),
                )

            # Calculate foreign flow
            foreign_buy_val = sum(
                b.buy_value for b in top_buyers if b.broker_type == BrokerType.ASING
            )
            foreign_sell_val = sum(
                s.sell_value for s in top_sellers if s.broker_type == BrokerType.ASING
            )
            foreign_net_buy = foreign_buy_val - foreign_sell_val

            foreign_buy_lot = sum(
                b.buy_lot for b in top_buyers if b.broker_type == BrokerType.ASING
            )
            foreign_sell_lot = sum(
                s.sell_lot for s in top_sellers if s.broker_type == BrokerType.ASING
            )
            foreign_net_lot = foreign_buy_lot - foreign_sell_lot

            # Calculate totals
            total_buy = sum(b.buy_value for b in top_buyers)
            total_sell = sum(b.sell_value for b in top_sellers)

            return BrokerSummary(
                ticker=ticker,
                date=datetime.now(),
                top_buyers=top_buyers,
                top_sellers=top_sellers,
                bandar=bandar,
                foreign_net_buy=foreign_net_buy,
                foreign_net_lot=foreign_net_lot,
                total_buy_value=total_buy,
                total_sell_value=total_sell,
                net_value=total_buy - total_sell,
                raw_data=data,
            )

        except Exception as e:
            log.error(f"Error parsing broker summary: {e}")
            return None

    async def fetch_multiple(
        self,
        tickers: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[BrokerSummary]:
        """
        Fetch broker summaries for multiple tickers.

        Args:
            tickers: List of stock tickers
            start_date: Start date
            end_date: End date

        Returns:
            List of BrokerSummary objects
        """
        results = []

        for ticker in tickers:
            summary = await self.fetch_broker_summary(ticker, start_date, end_date)
            if summary:
                results.append(summary)

            # Rate limiting
            await self._delay(0.5)

        return results

    async def fetch_historical(
        self,
        ticker: str,
        days: int = 10,
        end_date: str | None = None,
    ) -> list[BrokerSummary]:
        """
        Fetch broker summaries for multiple days (historical).

        Args:
            ticker: Stock ticker (e.g., "BBCA")
            days: Number of days to fetch (default 10)
            end_date: End date (YYYY-MM-DD), defaults to today

        Returns:
            List of BrokerSummary objects, sorted by date (oldest first)
        """
        from datetime import timedelta

        if not self.is_authenticated:
            self.last_error_reason = "NO_TOKEN"
            log.error("Not authenticated. Run authentication first.")
            return []

        ticker = normalize_broker_ticker(ticker)

        # Calculate dates
        if end_date:
            end_dt = datetime.strptime(end_date, "%Y-%m-%d")
        else:
            end_dt = datetime.now()

        results = []
        trading_days_found = 0
        days_checked = 0
        self.last_status_code = None
        self.last_error_reason = None
        # Satu kegagalan jaringan tidak boleh membuang cache EOD lama.
        network_blocked = False
        max_days_to_check = days * 2  # Account for weekends/holidays
        today_str = datetime.now().strftime("%Y-%m-%d")

        async with httpx.AsyncClient(timeout=30.0) as client:
            while trading_days_found < days and days_checked < max_days_to_check:
                check_date = end_dt - timedelta(days=days_checked)
                date_str = check_date.strftime("%Y-%m-%d")

                # Skip weekends
                if check_date.weekday() >= 5:  # Saturday = 5, Sunday = 6
                    days_checked += 1
                    continue

                cache_key = f"sb_bs_{ticker}_{date_str}"
                # For past closed market days, check disk cache first
                if date_str != today_str:
                    cached_summary = self.disk_cache.get(cache_key)
                    if cached_summary and hasattr(cached_summary, "top_buyers") and cached_summary.top_buyers:
                        results.append(cached_summary)
                        trading_days_found += 1
                        days_checked += 1
                        continue

                # Hari ini boleh gagal (401/429/5xx); 10 hari EOD sebelumnya
                # sudah tersimpan di disk cache dan tetap harus dikonsumsi.
                if network_blocked:
                    days_checked += 1
                    continue

                url = f"{self.base_url}/marketdetectors/{ticker}"
                params = {
                    "start_date": date_str,
                    "end_date": date_str,
                    # `from`/`to` sengaja dihapus: memic HTTP 400 di Stockbit.
                    "transaction_type": "TRANSACTION_TYPE_NET",
                    "market_board": "MARKET_BOARD_REGULER",
                    "investor_type": "INVESTOR_TYPE_ALL",
                    "limit": 100,
                }

                try:
                    response = await client.get(
                        url,
                        headers=self._get_headers(),
                        params=params,
                    )
                    self.last_status_code = StockbitClient._last_status_code = response.status_code

                    if response.status_code in (401, 403):
                        self.last_error_reason = "TOKEN_REJECTED"
                        network_blocked = True
                        log.error("Token expired!")
                        days_checked += 1
                        continue

                    if response.status_code == 429:
                        self.last_error_reason = "RATE_LIMITED"
                        network_blocked = True
                        days_checked += 1
                        continue

                    if response.status_code != 200:
                        self.last_error_reason = "UPSTREAM_ERROR"
                        network_blocked = True
                        days_checked += 1
                        continue

                    if response.status_code == 200:
                        data = response.json()
                        summary = self._parse_broker_summary_with_date(ticker, data, check_date)

                        if summary and summary.top_buyers:  # Has data
                            results.append(summary)
                            trading_days_found += 1
                            if date_str != today_str:
                                self.disk_cache.set(cache_key, summary, ttl=86400 * 30)
                        elif date_str != today_str and days_checked <= 5:
                            # Might be burst rate-limited with silent empty response. Backoff and retry once for past dates.
                            await self._delay(1.2)
                            retry_resp = await client.get(
                                url,
                                headers=self._get_headers(),
                                params=params,
                            )
                            if retry_resp.status_code == 200:
                                retry_data = retry_resp.json()
                                retry_summary = self._parse_broker_summary_with_date(ticker, retry_data, check_date)
                                if retry_summary and retry_summary.top_buyers:
                                    results.append(retry_summary)
                                    trading_days_found += 1
                                    if date_str != today_str:
                                        self.disk_cache.set(cache_key, retry_summary, ttl=86400 * 30)

                    # Polite rate limiting
                    await self._delay(0.4)

                except Exception as e:
                    log.warning(f"Error fetching {ticker} for {date_str}: {e}")

                days_checked += 1

        # Sort by date (oldest first)
        results.sort(key=lambda x: x.date)
        if not results and not self.last_error_reason:
            self.last_error_reason = "NO_DATA"

        log.info(f"Fetched {len(results)} days of broker data for {ticker}")
        return results

    def _parse_broker_summary_with_date(
        self, ticker: str, data: dict[str, Any], date: datetime
    ) -> BrokerSummary | None:
        """Parse broker summary with specific date."""
        summary = self._parse_broker_summary(ticker, data)
        if summary:
            summary.date = date
        return summary

    async def _delay(self, seconds: float) -> None:
        """Async delay for rate limiting."""
        import asyncio

        await asyncio.sleep(seconds)

    async def authenticate_playwright(self) -> bool:
        """
        Authenticate using Playwright browser automation.

        Returns:
            True if authentication successful
        """
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            log.error("Playwright not installed. Run: pip install playwright && playwright install")
            return False

        username = settings.stockbit.username or os.getenv("STOCKBIT_USERNAME")
        password = settings.stockbit.password or os.getenv("STOCKBIT_PASSWORD")

        if not username or not password:
            log.error("Stockbit credentials not found. Set STOCKBIT_USERNAME and STOCKBIT_PASSWORD")
            return False

        max_retries = 2

        for attempt in range(max_retries):
            use_cookies = (attempt == 0) and self.auth_state_file.exists()
            log.info(f"Attempt {attempt + 1}/{max_retries} (Using cookies: {use_cookies})")

            found_token = None

            async with async_playwright() as p:
                log.info("Launching browser...")
                browser = await p.chromium.launch(headless=settings.stockbit.headless)

                # Load existing session if available
                if use_cookies:
                    log.info("Loading previous session cookies...")
                    context = await browser.new_context(storage_state=str(self.auth_state_file))
                else:
                    log.info("Starting fresh session...")
                    context = await browser.new_context()

                page = await context.new_page()

                # Listen to network requests to catch the API token
                async def handle_request(request):
                    nonlocal found_token
                    if found_token:
                        return

                    headers = request.headers
                    if "authorization" in headers:
                        auth = headers["authorization"]
                        if auth.startswith("Bearer "):
                            log.info(f"Token found in request to: {request.url}")
                            found_token = auth.split(" ")[1]

                page.on("request", handle_request)

                try:
                    log.info("Navigating to Stockbit login...")
                    await page.goto("https://stockbit.com/login", timeout=60000)

                    # Check login status
                    log.info(f"Checking login status... (URL: {page.url})")
                    try:
                        await page.wait_for_selector("#username", state="visible", timeout=20000)
                        is_login_page = True
                    except Exception:
                        log.info("Login input not found - may be already logged in")
                        is_login_page = False

                    if is_login_page:
                        log.info("Login page detected. Entering credentials...")
                        await page.fill("#username", username)
                        await page.fill("#password", password)
                        await page.click("#email-login-button")
                        log.info("Clicked login button...")
                        await page.wait_for_timeout(3000)
                    else:
                        log.info("Already logged in via cookies. Navigating to home...")
                        await page.goto("https://stockbit.com/")

                    # Wait for token
                    log.info("Waiting for token capture...")
                    start_time = time.time()
                    while not found_token and time.time() - start_time < 30:
                        await page.wait_for_timeout(1000)

                    if found_token:
                        log.info("Token capture success!")
                        self._save_token(found_token)

                        # Save cookies & auth state
                        self.auth_state_file.parent.mkdir(parents=True, exist_ok=True)
                        await context.storage_state(path=str(self.auth_state_file))
                        log.info(f"Session saved to {self.auth_state_file}")

                        await browser.close()
                        return True
                    else:
                        log.warning("Failed to capture token within 30 seconds")

                except Exception as e:
                    log.error(f"Error during authentication: {e}")

                await browser.close()

        log.error("All authentication attempts failed")
        return False

        username = settings.stockbit.username or os.getenv("STOCKBIT_USERNAME")
        password = settings.stockbit.password or os.getenv("STOCKBIT_PASSWORD")

        if not username or not password:
            log.error("Stockbit credentials not found. Set STOCKBIT_USERNAME and STOCKBIT_PASSWORD")
            return False

        found_token = None

        async with async_playwright() as p:
            log.info("Launching browser...")
            browser = await p.chromium.launch(headless=settings.stockbit.headless)

            # Load existing session if available
            if self.auth_state_file.exists():
                log.info("Loading previous session cookies...")
                context = await browser.new_context(storage_state=str(self.auth_state_file))
            else:
                context = await browser.new_context()

            page = await context.new_page()

            # Listen to network requests to catch the API token
            async def handle_request(request):
                nonlocal found_token
                if found_token:
                    return

                headers = request.headers
                if "authorization" in headers:
                    auth = headers["authorization"]
                    if auth.startswith("Bearer "):
                        log.info(f"Token found in request to: {request.url}")
                        found_token = auth.split(" ")[1]

            page.on("request", handle_request)

            log.info("Navigating to Stockbit login...")
            await page.goto("https://stockbit.com/login")

            try:
                # Check if we need to login
                try:
                    await page.wait_for_selector(
                        'input[name="username"]', state="visible", timeout=5000
                    )
                    log.info("Entering credentials...")
                    await page.fill('input[name="username"]', username)
                    await page.fill('input[name="password"]', password)
                    await page.click('button[type="submit"]')
                    await page.wait_for_timeout(3000)
                except Exception:
                    log.info("Already logged in via cookies")

                # Navigate to a page that triggers API calls with token
                log.info("Navigating to broker summary page to capture token...")
                await page.goto("https://stockbit.com/symbol/BBCA/broker-summary")
                await page.wait_for_timeout(3000)

                # Also try market detector page
                if not found_token:
                    log.info("Trying market detector page...")
                    await page.goto("https://stockbit.com/symbol/BBCA")
                    await page.wait_for_timeout(3000)

                # Wait for token
                log.info("Waiting for token capture...")
                start_time = time.time()
                while not found_token and time.time() - start_time < 30:
                    await page.wait_for_timeout(1000)

                if found_token:
                    log.info("Token capture success!")
                    self._save_token(found_token)

                    # Save cookies
                    self.auth_state_file.parent.mkdir(parents=True, exist_ok=True)
                    await context.storage_state(path=str(self.auth_state_file))
                    log.info(f"Session cookies saved to {self.auth_state_file}")

                    await browser.close()
                    return True
                else:
                    log.error("Failed to capture token within 60 seconds")
                    await browser.close()
                    return False

            except Exception as e:
                log.error(f"Error during authentication: {e}")
                await browser.close()
                return False
