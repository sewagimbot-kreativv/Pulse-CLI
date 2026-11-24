"""
Pulse Signal Journal (P3)
=========================

Jurnal sinyal otomatis untuk kalibrasi threshold berbasis hasil nyata.

Setiap sinyal dari Screener Funnel dicatat ke data/signals/journal.jsonl
(entry, target, cut loss, gaya, preset, skor). Saat dibuka, sinyal dinilai
(settle) memakai data INTRADAY 15m yfinance dengan URUTAN WAKTU:

  - intraday : evaluasi pada hari entry
  - btst     : evaluasi pada hari entry dan H+1

TP vs SL diputuskan oleh bar mana yang tersentuh LEBIH DULU (bukan asumsi
konservatif). Bila data intraday tak tersedia untuk tanggal tsb, fallback ke
harian: bila hanya satu level tersentuh -> decisive; bila keduanya tersentuh
dalam satu hari (urutan tak diketahui) -> status "ambiguous" (TIDAK dipaksa
loss). Ini mencegah bias klasifikasi yang menekan hit-rate secara palsu.

Agregasi: hit-rate, rata-rata R, dan expectancy per gaya, per preset, dan per jam.
"""

import json
import os
import uuid
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List

from pulse.utils.logger import get_logger

log = get_logger(__name__)

WIB = timezone(timedelta(hours=7))
JOURNAL_PATH = os.path.join("data", "signals", "journal.jsonl")


