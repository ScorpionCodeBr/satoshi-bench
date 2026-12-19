"""Calibration tests using fixtures that reproduce the real sibling report formats."""

from __future__ import annotations

import hashlib
import json
from fractions import Fraction

import pytest

from satoshi_bench.calibration import (
    CalibrationError,
    apply_proposals,
    calibrate,
    load_profiles,
)
from satoshi_bench.cli import main

BPS = 10_000


def _hashed(core: dict) -> dict:
    raw = json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return {**core, "sha256": hashlib.sha256(raw).hexdigest()}


def _stress_matrix(btc="1", debt="40000", price="60000", min_cr_bps=15000, shocks=(-1500, -3000, -5000, -7000)):
    """Same algorithm/format as satoshi-dollar prototype/tools/stress_matrix.py."""
    b, d, s = Fraction(btc), Fraction(debt), Fraction(price)
    scenarios = []
    for shock in shocks:
        value = b * s * Fraction(BPS + shock, BPS)
        cr = value * BPS / d
        status = "INSOLVENT" if value - d < 0 else ("LIQUIDATED" if cr < min_cr_bps else "SOLVENT")
        scenarios.append({"shock_bps": shock, "cr_bps_exact": f"{cr.numerator}/{cr.denominator}", "status": status})
    return _hashed({
        "schema_version": 1,
        "parameters": {"collateral_btc": str(b), "debt_usd": str(d), "btc_price_usd": str(s),
                       "min_cr_bps": min_cr_bps, "shocks_bps": list(shocks)},
        "summary": {"total_scenarios": len(scenarios)},
        "scenarios": scenarios,
    })


def _drag_report():
    regimes = []
    for name, path in {"choque_em_v": ("-0.20", "0.25"), "tendencia_alta": ("0.05",) * 4}.items():
        u = t = Fraction(1)
        for r in path:
            u *= 1 + Fraction(r)
            t *= 1 - Fraction(r)
        drag = (t - 1) - (-(u - 1))
        regimes.append({"regime": name, "drag_exact": f"{drag.numerator}/{drag.denominator}", "wiped_out": False})
    return _hashed({"schema_version": 1, "leverage": -1, "regimes": regimes})


def _write(tmp_path, name, data):
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_stress_calibration_proves_candidate(tmp_path):
    path = _write(tmp_path, "stress.json", _stress_matrix())
    cal = calibrate([path])
    comp = cal["comparisons"][0]
    assert comp["real_initial_cr"] == "1.5000" and comp["real_liquidation_cr"] == "1.5000"
    assert comp["mismatches_before"] > 0 and comp["mismatches_after"] == 0
    ids = [p["id"] for p in cal["proposals"]]
    assert ids == ["satoshi-dollar.liquidation_cr"]
    assert all(p["requires_human_approval"] for p in cal["proposals"])
    assert calibrate([path]) == cal  # deterministic


def test_tampered_report_is_refused(tmp_path):
    data = _stress_matrix()
    data["parameters"]["min_cr_bps"] = 11000
    with pytest.raises(CalibrationError, match="DIVERGENTE"):
        calibrate([_write(tmp_path, "bad.json", data)])


def test_apply_only_approved(tmp_path):
    cal = calibrate([_write(tmp_path, "s.json", _stress_matrix(debt="50000"))])
    assert {p["id"] for p in cal["proposals"]} == {"satoshi-dollar.initial_cr", "satoshi-dollar.liquidation_cr"}
    out = apply_proposals(cal, ["satoshi-dollar.liquidation_cr"])
    sd = next(p for p in out["profiles"] if p["key"] == "satoshi-dollar")
    assert sd["liquidation_cr"] == "1.5000" and sd["initial_cr"] == "1.50"
    with pytest.raises(CalibrationError):
        apply_proposals(cal, ["inexistente"])
    cal["proposals"][0]["proposed"] = "9.9"
    with pytest.raises(CalibrationError, match="adulterada"):
        apply_proposals(cal, ["satoshi-dollar.liquidation_cr"])


def test_drag_and_cli_loop(tmp_path, capsys):
    stress = _write(tmp_path, "stress.json", _stress_matrix())
    drag = _write(tmp_path, "drag.json", _drag_report())
    cal_path = tmp_path / "cal.json"
    assert main(["calibrate", str(stress), str(drag), "--out-json", str(cal_path),
                 "--out-html", str(tmp_path / "cal.html")]) == 0
    assert "PROPOSTA" in capsys.readouterr().out
    cal = json.loads(cal_path.read_text(encoding="utf-8"))
    assert any(c["kind"] == "btcdown-inverse-token/volatility-drag" for c in cal["comparisons"])

    prof_path = tmp_path / "profiles.json"
    assert main(["apply", str(cal_path), "--approve", "satoshi-dollar.liquidation_cr",
                 "--out", str(prof_path)]) == 0
    profiles = load_profiles(prof_path)
    assert any(p.key == "satoshi-dollar" and str(p.liquidation_cr) == "1.5000" for p in profiles)
    out_json = tmp_path / "run.json"
    assert main(["run", "--profiles", str(prof_path), "--out-json", str(out_json)]) == 0
    assert json.loads(out_json.read_text(encoding="utf-8"))["schema"] == "satoshi-bench-report-v1"
