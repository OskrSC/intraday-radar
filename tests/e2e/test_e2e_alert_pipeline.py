from __future__ import annotations

import pytest


@pytest.mark.e2e
def test_e2e_price_alert_is_generated_and_persisted(
    e2e_components,
    e2e_event_factory,
):
    components = e2e_components

    event = e2e_event_factory(
        event_id="e2e-price-001",
        last=71000,
        spread_usd=1,
    )

    alerts = components["pipeline"]

    import asyncio

    generated = asyncio.run(alerts.process_event(event))

    assert len(generated) == 1
    assert generated[0].rule_id == "e2e_btc_price_above_70000"
    assert generated[0].instrument == "BTC/USD"
    assert generated[0].source == "E2E_SIMULATION"

    stored = components["repository"].list_alerts()

    assert len(stored) == 1
    assert stored[0]["alert_id"] == generated[0].alert_id

    assert components["pipeline"].metrics.events_processed == 1
    assert components["pipeline"].metrics.alerts_generated == 1
    assert components["pipeline"].metrics.alerts_persisted == 1


@pytest.mark.e2e
def test_e2e_spread_alert_is_generated(
    e2e_components,
    e2e_event_factory,
):
    components = e2e_components

    event = e2e_event_factory(
        event_id="e2e-spread-001",
        last=65000,
        spread_usd=5,
    )

    import asyncio

    generated = asyncio.run(
        components["pipeline"].process_event(event)
    )

    assert len(generated) == 1
    assert generated[0].rule_id == "e2e_btc_spread_above_3"

    assert components["repository"].count() == 1


@pytest.mark.e2e
def test_e2e_event_below_threshold_does_not_generate_alert(
    e2e_components,
    e2e_event_factory,
):
    components = e2e_components

    event = e2e_event_factory(
        event_id="e2e-normal-001",
        last=65000,
        spread_usd=1,
    )

    import asyncio

    generated = asyncio.run(
        components["pipeline"].process_event(event)
    )

    assert generated == []
    assert components["repository"].count() == 0
    assert components["pipeline"].metrics.events_processed == 1
    assert components["pipeline"].metrics.alerts_generated == 0
