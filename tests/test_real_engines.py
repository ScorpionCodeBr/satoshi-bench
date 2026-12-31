"""Item 5, slice 1: the satoshi-dollar profile runs SATD's REAL engine.

The oracle in this file is independent: post-shock CR, status and deficit
are recomputed here from first principles with exact ``Fraction``
arithmetic (collateral value = 1 BTC x shocked spot; CR = value / debt;
LIQUIDATED below the engine's 1.50 minimum CR; INSOLVENT when equity < 0;
deficit = max(0, 1 - CR)) and compared against the rows produced by
executing the sibling repo's own ``stress_matrix.py``. Nothing here
imports the sibling's math as its own oracle.

Tests skip cleanly when the sibling checkout is absent (e.g. CI), the
same pattern used for cross-repo interop elsewhere in the ecosystem.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from fractions import Fraction

import pytest

from satoshi_bench.benchmark import _canonical_bytes
from satoshi_bench.cli import main
from satoshi_bench.real_engines import (
    RealEngineUnavailable,
    compare_satd,
    find_sibling_engine,
    run_satd_real_engine,
)

try:
    find_sibling_engine("satoshi-dollar")
    _SIBLING_PRESENT = True
except RealEngineUnavailable:
    _SIBLING_PRESENT = False

pytestmark = pytest.mark.skipif(
    not _SIBLING_PRESENT, reason="satoshi-dollar sibling checkout not present"
)

SHOCKS = ("-0.15", "-0.30", "-0.50", "-0.70", "0.30", "0.50")


def _oracle_row(shock: str) -> dict:
    """First-principles recomputation of the SATD stress scenario."""
    factor = 1 + Fraction(shock)
    collateral_value = Fraction(60_000) * factor  # 1 BTC x shocked spot
    cr = collateral_value / Fraction(40_000)
    equity = collateral_value - Fraction(40_000)
    if equity < 0:
        status = "insolvent"
    elif cr < Fraction(3, 2):  # engine minimum CR = 15000 bps
        status = "liquidate"
    else:
        status = "healthy"
    deficit = max(Fraction(0), 1 - cr)
    q4 = Decimal("0.0001")
    return {
        "post_shock_cr": str(
            (Decimal(cr.numerator) / Decimal(cr.denominator)).quantize(q4)
        ),
        "status": status,
        "deficit_ratio": str(
            (Decimal(deficit.numerator) / Decimal(deficit.denominator)).quantize(q4)
        ),
    }


def test_real_engine_rows_match_independent_oracle():
    real = run_satd_real_engine()
    assert len(real["rows"]) == len(SHOCKS)
    for row, shock in zip(real["rows"], SHOCKS):
        expected = _oracle_row(shock)
        assert row["post_shock_cr"] == expected["post_shock_cr"], shock
        assert row["status"] == expected["status"], shock
        assert row["deficit_ratio"] == expected["deficit_ratio"], shock


def test_engine_digest_is_verified_and_tamper_evident():
    run_satd_real_engine()  # raises if the real digest does not verify
    # A tampered claim must fail the same independent verification.
    from satoshi_bench.real_engines import _verify_engine_digest

    with pytest.raises(RealEngineUnavailable):
        _verify_engine_digest({"sha256": "0" * 64, "scenarios": []})


def test_comparison_known_divergence_at_minus_15():
    comparison = compare_satd()
    rows = {r["shock_pct"]: r for r in comparison["rows"]}
    # Stylized liquidation threshold (1.10) vs real engine minimum CR (1.50).
    assert rows["-15.00"]["stylized_status"] == "healthy"
    assert rows["-15.00"]["real_engine_status"] == "liquidate"
    assert rows["-15.00"]["status_match"] is False
    # Everywhere else the two sides agree on status for the standard matrix.
    assert comparison["summary"]["status_mismatches"] == 1
    assert comparison["summary"]["status_matches"] == 5
    # Post-shock CR arithmetic agrees on every row.
    for row in comparison["rows"]:
        assert row["stylized_post_shock_cr"] == row["real_engine_post_shock_cr"]


def test_comparison_digest_self_consistent():
    comparison = compare_satd()
    core = {k: v for k, v in comparison.items() if k != "sha256"}
    assert comparison["sha256"] == hashlib.sha256(_canonical_bytes(core)).hexdigest()


def test_cli_real_engine(tmp_path):
    out = tmp_path / "comparison.json"
    md = tmp_path / "comparison.md"
    assert main(["real-engine", "--profile", "satoshi-dollar",
                 "--out-json", str(out), "--out-md", str(md)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == "satoshi-bench-real-engine-v1"
    assert data["summary"]["total_scenarios"] == 6
    assert "Real Engine Comparison" in md.read_text(encoding="utf-8")
