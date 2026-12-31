"""Execute the REAL stress engine of a sibling repository (item 5, slice 1).

Until v0.1.0 every profile in :mod:`satoshi_bench.benchmark` was stylized:
two hand-written ratios per protocol. This module closes that gap for the
first sibling, ``satoshi-dollar`` (SATD), by loading and executing the
sibling's own deterministic stress matrix
(``prototype/tools/stress_matrix.py`` in the ``satoshi-dollar`` checkout)
instead of reimplementing or copying its math.

Discipline:

* the sibling file is loaded by path and executed — never vendored, never
  paraphrased; if the checkout is absent the caller gets
  :class:`RealEngineUnavailable`, not a silent stylized fallback;
* the engine report's embedded SHA-256 is recomputed independently here
  (canonical JSON, same discipline as :mod:`satoshi_bench.calibration`)
  and the report is refused if the digest does not match;
* the comparison against the stylized profile is emitted side by side so
  the reader can see exactly where the stylized parameters diverge from
  the sibling's real engine — comparative/educational analysis only,
  never a solvency verdict.

The canonical SATD position mirrors the one used by the sibling's own
fixtures and by this repo's calibration tests: 1 BTC of collateral,
US$ 40,000 of debt, US$ 60,000 spot — an initial collateral ratio of
exactly 1.50, the same starting point as the stylized profile, so any
divergence comes from the engine's rules, not from the starting point.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from .benchmark import (
    DEFAULT_PROFILES,
    DEFAULT_SHOCKS,
    _canonical_bytes,
    _r2,
    _r4,
    evaluate_shock,
)

REAL_ENGINE_SCHEMA = "satoshi-bench-real-engine-v1"

# sibling repo key -> (checkout directory name, engine file, entry point)
_SIBLING_ENGINES: dict[str, tuple[str, str, str]] = {
    "satoshi-dollar": (
        "satoshi-dollar",
        "prototype/tools/stress_matrix.py",
        "build_stress_matrix",
    ),
}

_STATUS_MAP = {"SOLVENT": "healthy", "LIQUIDATED": "liquidate", "INSOLVENT": "insolvent"}

# Canonical SATD stress position (see module docstring).
SATD_POSITION = {
    "collateral_btc": "1",
    "debt_usd": "40000",
    "btc_price_usd": "60000",
    "min_cr_bps": 15_000,
}

MAX_ENGINE_REPORT_BYTES = 5 * 1024 * 1024


class RealEngineUnavailable(RuntimeError):
    """Raised when a sibling checkout or its engine cannot be found/run."""


def _candidate_roots() -> list[Path]:
    roots: list[Path] = []
    env = os.environ.get("SATOSHI_BENCH_SIBLINGS_ROOT")
    if env:
        roots.append(Path(env))
    # Repo layout: <root>/satoshi-bench and <root>/<sibling> side by side.
    roots.append(Path(__file__).resolve().parents[2])
    roots.append(Path.home() / "workspace")
    return roots


def find_sibling_engine(profile_key: str) -> Path:
    """Locate the real engine file of a sibling repo, or raise."""
    if profile_key not in _SIBLING_ENGINES:
        raise RealEngineUnavailable(
            f"no real-engine slice yet for profile {profile_key!r}; "
            f"available: {sorted(_SIBLING_ENGINES)}"
        )
    dirname, rel_file, _ = _SIBLING_ENGINES[profile_key]
    for root in _candidate_roots():
        candidate = root / dirname / rel_file
        if candidate.is_file():
            return candidate
    raise RealEngineUnavailable(
        f"sibling checkout for {profile_key!r} not found "
        f"(looked for {dirname}/{rel_file} under {_candidate_roots()}); "
        "clone the sibling repo next to satoshi-bench or set "
        "SATOSHI_BENCH_SIBLINGS_ROOT"
    )


def _load_engine_module(profile_key: str):
    path = find_sibling_engine(profile_key)
    spec = importlib.util.spec_from_file_location(
        f"_satoshi_bench_sibling_{profile_key.replace('-', '_')}", path
    )
    if spec is None or spec.loader is None:
        raise RealEngineUnavailable(f"cannot load sibling engine at {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, path


def _verify_engine_digest(report: dict[str, Any]) -> None:
    """Independently recompute the engine report's embedded SHA-256."""
    raw = json.dumps(report, ensure_ascii=False, sort_keys=True)
    if len(raw.encode("utf-8")) > MAX_ENGINE_REPORT_BYTES:
        raise RealEngineUnavailable("sibling engine report exceeds size cap")
    claimed = report.get("sha256")
    core = {k: v for k, v in report.items() if k != "sha256"}
    actual = hashlib.sha256(_canonical_bytes(core)).hexdigest()
    if claimed != actual:
        raise RealEngineUnavailable(
            "sibling engine report failed independent digest verification "
            f"(claimed {claimed!r}, recomputed {actual!r})"
        )


