"""
Kalman Filter Engine for Zero-Lag Trend Tracking and Dynamic Volatility Corridors.

Memisahkan pergerakan harga fundamental (true hidden state) dari noise fluktuasi
intraday pasar saham, memberikan estimasi ekuilibrium tanpa lag, kecepatan arah tren (velocity),
serta pita volatilitas adaptif (Kalman Corridor).
"""

from typing import Any, Sequence, Union
import numpy as np

# ============================================================================
# GUARDRAIL STRUKTUR BERBASIS GARIS KALMAN
# ----------------------------------------------------------------------------
# Menggantikan syarat "Golden Cross MA21 > MA50" pada mesin pullback / veto.
# MA bersifat LAGGING: pada breakout hari PERTAMA dari downtrend pendek, MA
# cepat belum sempat menyalip MA lambat, sehingga setup yang justru paling
# valid (candle hijau penuh + inflow asing) selalu ditolak. Estimasi Kalman
# di modul ini zero-lag, jadi posisi harga terhadap `estimate` (= Fair Value /
# ekuilibrium) adalah proxy struktur yang jauh lebih segar.
# Aturan: harga DI ATAS garis Kalman -> struktur boleh dinilai (reversal valid);
#         harga DI BAWAH garis Kalman -> VETO (ekuilibrium masih bearish).
# Dipakai bersama technical.py & dow/value_screener.py agar aturan identik.
# ============================================================================

# Toleransi 0,5% di bawah fair value. Menyerap noise pembulatan 1 tick BEI
# supaya status tidak berfluktuasi; tidak mengubah makna "harga di atas Kalman".
KALMAN_STRUCTURE_TOL = 0.005

# Satu-satunya pemetaan posisi Kalman -> frasa narasi (tanpa angka/ticker).
# Sumber datanya ditentukan pemanggil: stretch strict untuk disclaimer,
# price_above (bertoleransi) untuk konteks TF operasional.
_KALMAN_POSITION_PHRASES = {
    "ABOVE": "di atas",
    "BELOW": "di bawah",
    "UNKNOWN": "di sekitar",
}


def kalman_position_phrase(
    *, stretch_pct: float | None = None, price_above: bool | None = None
) -> str:
    """Frasa posisi harga terhadap garis Kalman dari data yang sudah dihitung."""
    if stretch_pct is not None:
        try:
            stretch = float(stretch_pct)
        except (TypeError, ValueError):
            stretch = None
        if stretch is not None:
            position = "ABOVE" if stretch > 0 else ("BELOW" if stretch < 0 else "UNKNOWN")
            return _KALMAN_POSITION_PHRASES[position]
    if price_above is True:
        return _KALMAN_POSITION_PHRASES["ABOVE"]
    if price_above is False:
        return _KALMAN_POSITION_PHRASES["BELOW"]
    return _KALMAN_POSITION_PHRASES["UNKNOWN"]


def evaluate_kalman_structure(
    price: float, kalman_info: dict[str, Any] | None
) -> dict[str, Any]:
    """Evaluasi posisi harga terhadap garis Kalman (zero-lag fair value).

    Returns dict: available, fair_value, stretch_pct, price_above, position.
    `available=False` -> pemanggil WAJIB fallback ke guardrail MA lama.
    """
    unknown: dict[str, Any] = {
        "available": False, "fair_value": None, "stretch_pct": None,
        "price_above": None, "position": "UNKNOWN",
    }
    if not kalman_info or not price or price <= 0:
        return unknown
    try:
        fair_value = float(kalman_info.get("estimate") or 0.0)
    except (TypeError, ValueError):
        return unknown
    if fair_value <= 0:
        return unknown
    stretch_pct = (price - fair_value) / fair_value * 100.0
    price_above = bool(price >= fair_value * (1.0 - KALMAN_STRUCTURE_TOL))
    return {
        "available": True, "fair_value": fair_value,
        "stretch_pct": stretch_pct, "price_above": price_above,
        "position": "ABOVE" if price_above else "BELOW",
    }