class SignalJournal:
    """Pencatat dan penilai sinyal scalping berbasis file JSONL (tanpa DB)."""

    def __init__(self, path: str = JOURNAL_PATH):
        self.path = path

    # ------------------------------------------------------------------ RECORD
    @staticmethod
    def _signal_key(row: Dict[str, Any]) -> tuple:
        """Identitas sinyal untuk dedupe (tanpa id/ts yang selalu unik)."""
        return (
            str(row.get("ticker") or "").upper(),
            str(row.get("date") or ""),
            str(row.get("gaya") or ""),
            row.get("entry"), row.get("target"), row.get("cut_loss"),
        )

    def record(self, candidates: List[Dict[str, Any]], gaya: str, summary: str = "") -> int:
        """Simpan kandidat funnel sebagai sinyal open (duplikat dilewati).

        Funnel sering dijalankan ulang untuk ticker yang sama pada hari yang
        sama. Tanpa dedupe, jurnal membengkak dan overlay chart menumpuk marker
        ⏳ OPEN identik. Hanya entri yang MASIH open yang diceduplikasi; sinyal
        yang sudah ter-settle tidak menghalangi entri baru.
        """
        if not candidates:
            return 0
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        now = datetime.now(WIB)
        date_str = now.strftime("%Y-%m-%d")
        existing = {
            self._signal_key(r) for r in self._load() if r.get("status") == "open"
        }
        n = 0
        skipped = 0
        with open(self.path, "a", encoding="utf-8") as f:
            for c in candidates:
                plan = c.get("plan") or {}
                rec = {
                    "id": uuid.uuid4().hex[:10],
                    "ts": now.isoformat(),
                    "date": date_str,
                    "hour": now.hour,
                    "gaya": gaya,
                    "ticker": c.get("ticker"),
                    "price": c.get("price"),
                    "entry": plan.get("entry"),
                    "target": plan.get("target"),
                    "cut_loss": plan.get("cut_loss"),
                    "rr_ratio": plan.get("rr_ratio"),
                    "signal_score": c.get("signal_score"),
                    "grade": c.get("grade"),
                    "votes": c.get("votes", []),
                    "data_verified": c.get("data_verified"),
                    "expected_net": c.get("expected_net"),
                    "p_hit": c.get("p_hit"),
                    "regime_label": c.get("regime_label"),
                    "setup_id": c.get("setup_id"),
                    "flow_score": c.get("flow_score"),
                    "vpd_state": c.get("vpd_state"),
                    "rs_z": c.get("rs_z"),
                    "below_kalman": c.get("below_kalman"),
                    "ihsg_change_pct": c.get("ihsg_change_pct"),
                    "engine_version": c.get("engine_version", "v2"),
                    "summary": summary,
                    "status": "open",
                    "result": None,
                    "R": None,
                    "settled_at": None,
                }
                key = self._signal_key(rec)
                if key in existing:
                    skipped += 1
                    continue
                existing.add(key)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n += 1
        if skipped:
            log.info(f"[Journal] {skipped} sinyal duplikat dilewati")
        log.info(f"[Journal] {n} sinyal {gaya} dicatat")
        return n

    # ------------------------------------------------------------------ LOAD/SAVE
    def _load(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        rows = []
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
        return rows

    def _save(self, rows: List[Dict[str, Any]]) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)

    # ------------------------------------------------------------------ SETTLE
    def settle_open(self, resettle: bool = False) -> Dict[str, int]:
        """
        Nilai sinyal memakai URUTAN WAKTU intraday (15m) bila tersedia, lalu
        fallback ke high/low harian.

        - Intraday: bar pertama yang menyentuh TP atau SL menentukan hasil
          (mencegah bias "SL selalu duluan").
        - Fallback harian: bila hanya 1 level tersentuh -> decisive; bila
          keduanya tersentuh di hari sama (urutan tak diketahui) -> "ambiguous".
        - Yang belum menyentuh apapun -> tetap "open".

        Args:
            resettle: bila True, evaluasi ulang juga baris yang sudah "settled".
        """
        rows = self._load()
        if resettle:
            target_rows = [r for r in rows if r.get("entry") and r.get("target") and r.get("cut_loss")]
        else:
            target_rows = [r for r in rows if r.get("status") == "open"]
        if not target_rows:
            return {"settled": 0, "still_open": 0, "ambiguous": 0}

        import yfinance as yf
        import pandas as pd

        by_ticker: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in target_rows:
            if r.get("ticker"):
                by_ticker[r["ticker"]].append(r)

        tickers = list(by_ticker.keys())

        # Data intraday 15m (jangkauan yfinance ~60 hari) — sumber utama urutan waktu.
        df_intra: Dict[str, Any] = {}
        try:
            raw = yf.download(
                tickers=[f"{t}.JK" for t in tickers],
                period="60d", interval="15m",
                group_by="ticker", progress=False, threads=True,
            )
            for t in tickers:
                try:
                    sub = raw[f"{t}.JK"].dropna(how="all") if isinstance(raw.columns, pd.MultiIndex) else raw
                    if sub is not None and not sub.empty:
                        sub = sub.copy()
                        idx = pd.to_datetime(sub.index)
                        try:
                            idx = idx.tz_localize(None)
                        except (TypeError, AttributeError):
                            pass
                        sub.index = idx
                        df_intra[t] = sub
                except Exception:
                    continue
        except Exception as e:
            log.warning(f"[Journal] intraday download gagal, fallback harian: {e}")

        # Fallback harian.
        df_daily: Dict[str, Any] = {}
        try:
            raw_d = yf.download(
                tickers=[f"{t}.JK" for t in tickers],
                period="60d", group_by="ticker", progress=False, threads=True,
            )
            for t in tickers:
                try:
                    sub = raw_d[f"{t}.JK"].dropna(how="all") if isinstance(raw_d.columns, pd.MultiIndex) else raw_d
                    if sub is not None and not sub.empty:
                        sub = sub.copy()
                        sub.index = pd.to_datetime(sub.index).tz_localize(None)
                        df_daily[t] = sub
                except Exception:
                    continue
        except Exception as e:
            log.warning(f"[Journal] daily download gagal: {e}")

        settled = 0
        ambiguous_n = 0
        for ticker, sigs in by_ticker.items():
            intra = df_intra.get(ticker)
            daily = df_daily.get(ticker)
            for r in sigs:
                try:
                    entry_dt = pd.Timestamp(str(r.get("date")))
                    gaya = r.get("gaya", "intraday")
                    # P0.7: HARI BURSA, bukan hari kalender. Swing kini benar-
                    # benar dinilai sampai H+10 (dulu hanya H+0 ⇒ 0 settle).
                    if gaya == "btst":
                        day_offsets = [0, 1]
                    elif gaya == "swing":
                        day_offsets = list(range(0, 11))
                    else:
                        day_offsets = [0]
                    entry = float(r.get("entry") or 0)
                    tp = float(r.get("target") or 0)
                    sl = float(r.get("cut_loss") or 0)
                    if not (entry > 0 and tp > 0 and sl > 0):
                        continue
                    rr = float(r.get("rr_ratio") or 1.5)

                    outcome = self._evaluate_signal(intra, daily, entry_dt, day_offsets, entry, tp, sl)
                    if outcome is None:
                        r["status"] = "open"  # belum menyentuh level apapun
                        continue
                    if outcome == "no_trade":
                        # Entry tak pernah terpicu (SL kena sebelum entry) → bukan loss.
                        r["status"] = "no_trade"
                        r["result"] = None
                        r["R"] = 0.0
                        r["settled_at"] = datetime.now(WIB).isoformat()
                        continue
                    if outcome == "ambiguous":
                        r["status"] = "ambiguous"
                        r["result"] = None
                        r["R"] = None
                        r["settled_at"] = datetime.now(WIB).isoformat()
                        ambiguous_n += 1
                        continue
                    r["status"] = "settled"
                    r["result"] = outcome
                    # P0.7: fee roundtrip 0,4% ikut dihitung, otherwise R
                    # selalu tampak lebih bagus dari kenyataan (24 loss / 0 win).
                    risk_pct = ((entry - sl) / entry * 100.0) if entry > sl > 0 else 1.0
                    fee_in_r = 0.4 / max(0.1, risk_pct)
                    r["R"] = round(
                        (rr - fee_in_r) if outcome == "win" else (-1.0 - fee_in_r), 2
                    )
                    r["settled_at"] = datetime.now(WIB).isoformat()
                    settled += 1
                except Exception as e:
                    log.debug(f"[Journal] settle gagal untuk {ticker}: {e}")
                    continue

        self._save(rows)
        still_open = sum(1 for r in rows if r.get("status") == "open")
        total_ambiguous = sum(1 for r in rows if r.get("status") == "ambiguous")
        return {"settled": settled, "still_open": still_open, "ambiguous": total_ambiguous}

    @staticmethod
    def _evaluate_signal(intra, daily, entry_dt, day_offsets, entry: float, tp: float, sl: float) -> "str | None":
        """
        Tentukan hasil sinyal dengan URUTAN WAKTU, memodelkan ENTRY dulu.

        urutan: cari bar pertama yang menyentuh ENTRY (High >= entry).
        Baru SETELAH itu, cek TP/SL urut waktu.

        Return: "win" | "loss" | "ambiguous" | "no_trade" | None (belum tersentuh).
        """
        import pandas as pd

        # P0.7: offset dalam HARI BURSA. Jumat + 1 BDay = Senin, bukan Sabtu.
        target_dates = {
            (entry_dt + pd.tseries.offsets.BDay(o)).normalize() if o else entry_dt.normalize()
            for o in day_offsets
        }

        # Prioritas 1: intraday 15m (urutan waktu akurat).
        if intra is not None and not intra.empty:
            mask = pd.Index(intra.index).normalize().isin(list(target_dates))
            window = intra[mask]
            if not window.empty:
                entered = False
                for _, bar in window.sort_index().iterrows():
                    bar_hi = float(bar["High"])
                    bar_lo = float(bar["Low"])
                    if not entered:
                        # Bar belum menyentuh entry → cek apakah entry belum kena SL lebih dulu
                        if bar_lo <= sl and bar_hi < entry:
                            # SL tersentuh SEBELUM entry terpicu → trade tak terjadi
                            return "no_trade"
                        if bar_hi >= entry:
                            entered = True
                        else:
                            continue
                    # Setelah entry aktif: cek TP/SL pada bar yang sama dulu.
                    hit_sl = bar_lo <= sl
                    hit_tp = bar_hi >= tp
                    if hit_sl and hit_tp:
                        return "ambiguous"
                    if hit_sl:
                        return "loss"
                    if hit_tp:
                        return "win"
                # Habis window; entry terpicu tapi tak menyentuh TP/SL → masih open.
                return None

        # Prioritas 2: fallback harian (decisive hanya bila 1 level tersentuh).
        if daily is not None and not daily.empty:
            mask = pd.Index(daily.index).normalize().isin(list(target_dates))
            window = daily[mask]
            if not window.empty:
                hi = float(window["High"].max())
                lo = float(window["Low"].min())
                # Entry harus terpicu dulu.
                if hi < entry:
                    # Bila SL juga tersentuh di bawah entry → trade tak jadi
                    return "no_trade" if lo <= sl else None
                hit_tp = hi >= tp
                hit_sl = lo <= sl
                if hit_sl and hit_tp:
                    return "ambiguous"
                if hit_sl:
                    return "loss"
                if hit_tp:
                    return "win"
                return None
        return None

    # ------------------------------------------------------------------ STATS
    def stats(self) -> Dict[str, Any]:
        """Agregasi hit-rate & rata-rata R: total, per gaya, per preset, per jam."""
        all_rows = self._load()
        # P0.7: ambiguous & no_trade TIDAK dibuang dari statistik — keduanya
        # adalah hasil nyata dan sebelumnya bias hit-rate ke atas.
        rows = [
            r for r in all_rows
            if r.get("status") in ("settled", "ambiguous", "no_trade")
        ]
        open_n = sum(1 for r in all_rows if r.get("status") == "open")
        ambiguous_n = sum(1 for r in all_rows if r.get("status") == "ambiguous")
        no_trade_n = sum(1 for r in all_rows if r.get("status") == "no_trade")

        def agg(items: List[Dict[str, Any]]) -> Dict[str, Any]:
            wins = sum(1 for r in items if r.get("result") == "win")
            losses = sum(1 for r in items if r.get("result") == "loss")
            total = len(items)  # ambiguous/no_trade ikut sebagai non-win
            rs = [float(r.get("R") or 0.0) for r in items]
            expectancy = round(sum(rs) / len(rs), 2) if rs else None
            return {
                "n": total,
                "wins": wins,
                "losses": losses,
                "hit_rate": round(wins / total * 100.0, 1) if total else None,
                "avg_R": expectancy,
                "expectancy": expectancy,
            }

        by_gaya: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        by_preset: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        by_hour: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        by_regime: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        by_setup: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in rows:
            by_gaya[str(r.get("gaya", "?"))].append(r)
            for p in (r.get("votes") or ["-"]):
                by_preset[str(p)].append(r)
            by_hour[str(r.get("hour", "?"))].append(r)
            by_regime[str(r.get("regime_label") or "UNKNOWN")].append(r)
            by_setup[str(r.get("setup_id") or "UNKNOWN")].append(r)

        return {
            "total_signals": len(all_rows),
            "open": open_n,
            "ambiguous": ambiguous_n,
            "no_trade": no_trade_n,
            "overall": agg(rows),
            "by_gaya": {k: agg(v) for k, v in sorted(by_gaya.items())},
            "by_preset": {k: agg(v) for k, v in sorted(by_preset.items())},
            "by_hour": {k: agg(v) for k, v in sorted(by_hour.items())},
            "by_regime": {k: agg(v) for k, v in sorted(by_regime.items())},
            "by_setup": {k: agg(v) for k, v in sorted(by_setup.items())},
        }

    def recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        return self._load()[-limit:][::-1]

    def for_ticker(self, ticker: str, limit: int = 120) -> List[Dict[str, Any]]:
        """Ambil sinyal historis untuk satu emiten (untuk overlay di chart).

        Hanya mengembalikan field yang dibutuhkan konsumen chart agar payload
        ringan, tanpa fetch tambahan (P2: Journal Overlay).
        """
        t = (ticker or "").upper().strip()
        if not t:
            return []
        rows = [r for r in self._load() if (r.get("ticker") or "").upper() == t]
        rows.sort(key=lambda r: r.get("date") or "")
        out: List[Dict[str, Any]] = []
        for r in rows[-limit:]:
            out.append({
                "date": r.get("date"),
                "gaya": r.get("gaya"),
                "grade": r.get("grade"),
                "score": r.get("signal_score"),
                "entry": r.get("entry"),
                "target": r.get("target"),
                "cut_loss": r.get("cut_loss"),
                "status": r.get("status"),
                "result": r.get("result"),
                "R": r.get("R"),
            })
        return out


