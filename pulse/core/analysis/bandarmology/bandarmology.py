from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class MarketCapLayer(Enum):
    BIG_CAP = "LQ45/BigCap"
    MID_SMALL_CAP = "Mid/SmallCap"


class Phase(Enum):
    EARLY_ACCUM = "Early Accumulation"
    LATE_ACCUM = "Late Accumulation (Markup Ready)"
    MARKUP = "Markup Phase"
    DISTRIBUTION = "Distribution"
    NEUTRAL = "Neutral / Fragmented"


@dataclass
class TradeData:
    symbol: str
    current_price: float
    market_cap_layer: MarketCapLayer
    total_volume: float
    total_value: float
    net_buy_brokers: Dict[str, float]  # {'AK': 5000000000, ...} dalam IDR
    net_buy_volumes: Dict[str, float]  # {'AK': 50000, ...} dalam Lot
    net_sell_brokers: Dict[str, float]
    foreign_net_val: float
    accum_days_streak: int

    @classmethod
    def from_broker_summary(cls, summary: Any, stock_info: Any = None, streak: int = 1) -> "TradeData":
        current_price = float(getattr(stock_info, "current_price", 0.0) or getattr(summary, "current_price", 0.0) or 0.0)
        market_cap = float(getattr(stock_info, "market_cap", 0.0) or 0.0)
        
        top_buyers = getattr(summary, "top_buyers", []) or []
        
        # If current_price missing, estimate from top buyers using buy_avg_price or val/(lot*100)
        if current_price <= 1.0:
            est_prices = []
            for b in top_buyers:
                px = float(getattr(b, "buy_avg_price", 0.0) or 0.0)
                if px > 1.0:
                    est_prices.append(px)
                else:
                    val = float(getattr(b, "net_value", 0.0) or getattr(b, "buy_value", 0.0) or 0.0)
                    lot = float(getattr(b, "net_lot", 0.0) or getattr(b, "buy_lot", 0.0) or getattr(b, "net_volume", 0.0) or 0.0)
                    if val > 0 and lot > 0:
                        px_share = val / (lot * 100.0)
                        if 10.0 <= px_share <= 1000000.0:
                            est_prices.append(px_share)
            if est_prices:
                current_price = sum(est_prices) / len(est_prices)
            else:
                current_price = 100.0

        # Big Cap if >= 10 Trillion IDR or LQ45 ticker
        layer = MarketCapLayer.BIG_CAP if market_cap >= 10_000_000_000_000 else MarketCapLayer.MID_SMALL_CAP

        net_buy_brokers = {}
        net_buy_volumes = {}
        for b in top_buyers:
            code = getattr(b, "broker_code", None)
            if code:
                net_val = float(getattr(b, "net_value", 0.0) or getattr(b, "buy_value", 0.0) or 0.0)
                lot = float(getattr(b, "net_lot", 0.0) or getattr(b, "buy_lot", 0.0) or getattr(b, "net_volume", 0.0) or 0.0)
                net_buy_brokers[code] = net_val
                net_buy_volumes[code] = lot

        net_sell_brokers = {}
        top_sellers = getattr(summary, "top_sellers", []) or []
        for s in top_sellers:
            code = getattr(s, "broker_code", None)
            if code:
                net_sell_brokers[code] = float(getattr(s, "net_value", 0.0) or getattr(s, "sell_value", 0.0) or 0.0)

        total_value = float(getattr(summary, "total_buy_value", 0.0) or getattr(summary, "total_value", 0.0) or sum(net_buy_brokers.values()) or 1.0)
        total_volume = float(getattr(summary, "total_volume", 0.0) or getattr(stock_info, "volume", 0.0) or 0.0)
        foreign_net = float(getattr(summary, "foreign_net_value", getattr(summary, "foreign_net", 0.0)) or 0.0)

        return cls(
            symbol=getattr(summary, "ticker", getattr(stock_info, "ticker", "UNKNOWN")),
            current_price=current_price,
            market_cap_layer=layer,
            total_volume=total_volume,
            total_value=total_value,
            net_buy_brokers=net_buy_brokers,
            net_buy_volumes=net_buy_volumes,
            net_sell_brokers=net_sell_brokers,
            foreign_net_val=foreign_net,
            accum_days_streak=streak,
        )