def run_satd_real_engine(
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Run SATD's real stress matrix and normalize its rows to bench shape.

    Returns the verified engine report rows converted to the same field
    shape used by :func:`satoshi_bench.benchmark.evaluate_shock`, plus the
    engine source path so the provenance is auditable.
    """
    module, path = _load_engine_module("satoshi-dollar")
    build = getattr(module, _SIBLING_ENGINES["satoshi-dollar"][2])
    shocks_bps = tuple(int(s * 10_000) for s in shocks)
    report = build(
        SATD_POSITION["collateral_btc"],
        SATD_POSITION["debt_usd"],
        SATD_POSITION["btc_price_usd"],
        min_cr_bps=SATD_POSITION["min_cr_bps"],
        shocks_bps=shocks_bps,
    )
    _verify_engine_digest(report)

    rows: list[dict[str, Any]] = []
    for scenario in report["scenarios"]:
        cr = Fraction(scenario["cr_bps_exact"]) / 10_000
        deficit = max(Fraction(0), Fraction(1) - cr)
        rows.append(
            {
                "protocol": "satoshi-dollar",
                "shock_pct": _r2(Decimal(scenario["shock_bps"]) / Decimal(100)),
                "post_shock_cr": _r4(Decimal(cr.numerator) / Decimal(cr.denominator)),
                "status": _STATUS_MAP[scenario["status"]],
                "engine_status": scenario["status"],
                "deficit_ratio": _r4(Decimal(deficit.numerator) / Decimal(deficit.denominator)),
            }
        )
    return {
        "profile": "satoshi-dollar",
        "engine_file": str(path),
        "engine_sha256": report["sha256"],
        "position": {**SATD_POSITION, "min_cr_bps": str(SATD_POSITION["min_cr_bps"])},
        "rows": rows,
    }


def compare_satd(
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Side-by-side comparison: stylized profile vs SATD's real engine."""
    profile = next(p for p in DEFAULT_PROFILES if p.key == "satoshi-dollar")
    real = run_satd_real_engine(shocks)
    real_by_shock = {r["shock_pct"]: r for r in real["rows"]}

    rows: list[dict[str, Any]] = []
    mismatches = 0
    for shock in shocks:
        stylized = evaluate_shock(profile, shock)
        engine = real_by_shock[stylized["shock_pct"]]
        match = stylized["status"] == engine["status"]
        if not match:
            mismatches += 1
        rows.append(
            {
                "shock_pct": stylized["shock_pct"],
                "stylized_status": stylized["status"],
                "stylized_post_shock_cr": stylized["post_shock_cr"],
                "stylized_deficit_ratio": stylized["deficit_ratio"],
                "real_engine_status": engine["status"],
                "real_engine_post_shock_cr": engine["post_shock_cr"],
                "real_engine_deficit_ratio": engine["deficit_ratio"],
                "status_match": match,
            }
        )

    core: dict[str, Any] = {
        "schema": REAL_ENGINE_SCHEMA,
        "profile": "satoshi-dollar",
        "engine": "satoshi-dollar/prototype/tools/stress_matrix.py (executed, not copied)",
        "engine_file": real["engine_file"],
        "engine_report_sha256": real["engine_sha256"],
        "position": real["position"],
        "stylized_profile": {
            "initial_cr": _r4(profile.initial_cr),
            "liquidation_cr": _r4(profile.liquidation_cr),
        },
        "summary": {
            "total_scenarios": len(rows),
            "status_matches": len(rows) - mismatches,
            "status_mismatches": mismatches,
        },
        "rows": rows,
        "honesty": (
            "Comparative/educational analysis of a sibling prototype's own "
            "stress engine. Not a solvency verdict, not a formal audit, "
            "not financial advice."
        ),
    }
    return {**core, "sha256": hashlib.sha256(_canonical_bytes(core)).hexdigest()}


def render_comparison_markdown(comparison: dict[str, Any]) -> str:
    """Render the stylized-vs-real-engine comparison as a Markdown report."""
    s = comparison["summary"]
    lines = [
        "# Satoshi Bench — Real Engine Comparison: satoshi-dollar (SATD)",
        "",
        "Generated by `python -m satoshi_bench.cli real-engine --profile satoshi-dollar`.",
        "The real-engine column is produced by **executing** the sibling repo's own",
        "`prototype/tools/stress_matrix.py` (`build_stress_matrix`, exact `Fraction`",
        "arithmetic); its report digest was recomputed and verified independently",
        "by satoshi-bench before any row was used.",
        "",
        f"- Engine report SHA-256: `{comparison['engine_report_sha256']}`",
        f"- Comparison SHA-256: `{comparison['sha256']}`",
        (
            f"- Position: {comparison['position']['collateral_btc']} BTC collateral, "
            f"US$ {comparison['position']['debt_usd']} debt, spot US$ "
            f"{comparison['position']['btc_price_usd']} (initial CR 1.50, the same "
            "starting point as the stylized profile), engine liquidation threshold "
            f"CR {Decimal(comparison['position']['min_cr_bps']) / Decimal(10000)}."
        ),
        (
            f"- Stylized profile: initial CR {comparison['stylized_profile']['initial_cr']}, "
            f"liquidation CR {comparison['stylized_profile']['liquidation_cr']}."
        ),
        (
            f"- Status matches: **{s['status_matches']}/{s['total_scenarios']}** "
            f"(mismatches: {s['status_mismatches']})."
        ),
        "",
        "| BTC shock | Stylized status | Stylized post-CR | Real engine status | Real post-CR | Real deficit | Match |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in comparison["rows"]:
        lines.append(
            f"| {row['shock_pct']}% | {row['stylized_status']} | "
            f"{row['stylized_post_shock_cr']} | {row['real_engine_status']} | "
            f"{row['real_engine_post_shock_cr']} | {row['real_engine_deficit_ratio']} | "
            f"{'yes' if row['status_match'] else '**NO**'} |"
        )
    lines += [
        "",
        "## Reading the divergence",
        "",
        "Both sides start at CR 1.50 and agree on the post-shock CR in every",
        "scenario — the arithmetic is the same. They diverge on the *liquidation",
        "rule*: the stylized profile only liquidates below CR 1.10, while SATD's",
        "real engine marks the vault LIQUIDATED as soon as CR falls below its",
        "1.50 minimum. At -15% the stylized profile therefore reports `healthy`",
        "where the real engine reports `liquidate`. Deficit ratios agree wherever",
        "both sides are insolvent, because both derive the deficit from the same",
        "post-shock CR.",
        "",
        "> " + comparison["honesty"],
        "",
    ]
    return "\n".join(lines)