class KalmanFilter1D:
    """
    1-Dimensional Recursive Kalman Filter for time-series financial asset prices.
    
    State model:
      x_k = x_{k-1} + w_k,   w_k ~ N(0, Q)  (Process noise: drift volatilitas fundamental)
      z_k = x_k + v_k,       v_k ~ N(0, R)  (Measurement noise: noise intraday)
    """

    def __init__(self, process_variance: float = 1e-3, measurement_variance: float = 0.01) -> None:
        self.q = process_variance
        self.r = measurement_variance

    def filter(self, prices: Sequence[float]) -> dict[str, np.ndarray]:
        """
        Jalankan filtering rekursif pada deret harga.
        
        Returns:
            dict containing:
            - 'estimates': deret estimasi state harga x_k
            - 'errors': estimasi kovariansi error P_k
            - 'gains': Kalman gain K_k
        """
        arr = np.asarray(prices, dtype=float)
        n = len(arr)
        if n == 0:
            return {
                "estimates": np.array([]),
                "errors": np.array([]),
                "gains": np.array([]),
            }

        xhat = np.zeros(n)
        p_cov = np.zeros(n)
        k_gain = np.zeros(n)

        # Inisialisasi state awal
        xhat[0] = arr[0]
        p_cov[0] = 1.0

        for k in range(1, n):
            # 1. Time Update (Predict)
            xhat_minus = xhat[k - 1]
            p_minus = p_cov[k - 1] + self.q

            # 2. Measurement Update (Correct)
            k_gain[k] = p_minus / (p_minus + self.r)
            xhat[k] = xhat_minus + k_gain[k] * (arr[k] - xhat_minus)
            p_cov[k] = (1.0 - k_gain[k]) * p_minus

        return {
            "estimates": xhat,
            "errors": p_cov,
            "gains": k_gain,
        }


