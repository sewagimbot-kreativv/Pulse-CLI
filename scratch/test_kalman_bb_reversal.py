import os
import sys
import numpy as np
import pandas as pd
import yfinance as yf
from dataclasses import dataclass

# Tambahkan project root ke sys.path
sys.path.insert(0, "/Users/alindyasaputra/Developer/Pulse_Bot/Pulse-CLI")

from pulse.core.analysis.kalman import KalmanFilter1D

TICKERS = [
    "BBRI.JK", "BBCA.JK", "BMRI.JK", "BBNI.JK", "ASII.JK",
    "TLKM.JK", "UNTR.JK", "ADRO.JK", "MEDC.JK", "ICBP.JK",
    "INDF.JK", "CPIN.JK", "KLBF.JK", "JSMR.JK", "SMGR.JK",
    "PTBA.JK", "BRIS.JK", "PGAS.JK", "MAPI.JK", "ACES.JK"
]

def run_proof_of_concept():
    print("=" * 80)
    print("PEMBUKTIAN KONSEP: KALMAN-ATR STRETCH + BOLLINGER BAND EXTREMITY REVERSAL")
    print("=" * 80)

    results_oversold = []
    results_overbought = []

    # Parameter
    ATR_MULTIPLIER = 1.5  # 1.5x ATR stretch dari Kalman
    BB_PERIOD = 20
    BB_STD = 2.0

    total_bars = 0

    for ticker in TICKERS:
        try:
            # Unduh data 2 tahun
            df = yf.download(ticker, period="2y", interval="1d", progress=False)
            if df.empty or len(df) < 60:
                continue

            # Flatten multiindex columns jika ada
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [c[0].lower() for c in df.columns]
            else:
                df.columns = [c.lower() for c in df.columns]

            closes = df["close"].values
            highs = df["high"].values
            lows = df["low"].values
            opens = df["open"].values
            n = len(closes)
            total_bars += n

            # 1. Kalman Filter Estimates
            kf = KalmanFilter1D(process_variance=1e-3, measurement_variance=0.01)
            kf_res = kf.filter(closes)
            kalman_est = kf_res["estimates"]

            # 2. ATR 14
            tr1 = highs[1:] - lows[1:]
            tr2 = np.abs(highs[1:] - closes[:-1])
            tr3 = np.abs(lows[1:] - closes[:-1])
            tr = np.maximum(tr1, np.maximum(tr2, tr3))
            tr = np.insert(tr, 0, highs[0] - lows[0])
            atr_series = pd.Series(tr).rolling(14).mean().bfill().values

            # 3. Bollinger Bands (20, 2)
            sma20 = pd.Series(closes).rolling(BB_PERIOD).mean().values
            std20 = pd.Series(closes).rolling(BB_PERIOD).std().values
            upper_bb = sma20 + (BB_STD * std20)
            lower_bb = sma20 - (BB_STD * std20)

            # 4. Kalman Stretch Bands
            upper_kalman_stretch = kalman_est + (ATR_MULTIPLIER * atr_series)
            lower_kalman_stretch = kalman_est - (ATR_MULTIPLIER * atr_series)

            # Analisis setiap bar (mulai bar 30 untuk warm-up)
            for i in range(30, n - 5):
                curr_c = closes[i]
                curr_l = lows[i]
                curr_h = highs[i]

                # Event flags
                kalman_oversold = curr_c <= lower_kalman_stretch[i] or curr_l <= lower_kalman_stretch[i]
                bb_oversold = curr_c <= lower_bb[i] or curr_l <= lower_bb[i]

                kalman_overbought = curr_c >= upper_kalman_stretch[i] or curr_h >= upper_kalman_stretch[i]
                bb_overbought = curr_c >= upper_bb[i] or curr_h >= upper_bb[i]

                # Forward returns (T+1, T+2, T+3, T+5)
                ret_t1 = (closes[i+1] - curr_c) / curr_c * 100.0
                ret_t2 = (closes[i+2] - curr_c) / curr_c * 100.0
                ret_t3 = (closes[i+3] - curr_c) / curr_c * 100.0
                ret_t5 = (closes[i+5] - curr_c) / curr_c * 100.0
                
                # Max favorable excursion (MFE) and Max adverse excursion (MAE) over next 3 bars
                max_high_3 = np.max(highs[i+1:i+4])
                min_low_3 = np.min(lows[i+1:i+4])
                mfe_buy_3 = (max_high_3 - curr_c) / curr_c * 100.0
                mae_buy_3 = (min_low_3 - curr_c) / curr_c * 100.0

                mfe_sell_3 = (curr_c - min_low_3) / curr_c * 100.0
                mae_sell_3 = (curr_c - max_high_3) / curr_c * 100.0

                record = {
                    "ticker": ticker,
                    "date": df.index[i],
                    "kalman_oversold": kalman_oversold,
                    "bb_oversold": bb_oversold,
                    "confluence_oversold": kalman_oversold and bb_oversold,
                    "kalman_overbought": kalman_overbought,
                    "bb_overbought": bb_overbought,
                    "confluence_overbought": kalman_overbought and bb_overbought,
                    "ret_t1": ret_t1,
                    "ret_t2": ret_t2,
                    "ret_t3": ret_t3,
                    "ret_t5": ret_t5,
                    "mfe_buy_3": mfe_buy_3,
                    "mae_buy_3": mae_buy_3,
                    "mfe_sell_3": mfe_sell_3,
                    "mae_sell_3": mae_sell_3,
                }

                if kalman_oversold or bb_oversold:
                    results_oversold.append(record)
                if kalman_overbought or bb_overbought:
                    results_overbought.append(record)

        except Exception as e:
            print(f"Error testing {ticker}: {e}")

    df_os = pd.DataFrame(results_oversold)
    df_ob = pd.DataFrame(results_overbought)

    print(f"\nTotal Bar Dianalisis: {total_bars} bars across {len(TICKERS)} tickers")
    
    # === ANALISIS OVERSOLD (PULLBACK EXTREME -> REBOUND BUY) ===
    print("\n" + "=" * 50)
    print("1. PULLBACK / OVERSOLD: KALMAN ATR STRETCH vs BOLLINGER BAND")
    print("=" * 50)

    # 1. Co-occurrence: Jika tembus Kalman Stretch, berapa % keluar BB?
    k_os = df_os[df_os["kalman_oversold"]]
    k_and_bb = df_os[df_os["confluence_oversold"]]
    bb_os = df_os[df_os["bb_oversold"]]

    p_bb_given_k = (len(k_and_bb) / len(k_os) * 100.0) if len(k_os) > 0 else 0
    print(f"Total Event Kalman Oversold (<= Kalman - {ATR_MULTIPLIER}x ATR): {len(k_os)}")
    print(f"Total Event Bollinger Band Lower Breach: {len(bb_os)}")
    print(f"Total Event Konfluensi KEDUANYA: {len(k_and_bb)}")
    print(f"--> KORELASI CO-OCCURRENCE: Jika tembus Kalman Stretch, probabilitas tembus Lower BB adalah {p_bb_given_k:.1f}%")

    # Winrate perbandingan
    def get_stats(subset, direction="buy"):
        if len(subset) == 0:
            return {}
        if direction == "buy":
            win_t1 = (subset["ret_t1"] > 0).mean() * 100
            win_t2 = (subset["ret_t2"] > 0).mean() * 100
            win_t3 = (subset["ret_t3"] > 0).mean() * 100
            win_t5 = (subset["ret_t5"] > 0).mean() * 100
            avg_mfe = subset["mfe_buy_3"].mean()
            avg_mae = subset["mae_buy_3"].mean()
            avg_ret3 = subset["ret_t3"].mean()
        else:
            win_t1 = (subset["ret_t1"] < 0).mean() * 100
            win_t2 = (subset["ret_t2"] < 0).mean() * 100
            win_t3 = (subset["ret_t3"] < 0).mean() * 100
            win_t5 = (subset["ret_t5"] < 0).mean() * 100
            avg_mfe = subset["mfe_sell_3"].mean()
            avg_mae = subset["mae_sell_3"].mean()
            avg_ret3 = (-subset["ret_t3"]).mean()
            
        return {
            "count": len(subset),
            "win_t1": win_t1,
            "win_t2": win_t2,
            "win_t3": win_t3,
            "win_t5": win_t5,
            "avg_mfe_3d": avg_mfe,
            "avg_mae_3d": avg_mae,
            "avg_ret_t3": avg_ret3
        }

    stats_bb_only = get_stats(bb_os, "buy")
    stats_k_only = get_stats(k_os, "buy")
    stats_confluence = get_stats(k_and_bb, "buy")

    print("\n--- PERBANDINGAN PERFORMA REBOUND (PULLBACK PEMBALIKAN ARAH KE ATAS) ---")
    print(f"A. Hanya Lower BB Breach      : N={stats_bb_only['count']} | Win T+1: {stats_bb_only['win_t1']:.1f}% | Win T+3: {stats_bb_only['win_t3']:.1f}% | Avg Rebound 3D: +{stats_bb_only['avg_mfe_3d']:.2f}% | Max Drawdown: {stats_bb_only['avg_mae_3d']:.2f}%")
    print(f"B. Hanya Kalman Stretch       : N={stats_k_only['count']} | Win T+1: {stats_k_only['win_t1']:.1f}% | Win T+3: {stats_k_only['win_t3']:.1f}% | Avg Rebound 3D: +{stats_k_only['avg_mfe_3d']:.2f}% | Max Drawdown: {stats_k_only['avg_mae_3d']:.2f}%")
    print(f"C. KONFLUENSI KEDUANYA (EMAS) : N={stats_confluence['count']} | Win T+1: {stats_confluence['win_t1']:.1f}% | Win T+3: {stats_confluence['win_t3']:.1f}% | Avg Rebound 3D: +{stats_confluence['avg_mfe_3d']:.2f}% | Max Drawdown: {stats_confluence['avg_mae_3d']:.2f}%")

    # === ANALISIS OVERBOUGHT (MARKUP EXTREME -> DROP REVERSAL) ===
    print("\n" + "=" * 50)
    print("2. MARKUP / OVERBOUGHT: KALMAN ATR STRETCH vs BOLLINGER BAND")
    print("=" * 50)

    k_ob = df_ob[df_ob["kalman_overbought"]]
    k_and_bb_ob = df_ob[df_ob["confluence_overbought"]]
    bb_ob = df_ob[df_ob["bb_overbought"]]

    p_bb_given_k_ob = (len(k_and_bb_ob) / len(k_ob) * 100.0) if len(k_ob) > 0 else 0
    print(f"Total Event Kalman Overbought (>= Kalman + {ATR_MULTIPLIER}x ATR): {len(k_ob)}")
    print(f"Total Event Bollinger Band Upper Breach: {len(bb_ob)}")
    print(f"Total Event Konfluensi KEDUANYA: {len(k_and_bb_ob)}")
    print(f"--> KORELASI CO-OCCURRENCE: Jika tembus Kalman Stretch, probabilitas tembus Upper BB adalah {p_bb_given_k_ob:.1f}%")

    stats_bb_only_ob = get_stats(bb_ob, "sell")
    stats_k_only_ob = get_stats(k_ob, "sell")
    stats_confluence_ob = get_stats(k_and_bb_ob, "sell")

    print("\n--- PERBANDINGAN PERFORMA DROP/RETRACEMENT (PEMBALIKAN ARAH KE BAWAH) ---")
    print(f"A. Hanya Upper BB Breach      : N={stats_bb_only_ob['count']} | Win T+1: {stats_bb_only_ob['win_t1']:.1f}% | Win T+3: {stats_bb_only_ob['win_t3']:.1f}% | Avg Drop 3D: -{stats_bb_only_ob['avg_mfe_3d']:.2f}% | Max Extension: +{abs(stats_bb_only_ob['avg_mae_3d']):.2f}%")
    print(f"B. Hanya Kalman Stretch       : N={stats_k_only_ob['count']} | Win T+1: {stats_k_only_ob['win_t1']:.1f}% | Win T+3: {stats_k_only_ob['win_t3']:.1f}% | Avg Drop 3D: -{stats_k_only_ob['avg_mfe_3d']:.2f}% | Max Extension: +{abs(stats_k_only_ob['avg_mae_3d']):.2f}%")
    print(f"C. KONFLUENSI KEDUANYA (EMAS) : N={stats_confluence_ob['count']} | Win T+1: {stats_confluence_ob['win_t1']:.1f}% | Win T+3: {stats_confluence_ob['win_t3']:.1f}% | Avg Drop 3D: -{stats_confluence_ob['avg_mfe_3d']:.2f}% | Max Extension: +{abs(stats_confluence_ob['avg_mae_3d']):.2f}%")

if __name__ == "__main__":
    run_proof_of_concept()
