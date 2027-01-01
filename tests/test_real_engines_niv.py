"""Item 5, slice 4: the bitchem-niv profile runs NIV's REAL engines.

The oracle here is independent on two levels. First, the expected
outcomes are recomputed from first principles with exact ``Fraction``
arithmetic in this file (canonical position: pool 400 internal units,
senior claim 100, so post-shock CR = 4 * (1 + shock), the senior
haircut is max(1 - CR, 0) and VOL is worth max(pool - senior, 0)).
Second, the module under test cross-checks the mechanism ledger
(``hard_demo.Pool``) against the sibling's SEPARATE ``vol_tranche``
engine on every shock, and these tests assert that cross-check holds --
two real engines agreeing is not the bench replicating either formula.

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
    compare_niv,
    find_sibling_engine,
    run_niv_real_engine,
)

try:
    find_sibling_engine("bitchem-niv")
    _SIBLING_PRESENT = True
except RealEngineUnavailable:
    _SIBLING_PRESENT = False

pytestmark = pytest.mark.skipif(
    not _SIBLING_PRESENT, reason="bitchem-niv sibling checkout not present"
)

SHOCKS = ("-0.15", "-0.30", "-0.50", "-0.70", "0.30", "0.50")
Q4 = Decimal("0.0001")
POOL0 = Fraction(400)   # 4 BTC locked at index 100
SENIOR = Fraction(100)  # NIV issued at 400% coverage


def _q4(value: Fraction) -> str:
    dec = Decimal(value.numerator) / Decimal(value.denominator)
    return str(dec.quantize(Q4, rounding=ROUND_HALF_EVEN))


def _oracle_row(shock: str) -> dict:
    """First-principles exact outcome of the tranche waterfall."""
    pool = POOL0 * (1 + Fraction(shock))
    cr = pool / SENIOR
    haircut = max(Fraction(1) - cr, Fraction(0))
    vol = max(pool - SENIOR, Fraction(0))
    return {
        "post_shock_cr": _q4(cr),
        "senior_haircut": _q4(haircut),
        "vol_value": _q4(vol),
        "vol_wiped": vol == 0,
        "status": "insolvent" if haircut > 0 else "healthy",
    }


def test_real_engine_rows_match_independent_oracle():
    real = run_niv_real_engine()
    assert len(real["rows"]) == len(SHOCKS)
    for row, shock in zip(real["rows"], SHOCKS):
        expected = _oracle_row(shock)
        assert row["post_shock_cr"] == expected["post_shock_cr"], shock
        assert row["senior_haircut"] == expected["senior_haircut"], shock
        assert row["vol_value"] == expected["vol_value"], shock
        assert row["vol_wiped"] is expected["vol_wiped"], shock
        assert row["status"] == expected["status"], shock
        assert row["conservation_ok"] is True, shock


def test_two_real_engines_agree_on_every_shock():
    real = run_niv_real_engine()
    assert real["all_crosschecks_match"] is True
    for row in real["rows"]:
        assert row["crosscheck_match"] is True, row["shock_pct"]
        assert row["crosscheck_senior_haircut"] == row["senior_haircut"]
        assert row["crosscheck_junior_wiped"] == row["vol_wiped"]


def test_engine_provenance_is_the_executed_files():
    real = run_niv_real_engine()
    path = Path(real["engine_file"])
    assert path.name == "hard_demo.py"
    assert real["engine_file_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    cross = Path(real["crosscheck_file"])
    assert cross.name == "vol_tranche.py"
    assert real["crosscheck_file_sha256"] == hashlib.sha256(cross.read_bytes()).hexdigest()
    assert real["minimum_coverage"] == "4.0000"
    # VOL is 75% of the pool at issuance: haircut only beyond a 75% drop.
    assert real["max_drop_before_senior_haircut"] == "0.7500"


def test_honest_limit_probe_matches_sibling_preregistered_limit():
    real = run_niv_real_engine()
    probe = real["honest_limit_probe"]
    # The sibling's own pre-registered criterion C5: at -80% VOL is
    # wiped first and only then does NIV take a 20% haircut.
    assert probe["shock_pct"] == "-80.00"
    assert probe["vol_wiped"] is True
    assert probe["senior_haircut"] == "0.2000"
    assert probe["status"] == "insolvent"


def test_comparison_known_divergences():
    comparison = compare_niv()
    rows = {r["shock_pct"]: r for r in comparison["rows"]}
    # -50%: stylized already liquidates (post-CR 1.0000 < its 1.25 line);
    # the real engine is still fully covered (post-CR 2.0000, haircut 0).
    assert rows["-50.00"]["stylized_status"] == "liquidate"
    assert rows["-50.00"]["real_engine_status"] == "healthy"
    assert rows["-50.00"]["real_engine_senior_haircut"] == "0.0000"
    assert rows["-50.00"]["status_match"] is False
    # -70%: stylized declares insolvency with a 0.4000 deficit; the real
    # senior claim is still covered in full (post-CR 1.2000).
    assert rows["-70.00"]["stylized_status"] == "insolvent"
    assert rows["-70.00"]["stylized_deficit_ratio"] == "0.4000"
    assert rows["-70.00"]["real_engine_status"] == "healthy"
    assert rows["-70.00"]["real_engine_post_shock_cr"] == "1.2000"
    assert rows["-70.00"]["status_match"] is False
    assert comparison["summary"]["status_matches"] == 4
    assert comparison["summary"]["status_mismatches"] == 2
    # Stylized insolvency starts after a 50% drop; the real senior
    # haircut starts only after a 75% drop.
    assert comparison["stylized_profile"]["max_drop_before_insolvency"] == "0.5000"
    assert comparison["real_engine_parameters"]["max_drop_before_senior_haircut"] == "0.7500"
    assert comparison["all_crosschecks_match"] is True
    assert comparison["all_conservation_ok"] is True


def test_comparison_digest_self_consistent():
    comparison = compare_niv()
    core = {k: v for k, v in comparison.items() if k != "sha256"}
    assert comparison["sha256"] == hashlib.sha256(_canonical_bytes(core)).hexdigest()


def test_cli_real_engine_niv(tmp_path):
    out = tmp_path / "comparison.json"
    md = tmp_path / "comparison.md"
    assert main(["real-engine", "--profile", "bitchem-niv",
                 "--out-json", str(out), "--out-md", str(md)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == "satoshi-bench-real-engine-v1"
    assert data["profile"] == "bitchem-niv"
    assert data["summary"]["total_scenarios"] == 6
    assert "bitchem-niv (BitChem / NIV)" in md.read_text(encoding="utf-8")