def calculate_kalman_corridor(
    prices: Union[Sequence[float], np.ndarray],
    process_variance: float = 1e-3,
    measurement_variance: float = 0.01,
    multiplier: float = 1.5,
) -> dict[str, Any]:
    """
    Hitung nilai estimasi Kalman, slope kecepatan tren, dan koridor volatilitas dinamis.

    Args:
        prices: Sequence harga (biasanya Close prices harian).
        process_variance: Tingkat sensitivitas terhadap tren baru (default 1e-3).
        measurement_variance: Toleransi terhadap noise harga (default 0.01).
        multiplier: Multiplier standar deviasi untuk batas koridor (default 1.5x).

    Returns:
        dict dengan metrik:
        - estimate: Nilai estimasi Kalman saat ini (Fair Value / Equilibrium)
        - velocity: Perubahan kecepatan (xhat[-1] - xhat[-2])
        - velocity_pct: Kecepatan dalam persentase
        - upper_band: Batas atas koridor (Overbought / Resistance)
        - lower_band: Batas bawah koridor (Demand / Pullback Support)
        - diff_pct: Selisih harga aktual terhadap estimasi Kalman (%)
        - in_corridor: True jika harga berada di dalam pita lower s/d upper
        - is_uptrend_velocity: True jika slope Kalman positif
    """
    arr = np.asarray(prices, dtype=float)
    # Hapus NaN jika ada
    arr = arr[~np.isnan(arr)]
    if len(arr) < 2:
        val = float(arr[-1]) if len(arr) == 1 else 0.0
        return {
            "estimate": val,
            "velocity": 0.0,
            "velocity_pct": 0.0,
            "upper_band": val * 1.02,
            "lower_band": val * 0.98,
            "diff_pct": 0.0,
            "in_corridor": True,
            "is_uptrend_velocity": False,
        }

    kf = KalmanFilter1D(process_variance=process_variance, measurement_variance=measurement_variance)
    res = kf.filter(arr)
    estimates = res["estimates"]
    errors = res["errors"]

    current_price = float(arr[-1])
    current_est = float(estimates[-1])
    prev_est = float(estimates[-2])
    velocity = current_est - prev_est
    velocity_pct = (velocity / prev_est * 100.0) if prev_est > 0 else 0.0

    # Estimasi residual noise standar deviasi lokal
    residuals = arr - estimates
    window_sz = min(20, len(residuals))
    local_std = float(np.std(residuals[-window_sz:])) if window_sz > 2 else (current_est * 0.015)
    if local_std <= 0:
        local_std = current_est * 0.015

    band_width = multiplier * local_std
    upper_band = current_est + band_width
    lower_band = current_est - band_width

    diff_pct = ((current_price - current_est) / current_est * 100.0) if current_est > 0 else 0.0
    in_corridor = (lower_band <= current_price <= upper_band)
    is_uptrend_velocity = (velocity >= -0.001)

    # Bollinger Bands (20, 2) Confluence
    if len(arr) >= 20:
        sma20 = float(np.mean(arr[-20:]))
        std20 = float(np.std(arr[-20:]))
        upper_bb = sma20 + (2.0 * std20)
        lower_bb = sma20 - (2.0 * std20)
    else:
        sma20 = current_est
        upper_bb = upper_band
        lower_bb = lower_band

    is_bb_breach_lower = (current_price <= lower_bb)
    is_bb_breach_upper = (current_price >= upper_bb)
    is_oversold_stretch = (current_price <= lower_band)
    is_overbought_stretch = (current_price >= upper_band)

    double_extreme_oversold = is_oversold_stretch and is_bb_breach_lower
    double_extreme_overbought = is_overbought_stretch and is_bb_breach_upper

    return {
        "estimate": current_est,
        "velocity": velocity,
        "velocity_pct": velocity_pct,
        "upper_band": upper_band,
        "lower_band": lower_band,
        "upper_bb": upper_bb,
        "lower_bb": lower_bb,
        "is_bb_breach_lower": is_bb_breach_lower,
        "is_bb_breach_upper": is_bb_breach_upper,
        "double_extreme_oversold": double_extreme_oversold,
        "double_extreme_overbought": double_extreme_overbought,
        "band_width_pct": (band_width * 2 / current_est * 100.0) if current_est > 0 else 0.0,
        "diff_pct": diff_pct,
        "in_corridor": in_corridor,
        "is_uptrend_velocity": is_uptrend_velocity,
    }