class BandarmologyAnalyzer:
    def __init__(self):
        # Update Profil Broker IHSG
        self.SMART_MONEY_FOREIGN = {"AI", "AK", "BK", "BB", "LG", "KZ", "ZP", "MS", "CS"}
        self.BANDAR_SPECULATIVE = {"MG", "EP", "DR", "CP"}
        self.RETAIL_BROKERS = {"YP", "CC", "XC", "XA", "AZ", "KI", "YO", "SQ", "YB", "PD"}
        self.LOCAL_INSTITUTIONS = {"NI", "OD", "TP", "IF"}

    def calculate_bandar_avg_cost(self, trade_data: TradeData, top_n: int = 3) -> float:
        """Menghitung Harga Rata-Rata Bandar (Top N Buyers)"""
        sorted_buyers = sorted(
            trade_data.net_buy_brokers.items(), key=lambda x: x[1], reverse=True
        )[:top_n]
        
        total_val = sum(val for _, val in sorted_buyers)
        total_vol_lot = sum(trade_data.net_buy_volumes.get(broker, 0) for broker, _ in sorted_buyers)

        if total_vol_lot <= 0 or total_val <= 0:
            return trade_data.current_price

        # 1 Lot = 100 lembar saham -> Cost = total_val / (total_vol_lot * 100)
        avg_cost = total_val / (total_vol_lot * 100.0)
        
        # Ketat: Sanity guardrail terhadap current_price
        # Jika deviasi harga modal bandar > 35% dari harga berjalan, gunakan harga saham berjalan
        if trade_data.current_price > 1.0:
            if avg_cost < trade_data.current_price * 0.65 or avg_cost > trade_data.current_price * 1.35:
                return trade_data.current_price

        return avg_cost

    def calculate_concentration_ratio(self, trade_data: TradeData, top_n: int = 3) -> float:
        """Menghitung Top N Concentration Ratio (CR) %"""
        sorted_buyers = sorted(trade_data.net_buy_brokers.items(), key=lambda x: x[1], reverse=True)[:top_n]
        top_buyers_val = sum(val for _, val in sorted_buyers)
        
        if trade_data.total_value == 0:
            return 0.0
        return (top_buyers_val / trade_data.total_value) * 100

    def evaluate_phase_and_signals(self, trade_data: TradeData, cr3: float, bandar_avg: float) -> dict:
        """Mengevaluasi fase akumulasi dan sinyal trading berdasarkan layer saham"""
        streak = trade_data.accum_days_streak
        layer = trade_data.market_cap_layer
        price = trade_data.current_price
        
        # Determine Minimum Days Threshold based on Liquidity Layer
        min_streak_markup = 7 if layer == MarketCapLayer.BIG_CAP else 3

        # Smart Money vs Retail Net Flow
        sm_net = sum(val for b, val in trade_data.net_buy_brokers.items() if b in self.SMART_MONEY_FOREIGN)
        retail_net = sum(val for b, val in trade_data.net_sell_brokers.items() if b in self.RETAIL_BROKERS)

        # Determine Phase
        if streak >= min_streak_markup and cr3 >= 25.0:
            phase = Phase.LATE_ACCUM
        elif streak >= 2 and cr3 >= 15.0:
            phase = Phase.EARLY_ACCUM
        elif retail_net < 0 and sm_net > 0:
            phase = Phase.MARKUP
        elif cr3 < 10.0:
            phase = Phase.NEUTRAL
        else:
            phase = Phase.DISTRIBUTION

        # Margin of Safety Zone
        if bandar_avg > 0:
            price_diff_pct = ((price - bandar_avg) / bandar_avg) * 100
        else:
            price_diff_pct = 0.0

        if price_diff_pct <= 3.0:
            safety_zone = "SAFE ZONE (Dekat Harga Bandar)"
        elif 3.0 < price_diff_pct <= 8.0:
            safety_zone = "MODERATE (Masih Wajar)"
        else:
            safety_zone = "HIGH RISK (Harga jauh di atas Avg Bandar)"

        # Recommendation Engine
        if phase == Phase.LATE_ACCUM and price_diff_pct <= 5.0:
            rec = "STRONG BUY - Siap Markup & Harga Masih Ideal"
        elif phase in [Phase.EARLY_ACCUM, Phase.LATE_ACCUM]:
            rec = "BUY ON DIP - Tunggu mendekati Avg Bandar"
        elif phase == Phase.MARKUP:
            rec = "HOLD / TAKE PROFIT GRADUALLY"
        else:
            rec = "AVOID / AWAIT CLEAR ACCUMULATION"

        return {
            "phase": phase.value,
            "bandar_avg": bandar_avg,
            "cr3": cr3,
            "price_diff_pct": price_diff_pct,
            "safety_zone": safety_zone,
            "recommendation": rec,
            "smart_money_net": sm_net
        }

    def analyze(self, trade_data: TradeData) -> str:
        bandar_avg = self.calculate_bandar_avg_cost(trade_data)
        cr3 = self.calculate_concentration_ratio(trade_data)
        metrics = self.evaluate_phase_and_signals(trade_data, cr3, bandar_avg)

        # Output Builder
        top_buyers = ", ".join(dict(sorted(trade_data.net_buy_brokers.items(), key=lambda x: x[1], reverse=True)[:3]).keys())
        top_sellers = ", ".join(dict(sorted(trade_data.net_sell_brokers.items(), key=lambda x: x[1], reverse=True)[:3]).keys())

        report = f"""
=================================================================
BANDARMOLOGY REPORT: {trade_data.symbol} ({trade_data.market_cap_layer.value})
=================================================================
PHASE         : {metrics['phase']}
CONCENTRATION : CR3 = {metrics['cr3']:.1f}% ({'High Control' if metrics['cr3'] >= 25 else 'Moderate'})
AKUM STRATEGY : Streak {trade_data.accum_days_streak} Hari

-----------------------------------------------------------------
PRICE vs BANDAR COST
-----------------------------------------------------------------
  Current Price   : Rp {trade_data.current_price:,.0f}
  Bandar Avg Cost : Rp {metrics['bandar_avg']:,.0f} ({metrics['price_diff_pct']:+.1f}%)
  Safety Status   : {metrics['safety_zone']}

-----------------------------------------------------------------
FLOW & BROKER COMPOSITION
-----------------------------------------------------------------
  Foreign Net     : Rp {trade_data.foreign_net_val / 1e9:+.1f}B
  Smart Money Net : Rp {metrics['smart_money_net'] / 1e9:+.1f}B
  Top 3 Buyers    : {top_buyers}
  Top 3 Sellers   : {top_sellers}

-----------------------------------------------------------------
RECOMMENDATION
-----------------------------------------------------------------
  ACTION     : {metrics['recommendation']}
  BUY ZONE   : Rp {metrics['bandar_avg'] * 0.98:,.0f} - Rp {metrics['bandar_avg'] * 1.03:,.0f}
  STOP LOSS  : Rp {metrics['bandar_avg'] * 0.95:,.0f} (Breakdown -5% Avg Bandar)
=================================================================
"""
        return report


# Contoh Penggunaan
if __name__ == "__main__":
    sample_data = TradeData(
        symbol="BBCA",
        current_price=10200,
        market_cap_layer=MarketCapLayer.BIG_CAP,
        total_volume=500000,
        total_value=510000000000,  # 510 Miliar
        net_buy_brokers={"AK": 120000000000, "BK": 80000000000, "KZ": 45000000000},
        net_buy_volumes={"AK": 121000, "BK": 81000, "KZ": 45500},  # Lot
        net_sell_brokers={"YP": 60000000000, "CC": 40000000000, "XC": 30000000000},
        foreign_net_val=245500000000,
        accum_days_streak=8
    )

    analyzer = BandarmologyAnalyzer()
    print(analyzer.analyze(sample_data))