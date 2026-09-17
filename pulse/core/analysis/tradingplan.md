# FIOS Structural Trading Plan: [TICKER]

---

## 1. Market Regime
* **IHSG Context:** [Bullish / Bearish / Sideways / High Volatility Distribution]
* **Sector Dynamic:** [Outperforming / Neutral / Underperforming]
* **Institutional Flow:** [Net Foreign Buy / Foreign Sell / Domestic Accumulation / No Volume]

---

## 2. Trend & Phase
* **Primary Trend (Weekly):** [Uptrend / Downtrend / Consolidation]
* **Secondary Trend (Daily):** [Uptrend / Pullback / Downtrend]
* **Phase:** [Accumulation / Markup / Distribution / Markdown]

---

## 3. Structure
* **Key Swing High:** `Rp [PRICE]`
* **Key Swing Low:** `Rp [PRICE]`
* **Current Market Structure:** [BOS (Break of Structure) / CHoCH (Change of Character) / Range Bound]
* **Liquidity Map:** 
  * Equal Highs (EQH) / Traps: `Rp [PRICE]`
  * Equal Lows (EQL) / Liquidity Swept: `Rp [PRICE]`

---

## 4. Entry Zone
* **Entry Logic:** [Pullback Order Block / Breakout Retest / Liquidity Sweep Reversal]
* **Optimal Entry Range:** `Rp [MIN_PRICE]` – `Rp [MAX_PRICE]`
* **Trigger Condition:** [Volume Spike + Rejection Wick / VWAP Holding / Closing > EMA20]

---

## 5. Invalidation / SL
* **Structural Level:** `Rp [PRICE]` *(Di bawah Swing Low / Order Block / Demand Zone terdekat)*
* **Buffer Strategy:** Subtraksi `0.5 × ATR(14)` dari Structural Level untuk menghindari false breakout/liquidity sweep.
* **Final Hard Stop-Loss:** `Rp [SL_PRICE]` *(Invalidation %: X.X%)*

---

## 6. Resistance Map
* **R1 (Nearest Structural Resistance / Gap Fill):** `Rp [PRICE]`
* **R2 (Major Swing High / Unfilled Order Block):** `Rp [PRICE]`
* **R3 (Liquidity Pool / Historical High):** `Rp [PRICE]`

---

## 7. Realistic TP Map
* **TP1 (Conservative - 50% Position Reduction):** `Rp [PRICE]` *(Atas dasar R1 / Min. ATR Shift)*
* **TP2 (Base Scenario - Trailing Stop Activation):** `Rp [PRICE]` *(Atas dasar R2 / Major Structure)*
* **TP3 (Runner - Liquidity Target):** `Rp [PRICE]` *(Atas dasar R3 / Uncharted Expansion)*

---

## 8. Structural R:R Ratio
* **Risk (Entry to SL):** `Rp [RISK_PTS]` (`X.X%`)
* **Reward to TP1:** `Rp [REWARD_TP1]` (`X.X%`) $\rightarrow$ **R:R TP1:** `1 : [RATIO_1]`
* **Reward to TP2:** `Rp [REWARD_TP2]` (`X.X%`) $\rightarrow$ **R:R TP2:** `1 : [RATIO_2]`
* **Minimum Threshold Check:** [PASSED (R:R TP1 ≥ 1:1.5) / FAILED]

---

## 9. Room / ATR Evaluation
* **ATR (14):** `Rp [ATR_VALUE]`
* **Distance to TP1:** `[DIST_TP1]` Pts (`X.X × ATR`)
* **Room Quality:** [SUFFICIENT (> 1.5 ATR to R1) / CROWDED (< 1.5 ATR to R1)]
* *Catatan:* Jika ruang ke Resistance < 1.5 ATR, potensi profit tergerus noise harian.

---

## 10. Execution Risk
* **Gap Risk:** [Low / Medium / High] *(Evaluasi riwayat gap opening)*
* **Liquidity / Orderbook Depth:** [Liquid (> 10M Avg Vol) / Illiquid / ARA-ARB Heavy]
* **Slippage Allowance:** `Rp [SLIPPAGE]` (Maksimal `X` bid/offer step)

---

## 11. Position Sizing
* **Total Portfolio Equity:** `Rp [EQUITY]`
* **Risk Per Trade (%):** `[1.0% - 2.0%]` = `Rp [RISK_AMOUNT]`
* **Calculated Position Size:** `[RISK_AMOUNT] / (Entry - SL)` = `[SHARES]` (`[LOTS]` Lot)
* **Capital Allocation:** `Rp [TOTAL_CAPITAL_ALLOCATED]` (`X.X%` dari Portofolio)

---

## 12. Trade Decision
**Final Output:** `[ BUY / WAIT / AVOID ]`

* **Execution Rules:**
  1. Jika **Decision = BUY**: Submit Limit Order di Entry Zone dengan SL & Sizing tertera.
  2. Jika **Decision = WAIT**: Pasang Price Alert di `Rp [ENTRY_MAX]` dan konfirmasi volume.
  3. Jika **Decision = AVOID**: Structural R:R < 1:1.5 atau Room ke R1 < 1.5 ATR.

## 13. Contoh Output ke USER
*DEFAULT OUTPUT*

-— · BMRI · TRADING PLAN · ──

🔴 Bearish | Phase: Distribution
⚠️ Foreign: Net Sell -Rp212,5M | Momentum: Bearish

🎯 Entry 4.175–4.200 | Ideal 4.175
🛑 SL 4.125 | Risk -1,79%

TP1 4.225 | TP2 4.260 | TP3 4.330

⚖️ R:R TP2 1:0.80 ❌
📐 Room 0.97 ATR | Crowded

📌 Wait for deeper pullback
⚠️ R:R <1.5 | Foreign Net Sell

STATUS: 🚨 AVOID 🚨


* WA/telegram (10 baris atau 500 char)*

-— · BMRI · TRADING PLAN · ──
🔴 Bearish | Distribution | RSI 45
⚠️ Foreign Net Sell -Rp212,5M
🎯 Entry 4.175–4.200 | Ideal 4.175
🛑 SL 4.125 | Risk -1,79%
TP1 4.225 | TP2 4.260 | TP3 4.330
⚖️ R:R 1:0.80 ❌ | Base TP2
📐 ATR Room 0.97x | Structure Crowded
📌 Plan: Deeper pullback
STATUS: 🚨 AVOID
