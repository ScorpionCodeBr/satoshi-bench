"""Item 5, slice 3: the satoshi-mirror profile runs Mirror's REAL engine.

The oracle here is independent: the post-shock collateral ratio is
recomputed from first principles with exact ``Fraction`` arithmetic --
CR1 = CR0 * (1 + btc_move) / (1 + asset_move) with the Class A line
(1.80 target, 1.50 liquidation, inclusive) -- in this file. Nothing
imports the sibling's math as its own oracle; the sibling engine is
only executed, and its provenance is pinned by the SHA-256 of the
executed engine file itself (the engine emits no report digest).

Tests skip cleanly when the sibling checkout is absent (e.g. CI).
"""

from __future__ import annotations

import hashlib
import json
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from satoshi_bench.benchmark import _canonical_bytes
from satoshi_bench.cli import main
from satoshi_bench.real_engines import (
    RealEngineUnavailable,
    compare_mirror,
    find_sibling_engine,
    run_mirror_real_engine,
)

try:
    find_sibling_engine("satoshi-mirror")
    _SIBLING_PRESENT = True
except RealEngineUnavailable:
    _SIBLING_PRESENT = False

pytestmark = pytest.mark.skipif(
    not _SIBLING_PRESENT, reason="satoshi-mirror sibling checkout not present"
)

SHOCKS = ("-0.15", "-0.30", "-0.50", "-0.70", "0.30", "0.50")
Q4 = Decimal("0.0001")
CR0 = Fraction(9, 5)        # Class A target 1.80
LIQ = Fraction(3, 2)        # Class A liquidation 1.50 (inclusive line)


def _q4(value: Fraction) -> str:
    dec = Decimal(value.numerator) / Decimal(value.denominator)
    return str(dec.quantize(Q4, rounding=ROUND_HALF_EVEN))


def _oracle_row(shock: str, asset_move: str = "0") -> dict:
    """First-principles exact outcome of the two-legged CR rule."""
    cr = CR0 * (1 + Fraction(shock)) / (1 + Fraction(asset_move))
    liquidated = cr <= LIQ
    return {
        "post_shock_cr": _q4(cr),
        "status": "liquidate" if liquidated else "healthy",
        "engine_status": "LIQ" if liquidated else "ok",
        "undercollateralized": cr < 1,
    }


def test_real_engine_rows_match_independent_oracle():
    real = run_mirror_real_engine()
    assert len(real["rows"]) == len(SHOCKS)
    for row, shock in zip(real["rows"], SHOCKS):
        expected = _oracle_row(shock)
        assert row["post_shock_cr"] == expected["post_shock_cr"], shock
        assert row["status"] == expected["status"], shock
        assert row["engine_status"] == expected["engine_status"], shock
        assert row["undercollateralized"] is expected["undercollateralized"], shock


def test_simultaneous_asset_move_matches_independent_oracle():
    real = run_mirror_real_engine()
    for row, shock in zip(real["simultaneous_asset_plus_10pct"], SHOCKS):
        expected = _oracle_row(shock, asset_move="0.10")
        assert row["post_shock_cr"] == expected["post_shock_cr"], shock
        assert row["status"] == expected["status"], shock
    # Even the mildest BTC shock liquidates when the asset rises +10%.
    mildest = real["simultaneous_asset_plus_10pct"][0]
    assert mildest["shock_pct"] == "-15.00"
    assert mildest["status"] == "liquidate"
    assert mildest["post_shock_cr"] == "1.3909"


def test_engine_provenance_is_the_executed_file_itself():
    real = run_mirror_real_engine()
    path = Path(real["engine_file"])
    assert path.name == "simulate.py"
    assert real["engine_file_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert real["asset_class"] == "A"
    assert real["class_target_cr"] == "1.8000"
    assert real["class_liquidation_cr"] == "1.5000"
    # Class A survives at most a 1 - 1.50/1.80 = 1/6 flat BTC drop.
    assert real["max_survivable_btc_drop"] == _q4(1 - LIQ / CR0) == "0.1667"


def test_comparison_known_divergences():
    comparison = compare_mirror()
    rows = {r["shock_pct"]: r for r in comparison["rows"]}
    # -30%: stylized still healthy (1.2250 >= its 1.20 line); the real
    # Class A engine already liquidates (1.2600 <= its 1.50 line).
    assert rows["-30.00"]["stylized_status"] == "healthy"
    assert rows["-30.00"]["real_engine_status"] == "liquidate"
    assert rows["-30.00"]["status_match"] is False
    # -50%/-70%: labels differ (liquidate vs insolvent) but both sides
    # are undercollateralized -- a taxonomy split, recorded as such.
    for shock in ("-50.00", "-70.00"):
        assert rows[shock]["stylized_status"] == "insolvent"
        assert rows[shock]["real_engine_status"] == "liquidate"
        assert rows[shock]["real_engine_undercollateralized"] is True
        assert rows[shock]["status_match"] is False
    assert comparison["summary"]["status_matches"] == 3
    assert comparison["summary"]["status_mismatches"] == 3
    # The stylized profile implies more than double the real survivable drop.
    assert comparison["stylized_profile"]["max_survivable_btc_drop"] == "0.3143"
    assert comparison["real_engine_class"]["max_survivable_btc_drop"] == "0.1667"


def test_comparison_digest_self_consistent():
    comparison = compare_mirror()
    core = {k: v for k, v in comparison.items() if k != "sha256"}
    assert comparison["sha256"] == hashlib.sha256(_canonical_bytes(core)).hexdigest()


def test_cli_real_engine_mirror(tmp_path):
    out = tmp_path / "comparison.json"
    md = tmp_path / "comparison.md"
    assert main(["real-engine", "--profile", "satoshi-mirror",
                 "--out-json", str(out), "--out-md", str(md)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == "satoshi-bench-real-engine-v1"
    assert data["profile"] == "satoshi-mirror"
    assert data["summary"]["total_scenarios"] == 6
    assert "satoshi-mirror (Satoshi Mirror)" in md.read_text(encoding="utf-8")
