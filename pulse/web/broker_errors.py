"""Klasifikasi error broker summary untuk UI.

Modul kecil ini sengaja dipisah dari server.py supaya mapping status upstream
bisa diuji tanpa menjalankan HTTP server atau menyentuh token mentah.
"""

from typing import Any


def broker_summary_error_payload(
    ticker: str,
    *,
    upstream_status: int | None,
    reason: str | None,
    has_token: bool,
    token_valid: bool,
    token_fingerprint: str | None,
) -> dict[str, Any]:
    """Buat payload error yang membedakan token, rate limit, dan data kosong.

    Hanya fingerprint token yang dikirim ke UI — nilai JWT tidak pernah
    dimasukkan ke payload.
    """
    payload: dict[str, Any] = {
        "success": False,
        "ticker": ticker,
        "is_index": False,
        "has_token": has_token,
        "is_token_valid": token_valid,
        "upstream_status": upstream_status,
        "reason": reason,
        "token_fingerprint": token_fingerprint,
    }

    if not has_token:
        payload.update(
            phase="TOKEN EXPIRED",
            error="Token Stockbit belum tersedia. Isi token harian di Settings ⚙️",
        )
        return payload

    if upstream_status in (401, 403) or reason == "TOKEN_REJECTED":
        code = upstream_status or 401
        payload.update(
            phase="TOKEN EXPIRED",
            error=(
                f"Token Stockbit kedaluwarsa atau tidak valid (HTTP {code}). "
                "Silakan perbarui token harian di Settings ⚙️"
            ),
        )
        return payload

    if upstream_status == 429 or reason == "RATE_LIMITED":
        payload.update(
            phase="RATE LIMITED",
            error="Stockbit membatasi permintaan. Tunggu beberapa saat lalu muat ulang.",
        )
        return payload

    if (upstream_status is not None and upstream_status >= 500) or reason in (
        "VERIFY_FAILED",
        "UPSTREAM_ERROR",
    ):
        payload.update(
            phase="UPSTREAM ERROR",
            error="Data broker Stockbit sementara tidak dapat diambil. Coba lagi beberapa saat.",
        )
        return payload

    payload.update(
        phase="NO DATA",
        error=f"Data broker untuk {ticker} belum dirilis bursa atau sedang offline.",
    )
    return payload
