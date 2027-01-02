"""Unit tests for Satoshi Bench."""

from __future__ import annotations

from decimal import Decimal

import pytest

from satoshi_bench.benchmark import (
    DEFAULT_PROFILES,
    evaluate_shock,
    render_html_report,
    run_benchmark,
    simulate_sideways_drag,
)
from satoshi_bench.cli import main


def test_benchmark_is_deterministic_and_self_hashed():
    r1 = run_benchmark()
    r2 = run_benchmark()
    assert r1 == r2
    assert len(r1["sha256"]) == 64
    assert r1["summary"]["total_scenarios"] == len(DEFAULT_PROFILES) * 6


def test_severe_shock_triggers_insolvency_for_lower_cr():
    satoshi_usd = DEFAULT_PROFILES[0]
    row = evaluate_shock(satoshi_usd, Decimal("-0.70"))
    assert row["status"] == "insolvent"
    assert Decimal(row["deficit_ratio"]) > Decimal("0")


def test_sideways_volatility_drag_is_negative():
    res = simulate_sideways_drag([Decimal("0.05"), Decimal("-0.05")] * 10)
    assert Decimal(res["btc_nav"]) < Decimal("1")
    assert Decimal(res["inverse_1x_nav"]) < Decimal("1")
    assert Decimal(res["volatility_drag"]) < Decimal("0")


def test_html_render_and_cli_outputs(tmp_path):
    report = run_benchmark()
    html = render_html_report(report)
    assert report["sha256"] in html
    assert "Satoshi Bench" in html

    out_json = tmp_path / "bench.json"
    out_html = tmp_path / "bench.html"
    assert main(["run", "--out-json", str(out_json), "--out-html", str(out_html)]) == 0
    assert out_json.exists() and out_html.exists()


def test_onioncoin_economics_validation():
    from satoshi_bench.onion_economics import OnionEconomicParams, simulate_onioncoin_economics
    import pytest
    with pytest.raises(ValueError, match="qc_signers deve estar entre"):
        simulate_onioncoin_economics(OnionEconomicParams(qc_signers=0))
    with pytest.raises(ValueError, match="qc_signers deve estar entre"):
        simulate_onioncoin_economics(OnionEconomicParams(qc_signers=8, validators_total=7))
    with pytest.raises(ValueError, match="max_steps fora do limite"):
        simulate_onioncoin_economics(OnionEconomicParams(max_steps=0))
    with pytest.raises(ValueError, match="max_steps fora do limite"):
        simulate_onioncoin_economics(OnionEconomicParams(max_steps=5000))
    with pytest.raises(ValueError, match="tokens_per_step e fee_nano_per_open devem ser positivos"):
        simulate_onioncoin_economics(OnionEconomicParams(fee_nano_per_open=0))
