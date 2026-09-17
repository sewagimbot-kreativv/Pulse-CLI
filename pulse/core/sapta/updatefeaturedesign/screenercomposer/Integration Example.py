"""
Integration Example - FIOS Screener Composer

Contoh integrasi dan pemanggilan Screener Composer Engine secara asinkron.
"""

import asyncio
from importlib.machinery import SourceFileLoader

# Load Composer Engine
composer_module = SourceFileLoader(
    "screener_composer_engine",
    "pulse/core/sapta/updatefeaturedesign/screenercomposer/Screener Composer Engine.py"
).load_module()

ScreenerComposer = composer_module.ScreenerComposer
ScreenerComposerQuery = composer_module.ScreenerComposerQuery
UniverseType = composer_module.UniverseType
AbsorptionFilter = composer_module.AbsorptionFilter
CompressionFilter = composer_module.CompressionFilter
SqueezeFilter = composer_module.SqueezeFilter
AntiDistFilter = composer_module.AntiDistFilter
LiquidityTierFilter = composer_module.LiquidityTierFilter
RankByOption = composer_module.RankByOption
SaptaStatus = composer_module.SaptaStatus


async def main():
    composer = ScreenerComposer()

    # Query komposer kustom untuk mencari saham siap breakout (Pre-Markup)
    query = ScreenerComposerQuery(
        universe=UniverseType.TRENDING,
        style=SaptaStatus.PRE_MARKUP,
        trend="Bullish",
        absorption=AbsorptionFilter.ANY,
        compression=CompressionFilter.HIGH,
        bb_squeeze=SqueezeFilter.YES,
        anti_distribution=AntiDistFilter.PASS,
        liquidity_tier=LiquidityTierFilter.ALL,
        max_pe=30.0,
        max_rsi=70.0,
        rank_by=RankByOption.SETUP_SCORE,
        limit=10
    )

    print("Menjalankan FIOS Screener Composer...")
    results = await composer.execute(query)
    print(composer.format_cli_output(results, query))


if __name__ == "__main__":
    asyncio.run(main())