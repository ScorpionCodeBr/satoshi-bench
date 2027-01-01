"""Item 5, slice 2: the btcdown-inverse profile runs BTCDOWN's REAL engine.

The oracle here is independent: for a single-day path through a -1x
daily-rebalanced token, the token factor is recomputed from first
principles as ``1 - shock`` (Fraction-exact), wiped out only when that
factor would be <= 0; the sideways drag oracle multiplies the 30 daily
factors out directly with ``Fraction`` in this file. Nothing imports the
sibling's math as its own oracle.

Tests skip cleanly when the sibling checkout is absent (e.g. CI).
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
    compare_btcdown,
    find_sibling_engine,
    run_btcdown_real_engine,
)

try:
    find_sibling_engine("btcdown-inverse")
    _SIBLING_PRESENT = True
except RealEngineUnavailable:
    _SIBLING_PRESENT = False

pytestmark = pytest.mark.skipif(
    not _SIBLING_PRESENT, reason="btcdown-inverse-token sibling checkout not present"
)

SHOCKS = ("-0.15", "-0.30", "-0.50", "-0.70", "0.30", "0.50")
Q4 = Decimal("0.0001")


def _q4(value: Fraction) -> str:
    return str((Decimal(value.numerator) / Decimal(value.denominator)).quantize(Q4))


def _oracle_row(shock: str) -> dict:
    """First-principles single-day -1x token outcome."""
    factor = 1 - Fraction(shock)  # token step for leverage -1
    wiped = factor <= 0
    if wiped:
        factor = Fraction(0)
    return {
        "inverse_nav_factor": _q4(factor),
        "status": "insolvent" if wiped else "healthy",
        "wiped_out": wiped,
    }


def _oracle_sideways_drag() -> Fraction:
    """Direct Fraction product of the bench sideways path (+-5% x 30d)."""
    btc = Fraction(1)
    token = Fraction(1)
    for _ in range(15):
        for move in (Fraction(5, 100), Fraction(-5, 100)):
            btc *= 1 + move
            token *= 1 - move
    return (token - 1) - (-(btc - 1))


def test_real_engine_rows_match_independent_oracle():
    real = run_btcdown_real_engine()
    assert len(real["rows"]) == len(SHOCKS)
    for row, shock in zip(real["rows"], SHOCKS):
        expected = _oracle_row(shock)
        assert row["inverse_nav_factor"] == expected["inverse_nav_factor"], shock
        assert row["status"] == expected["status"], shock
        assert row["wiped_out"] is expected["wiped_out"], shock


def test_engine_digest_is_verified_and_tamper_evident():
    run_btcdown_real_engine()  # raises if the real digest does not verify
    from satoshi_bench.real_engines import _verify_engine_digest

    with pytest.raises(RealEngineUnavailable):
        _verify_engine_digest({"sha256": "0" * 64, "regimes": []})


def test_sideways_drag_matches_independent_oracle():
    real = run_btcdown_real_engine()
    assert Fraction(real["sideways_drag_exact"]) == _oracle_sideways_drag()
    comparison = compare_btcdown()
    assert comparison["sideways_30d_5pct"]["drag_match"] is True
    assert comparison["sideways_30d_5pct"]["real_engine_drag_r4"] == "-0.0737"


def test_comparison_known_divergence_at_minus_70():
    comparison = compare_btcdown()
    rows = {r["shock_pct"]: r for r in comparison["rows"]}
    # Stylized CR moves WITH the BTC price and crosses its 1.00 liquidation
    # line at -70%, while the real inverse engine GAINS (NAV factor 1.70).
    assert rows["-70.00"]["stylized_status"] == "liquidate"
    assert rows["-70.00"]["real_engine_status"] == "healthy"
    assert rows["-70.00"]["real_engine_inverse_nav_factor"] == "1.7000"
    assert rows["-70.00"]["status_match"] is False
    assert comparison["summary"]["status_mismatches"] == 1
    assert comparison["summary"]["status_matches"] == 5
    # The NAV factor arithmetic agrees on every row.
    for row in comparison["rows"]:
        assert row["nav_factor_match"] is True


def test_regime_report_rows_present_and_hashed():
    comparison = compare_btcdown()
    regimes = {r["regime"] for r in comparison["regimes"]}
    assert regimes == {
        "lateral_volatil",
        "tendencia_baixa",
        "tendencia_alta",
        "choque_em_v",
    }
    choque = next(r for r in comparison["regimes"] if r["regime"] == "choque_em_v")
    # V-shock: BTC returns to start, -1x token loses exactly 10% (drag -1/10).
    assert choque["drag_exact"] == "-1/10"


def test_comparison_digest_self_consistent():
    comparison = compare_btcdown()
    core = {k: v for k, v in comparison.items() if k != "sha256"}
    assert comparison["sha256"] == hashlib.sha256(_canonical_bytes(core)).hexdigest()


def test_cli_real_engine_btcdown(tmp_path):
    out = tmp_path / "comparison.json"
    md = tmp_path / "comparison.md"
    assert main(["real-engine", "--profile", "btcdown-inverse",
                 "--out-json", str(out), "--out-md", str(md)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == "satoshi-bench-real-engine-v1"
    assert data["profile"] == "btcdown-inverse"
    assert data["summary"]["total_scenarios"] == 6
    assert "btcdown-inverse (BTCDOWN)" in md.read_text(encoding="utf-8")