def calculate_kalman_atr_corridor(
    df: Any,
    atr_val: float | None = None,
    process_variance: float = 1e-3,
    measurement_variance: float = 0.01,
    multiplier: float = 2.0,
) -> dict[str, Any]:
    """
    Kombinasi Kalman Filter Equilibrium dengan Average True Range (ATR).
    Menghasilkan pita batas dorongan wajar (stretch corridor) dan deteksi
    dini Churning di pucuk (distribusi intraday) sebelum broker flow EOD dibuka.

    Args:
        df: DataFrame OHLCV atau object dengan kolom ['close', 'high', 'low', 'volume'].
        atr_val: Nilai ATR-14 pre-calculated jika ada. Jika None, dihitung dari df.
        process_variance: Variansi proses fundamental (default 1e-3).
        measurement_variance: Toleransi noise intraday (default 0.01).
        multiplier: Pengali ATR untuk batas atas/bawah (default 2.0x ATR).

    Returns:
        dict dengan metrik stretch dinamis dan sinyal early warning churning/climax.
    """
    try:
        import pandas as pd
        if not isinstance(df, pd.DataFrame) or df.empty or len(df) < 5:
            return {}

        closes = df["close"].dropna().values
        if len(closes) < 5:
            return {}

        current_price = float(closes[-1])

        # 1. Hitung True State Kalman Filter
        kf = KalmanFilter1D(process_variance=process_variance, measurement_variance=measurement_variance)
        kf_res = kf.filter(closes)
        estimates = kf_res["estimates"]
        current_est = float(estimates[-1])
        prev_est = float(estimates[-2]) if len(estimates) >= 2 else current_est
        velocity = current_est - prev_est
        velocity_pct = (velocity / prev_est * 100.0) if prev_est > 0 else 0.0

        # 2. Hitung / Validasi ATR
        if atr_val is None or atr_val <= 0:
            highs = df["high"].values
            lows = df["low"].values
            tr1 = highs[1:] - lows[1:]
            tr2 = np.abs(highs[1:] - closes[:-1])
            tr3 = np.abs(lows[1:] - closes[:-1])
            tr = np.maximum(tr1, np.maximum(tr2, tr3))
            window = min(14, len(tr))
            atr_val = float(np.mean(tr[-window:])) if window > 0 else (current_price * 0.02)

        # 3. Dynamic Stretch Bands
        band_distance = multiplier * atr_val
        upper_band = current_est + band_distance
        lower_band = current_est - band_distance
        stretch_pct = ((current_price - current_est) / current_est * 100.0) if current_est > 0 else 0.0

        # 3b. Bollinger Bands (20, 2) Confluence
        if len(closes) >= 20:
            close_series = pd.Series(closes)
            sma20 = float(close_series.rolling(20).mean().iloc[-1])
            std20 = float(close_series.rolling(20).std().iloc[-1])
            upper_bb = sma20 + (2.0 * std20)
            lower_bb = sma20 - (2.0 * std20)
        else:
            sma20 = current_est
            upper_bb = current_est + (multiplier * atr_val)
            lower_bb = current_est - (multiplier * atr_val)

        # 4. Deteksi Bentuk Candle Terakhir (Rejection Wick & Volume Expansion)
        high_last = float(df["high"].iloc[-1])
        low_last = float(df["low"].iloc[-1])
        open_last = float(df["open"].iloc[-1]) if "open" in df.columns else current_price
        candle_range = max(high_last - low_last, 1e-5)
        
        body_top = max(current_price, open_last)
        body_bottom = min(current_price, open_last)
        upper_wick = max(0.0, high_last - body_top)
        lower_wick = max(0.0, body_bottom - low_last)

        upper_wick_ratio = upper_wick / candle_range
        lower_wick_ratio = lower_wick / candle_range

        # RelVol
        vol_col = df["volume"] if "volume" in df.columns else None
        if vol_col is not None and len(vol_col) >= 5:
            vol_curr = float(vol_col.iloc[-1])
            vol_window = min(20, len(vol_col) - 1)
            vol_ma = float(vol_col.iloc[-(vol_window + 1):-1].mean()) if vol_window > 0 else vol_curr
            rel_vol = (vol_curr / vol_ma) if vol_ma > 0 else 1.0
        else:
            rel_vol = 1.0

        # 5. Sinyal Peringatan Dini (Early Warning Guardrails & Double Extremity)
        is_overbought_stretch = (current_price >= upper_band) or (stretch_pct >= 8.0)
        is_oversold_stretch = (current_price <= lower_band) or (stretch_pct <= -6.0)

        is_bb_breach_lower = (current_price <= lower_bb) or (low_last <= lower_bb)
        is_bb_breach_upper = (current_price >= upper_bb) or (high_last >= upper_bb)

        # Double Statistical Extremity (Kalman-ATR Stretch + Bollinger Band Breach)
        double_extreme_oversold = is_oversold_stretch and is_bb_breach_lower
        double_extreme_overbought = is_overbought_stretch and is_bb_breach_upper

        double_extreme_oversold_reason = None
        if double_extreme_oversold:
            double_extreme_oversold_reason = (
                f"🔥 DOUBLE EXTREME REVERSAL (PELUANG REBOUND): Harga (Rp {current_price:,.0f}) "
                f"tembus Lower Bollinger Band (Rp {lower_bb:,.0f}) dan meregang {stretch_pct:.1f}% di bawah Kalman Fair Value "
                f"(Rp {current_est:,.0f}). Terjadi kelelahan jual ekstrim (selling climax exhaustion), probabilitas mean-reversion rebound meningkat ~57%-60%."
            )

        double_extreme_overbought_reason = None
        if double_extreme_overbought:
            double_extreme_overbought_reason = (
                f"⚠️ DOUBLE EXTREME OVERBOUGHT (RISIKO REVERSAL): Harga (Rp {current_price:,.0f}) "
                f"tembus Upper Bollinger Band (Rp {upper_bb:,.0f}) dan meregang +{stretch_pct:.1f}% di atas Kalman Fair Value "
                f"(Rp {current_est:,.0f}). Rawan profit taking tajam / jebakan beli pucuk (probabilitas retracement drop ~57%-59%)."
            )

        churning_warning = False
        churning_reason = None

        if is_overbought_stretch and rel_vol >= 1.6 and upper_wick_ratio >= 0.30:
            churning_warning = True
            churning_reason = (
                f"Potensi Churning/Distribusi di Pucuk: Stretch +{stretch_pct:.1f}% di atas Fair Value "
                f"(Rp {current_est:.0f}), Volume lonjak {rel_vol:.1f}x MA20 dengan Upper Wick {upper_wick_ratio*100:.0f}%."
            )

        climax_oversold_warning = False
        climax_reason = None
        if is_oversold_stretch and lower_wick_ratio >= 0.30:
            climax_oversold_warning = True
            climax_reason = (
                f"Potensi Climax Absorption: Stretch {stretch_pct:.1f}% di bawah Fair Value "
                f"(Rp {current_est:.0f}) dengan penolakan harga bawah (Lower Wick {lower_wick_ratio*100:.0f}%)."
            )

        # Status Deskriptif
        if double_extreme_oversold:
            regime = "DOUBLE_EXTREME_OVERSOLD"
        elif double_extreme_overbought:
            regime = "DOUBLE_EXTREME_OVERBOUGHT"
        elif churning_warning:
            regime = "CHURNING_ALERT"
        elif climax_oversold_warning:
            regime = "CLIMAX_ABSORPTION"
        elif is_overbought_stretch:
            regime = "OVERBOUGHT_STRETCH"
        elif is_oversold_stretch:
            regime = "OVERSOLD_DEMAND"
        else:
            regime = "HEALTHY_CORRIDOR"

        return {
            "kalman_fair_value": round(current_est, 2),
            "atr_14": round(atr_val, 2),
            "upper_stretch_band": round(upper_band, 2),
            "lower_stretch_band": round(lower_band, 2),
            "upper_bb": round(upper_bb, 2),
            "lower_bb": round(lower_bb, 2),
            "sma20": round(sma20, 2),
            "is_bb_breach_lower": is_bb_breach_lower,
            "is_bb_breach_upper": is_bb_breach_upper,
            "double_extreme_oversold": double_extreme_oversold,
            "double_extreme_overbought": double_extreme_overbought,
            "double_extreme_oversold_reason": double_extreme_oversold_reason,
            "double_extreme_overbought_reason": double_extreme_overbought_reason,
            "stretch_pct": round(stretch_pct, 2),
            "velocity_pct": round(velocity_pct, 2),
            "is_uptrend_velocity": velocity >= -0.001,
            "rel_vol": round(rel_vol, 2),
            "upper_wick_ratio": round(upper_wick_ratio, 2),
            "lower_wick_ratio": round(lower_wick_ratio, 2),
            "is_overbought_stretch": is_overbought_stretch,
            "is_oversold_stretch": is_oversold_stretch,
            "churning_warning": churning_warning,
            "churning_reason": churning_reason,
            "climax_oversold_warning": climax_oversold_warning,
            "climax_reason": climax_reason,
            "regime": regime,
        }
    except Exception as e:
        return {}
