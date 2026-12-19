"""Tests for OnionCoin v0.2 deterministic economic viability simulator."""

from __future__ import annotations

import hashlib
import json

from satoshi_bench.benchmark import _canonical_bytes
from satoshi_bench.cli import main
from satoshi_bench.onion_economics import (
    ONION_ECON_SCHEMA,
    OnionEconomicParams,
    simulate_onioncoin_economics,
)


def test_onioncoin_economics_breakeven_and_invariants():
    rep = simulate_onioncoin_economics()
    assert rep["schema"] == ONION_ECON_SCHEMA
    assert rep["invariants"]["post_genesis_emission"] == 0
    assert rep["invariants"]["compounding_bond_yield"] is False
    assert rep["parameters"]["llm_tokens_per_stream"] == 4096 * 512
    assert rep["breakeven"]["streams_per_epoch_ceil"] == 700

    by_name = {r["scenario"]: r for r in rep["volume_scenarios"]}
    assert not by_name["bootstrap_baixa_demanda"]["validator_sustainable"]
    assert by_name["escala_hub_ia"]["validator_sustainable"]
    assert not rep["deflation_stress"]["unit_exhaustion_risk"]

    core = {k: v for k, v in rep.items() if k != "sha256"}
    assert hashlib.sha256(_canonical_bytes(core)).hexdigest() == rep["sha256"]


def test_onioncoin_economics_remainder_burn_and_cli(tmp_path):
    # 50_000_003 % 5 = 3 nano-onion burned per tx
    params = OnionEconomicParams(fee_nano_per_open=50_000_003)
    rep = simulate_onioncoin_economics(params)
    assert rep["parameters"]["remainder_burned_nano_per_tx"] == 3
    row = rep["volume_scenarios"][0]
    assert row["distributed_fees_nano"] + row["remainder_burned_nano"] == row["gross_fees_nano"]

    out_json = tmp_path / "onion_econ.json"
    out_html = tmp_path / "onion_econ.html"
    assert main(["onion-economics", "--out-json", str(out_json), "--out-html", str(out_html)]) == 0
    loaded = json.loads(out_json.read_text(encoding="utf-8"))
    assert loaded["schema"] == ONION_ECON_SCHEMA
    assert "OnionCoin v0.2" in out_html.read_text(encoding="utf-8")
