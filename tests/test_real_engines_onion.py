"""Item 5, slice 5: the onioncoin comparison runs OnionCoin's REAL oracle.

The independent oracle here is the sibling's own pre-registered
expectations, not the bench's formulas: its test_4 asserts slashing a
10_000 bond burns 9_000 and rewards 1_000; its test_5 shape (2 of 4
online) recovers the quorum with online bonds untouched; the leak
penalties are 500 * age^2 for ages 1..3, i.e. 500+2000+4500 = 7_000
burned per offline validator before recovery at round 6; SETTLE_COOP
must execute exactly 0 onion hashes (its test_1); max_steps > 4096
must be refused (its test_1). The QC fee split is absent from the
Python oracle (Rust-only) and the tests assert that gap is reported,
never papered over.

Tests skip cleanly when the sibling checkout is absent (e.g. CI).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from satoshi_bench.benchmark import _canonical_bytes
from satoshi_bench.cli import main
from satoshi_bench.real_engines import (
    RealEngineUnavailable,
    compare_onion,
    find_sibling_engine,
    run_onion_real_engine,
)

try:
    find_sibling_engine("onioncoin")
    _SIBLING_PRESENT = True
except RealEngineUnavailable:
    _SIBLING_PRESENT = False

pytestmark = pytest.mark.skipif(
    not _SIBLING_PRESENT, reason="OnionCoin sibling checkout not present"
)


def test_slashing_matches_sibling_preregistered_values():
    real = run_onion_real_engine()
    slash = real["slashing"]
    # Sibling test_4: bond 10000 -> burned 9000, reward 1000, exact F7.
    assert (slash["burned"], slash["reward"]) == (9000, 1000)
    assert slash["burn_fraction"] == "0.9000"
    assert slash["reward_fraction"] == "0.1000"
    assert slash["conservation_ok"] is True
    assert slash["slashed_and_inactive"] is True


def test_leak_cumulative_quadratic_before_recovery():
    real = run_onion_real_engine()
    leak = real["leak"]
    # 500 * (1^2 + 2^2 + 3^2) = 7000 per offline validator; the quorum
    # then recovers (total weight fell) at round 6, online untouched.
    assert leak["offline_burned_per_validator"] == 500 + 2000 + 4500
    assert leak["offline_burn_fraction"] == "0.7000"
    assert leak["offline_bonds"] == [3000, 3000]
    assert leak["online_bonds"] == [10000, 10000]
    assert leak["online_untouched"] is True
    assert leak["recovered"] is True and leak["rounds_to_recovery"] == 6
    assert leak["offline_ejected"] is False  # 3000 > ejection line 1000
    assert leak["ejection_line"] == 1000


def test_coop_zero_hashes_and_step_cap():
    real = run_onion_real_engine()
    assert real["coop_and_cap"]["coop_onion_hashes"] == 0
    assert real["coop_and_cap"]["max_steps_over_cap_refused"] is True
    assert real["all_supply_ok"] is True


def test_fee_split_gap_is_reported_not_hidden():
    real = run_onion_real_engine()
    # The Python oracle has no QC fee split; that rule is Rust-only.
    assert real["has_qc_fee_split"] is False
    comparison = compare_onion()
    checks = {c["check"]: c for c in comparison["rows"]}
    assert checks["qc_fee_split_breakeven_executable"]["match"] is False
    assert checks["leak_burns_full_offline_bond"]["match"] is False
    assert comparison["summary"]["status_matches"] == 4
    assert comparison["summary"]["total_scenarios"] == 6


def test_engine_provenance_is_the_executed_file():
    real = run_onion_real_engine()
    path = Path(real["engine_file"])
    assert path.name == "onion_bft_prototype_v2.py"
    assert real["engine_file_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert real["oracle_validators"] == 4


def test_comparison_digest_self_consistent():
    comparison = compare_onion()
    core = {k: v for k, v in comparison.items() if k != "sha256"}
    assert comparison["sha256"] == hashlib.sha256(_canonical_bytes(core)).hexdigest()


def test_cli_real_engine_onion(tmp_path):
    out = tmp_path / "comparison.json"
    md = tmp_path / "comparison.md"
    assert main(["real-engine", "--profile", "onioncoin",
                 "--out-json", str(out), "--out-md", str(md)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == "satoshi-bench-real-engine-v1"
    assert data["profile"] == "onioncoin"
    assert data["summary"]["total_scenarios"] == 6
    assert "onioncoin (OnionCoin)" in md.read_text(encoding="utf-8")
