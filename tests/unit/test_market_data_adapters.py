import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from intraday_radar.adapters.market_data_adapters import KrakenBtcSpotAdapter, Mt5MarketDataAdapter
from intraday_radar.application.market_event import BoundedMarketEventQueue, EventKind


def test_kraken_parser_ticker_valid_and_ignores_other_channels():
    assert KrakenBtcSpotAdapter.parse({"channel":"heartbeat"}) is None
    parsed = KrakenBtcSpotAdapter.parse({
        "channel":"ticker","data":[{"symbol":"BTC/USD","bid":"100.1","ask":"100.2","last":"100.15","timestamp":"2026-01-01T00:00:00Z"}]
    })
    assert parsed["bid"] == 100.1
    assert round(parsed["spread_usd"], 2) == 0.1


def test_kraken_parser_rejects_invalid_market():
    parsed = KrakenBtcSpotAdapter.parse({
        "channel":"ticker","data":[{"symbol":"BTC/USD","bid":"0","ask":"0","last":"0"}]
    })
    assert parsed is None


def test_mt5_adapter_publishes_normalized_event():
    class FakeMT5:
        def symbol_select(self, symbol, enable): return True
        def symbol_info_tick(self, symbol):
            return SimpleNamespace(bid=1.1, ask=1.2, last=1.15, volume=2.0,
                                   time=1767225600, time_msc=1767225600000)
        def last_error(self): return (0, "ok")

    async def run():
        queue=BoundedMarketEventQueue(10)
        adapter=Mt5MarketDataAdapter(queue,["EURUSD"],mt5_module=FakeMT5())
        n=await adapter.poll_once()
        assert n==1 and queue.depth==1
        ev=await queue.consume()
        assert ev.kind==EventKind.QUOTE and ev.source=="MT5"
        assert ev.instrument=="EURUSD" and ev.payload["bid"]==1.1
        queue.task_done()
        await queue.join()
    asyncio.run(run())


def test_mt5_adapter_rejects_empty_symbols():
    try:
        Mt5MarketDataAdapter(BoundedMarketEventQueue(),[])
    except ValueError as exc:
        assert "symbols" in str(exc)
    else:
        raise AssertionError("expected ValueError")
