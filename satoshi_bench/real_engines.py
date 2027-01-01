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
import sys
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
    simulate_sideways_drag,
)

REAL_ENGINE_SCHEMA = "satoshi-bench-real-engine-v1"

# sibling repo key -> (checkout directory name, engine file, entry point)
_SIBLING_ENGINES: dict[str, tuple[str, str, str]] = {
    "satoshi-dollar": (
        "satoshi-dollar",
        "prototype/tools/stress_matrix.py",
        "build_stress_matrix",
    ),
    "btcdown-inverse": (
        "btcdown-inverse-token",
        "simulation/volatility_drag_report.py",
        "build_volatility_drag_report",
    ),
    "satoshi-mirror": (
        "satoshi-mirror",
        "simulate.py",
        "cr_after",
    ),
    "bitchem-niv": (
        "bitchem-niv",
        "simulator/hard_demo.py",
        "Pool",
    ),
    "onioncoin": (
        "OnionCoin",
        "reference/onion_bft_prototype_v2.py",
        "ChronoBondBFT",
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
    # Register before exec: sibling engines that declare @dataclass
    # classes (e.g. bitchem-niv) resolve their module via sys.modules
    # while the class body is being processed.
    sys.modules[spec.name] = module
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


# ---------------------------------------------------------------------------
# Item 5, slice 2: btcdown-inverse x BTCDOWN's REAL volatility-drag engine.
#
# The sibling's engine is ``simulation/volatility_drag_report.py`` in the
# ``btcdown-inverse-token`` checkout: exact ``Fraction`` arithmetic for a
# daily-rebalanced -1x inverse token, with a canonical SHA-256 over its
# regime report. satoshi-bench executes it (never copies it), verifies its
# digest independently, and compares, per bench shock, a single-day path
# through the real engine against the stylized inverse profile. It also
# runs the bench's own sideways path (+-5% x 30 days) through the real
# engine and compares the exact drag on both sides.
#
# Status mapping for the real engine (it has no liquidation rule): the
# token is ``insolvent`` only when a daily step wipes it out (factor <= 0,
# clamped to zero by the engine); otherwise ``healthy``. The stylized
# profile, by contrast, derives its status from a collateral ratio that
# moves WITH the BTC price -- for an inverse token that is the wrong
# direction, which is exactly the divergence this slice documents.
# ---------------------------------------------------------------------------


def _frac_to_r4(value: Fraction) -> str:
    return _r4(Decimal(value.numerator) / Decimal(value.denominator))


def run_btcdown_real_engine(
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Run BTCDOWN's real volatility-drag engine and normalize its rows.

    Returns the verified regime report rows, one single-day row per bench
    shock, and the real engine's exact drag for the bench sideways path.
    """
    module, path = _load_engine_module("btcdown-inverse")
    build = getattr(module, _SIBLING_ENGINES["btcdown-inverse"][2])
    report = build()
    _verify_engine_digest(report)

    simulate = module.simulate_inverse_path
    rows: list[dict[str, Any]] = []
    for shock in shocks:
        result = simulate((str(shock),), leverage=-1)
        # Exact token factor from the engine's exact drag: for a single
        # day, token_return = drag + (-1 * underlying_return) and the
        # underlying return is the shock itself.
        drag = Fraction(result["drag_exact"])
        token_factor = Fraction(1) + drag - Fraction(shock)
        wiped = bool(result["wiped_out"])
        rows.append(
            {
                "protocol": "btcdown-inverse",
                "shock_pct": _r2(shock * Decimal(100)),
                "inverse_nav_factor": _frac_to_r4(token_factor),
                "status": "insolvent" if wiped else "healthy",
                "wiped_out": wiped,
                "drag_exact": result["drag_exact"],
            }
        )

    sideways_path = ("0.05", "-0.05") * 15
    sideways = simulate(sideways_path, leverage=-1)
    return {
        "profile": "btcdown-inverse",
        "engine_file": str(path),
        "engine_sha256": report["sha256"],
        "regimes": [
            {
                "regime": r["regime"],
                "days": r["days"],
                "drag_exact": r["drag_exact"],
                "wiped_out": bool(r["wiped_out"]),
            }
            for r in report["regimes"]
        ],
        "rows": rows,
        "sideways_drag_exact": sideways["drag_exact"],
    }


def compare_btcdown(
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Side-by-side comparison: stylized inverse profile vs BTCDOWN engine."""
    profile = next(p for p in DEFAULT_PROFILES if p.key == "btcdown-inverse")
    real = run_btcdown_real_engine(shocks)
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
                "stylized_inverse_nav_factor": stylized["inverse_nav_factor"],
                "real_engine_status": engine["status"],
                "real_engine_inverse_nav_factor": engine["inverse_nav_factor"],
                "real_engine_wiped_out": engine["wiped_out"],
                "nav_factor_match": (
                    stylized["inverse_nav_factor"] == engine["inverse_nav_factor"]
                ),
                "status_match": match,
            }
        )

    bench_sideways = simulate_sideways_drag([Decimal("0.05"), Decimal("-0.05")] * 15)
    real_drag = Fraction(real["sideways_drag_exact"])

    core: dict[str, Any] = {
        "schema": REAL_ENGINE_SCHEMA,
        "profile": "btcdown-inverse",
        "engine": (
            "btcdown-inverse-token/simulation/volatility_drag_report.py "
            "(executed, not copied)"
        ),
        "engine_file": real["engine_file"],
        "engine_report_sha256": real["engine_sha256"],
        "regimes": real["regimes"],
        "stylized_profile": {
            "initial_cr": _r4(profile.initial_cr),
            "liquidation_cr": _r4(profile.liquidation_cr),
            "daily_leverage": _r4(profile.daily_leverage),
        },
        "summary": {
            "total_scenarios": len(rows),
            "status_matches": len(rows) - mismatches,
            "status_mismatches": mismatches,
        },
        "sideways_30d_5pct": {
            "bench_volatility_drag": bench_sideways["volatility_drag"],
            "real_engine_drag_exact": real["sideways_drag_exact"],
            "real_engine_drag_r4": _frac_to_r4(real_drag),
            # The bench side is published quantized to 4 places, so the
            # match is judged at that precision; the exact Fraction drag
            # is recorded above so nothing is hidden by the rounding.
            "drag_match": _frac_to_r4(real_drag) == bench_sideways["volatility_drag"],
        },
        "rows": rows,
        "honesty": (
            "Comparative/educational analysis of a sibling prototype's own "
            "volatility-drag engine. Not a solvency verdict, not a formal "
            "audit, not financial advice."
        ),
    }
    return {**core, "sha256": hashlib.sha256(_canonical_bytes(core)).hexdigest()}


def render_comparison_markdown_btcdown(comparison: dict[str, Any]) -> str:
    """Render the stylized-vs-real-engine BTCDOWN comparison as Markdown."""
    s = comparison["summary"]
    sw = comparison["sideways_30d_5pct"]
    lines = [
        "# Satoshi Bench — Real Engine Comparison: btcdown-inverse (BTCDOWN)",
        "",
        "Generated by `python -m satoshi_bench.cli real-engine --profile btcdown-inverse`.",
        "The real-engine column is produced by **executing** the sibling repo's own",
        "`simulation/volatility_drag_report.py` (`simulate_inverse_path` /",
        "`build_volatility_drag_report`, exact `Fraction` arithmetic); its regime",
        "report digest was recomputed and verified independently by satoshi-bench",
        "before any row was used. Each bench shock is run as a single-day path",
        "through the real engine.",
        "",
        f"- Engine report SHA-256: `{comparison['engine_report_sha256']}`",
        f"- Comparison SHA-256: `{comparison['sha256']}`",
        (
            f"- Stylized profile: initial CR {comparison['stylized_profile']['initial_cr']}, "
            f"liquidation CR {comparison['stylized_profile']['liquidation_cr']}, "
            f"daily leverage {comparison['stylized_profile']['daily_leverage']}."
        ),
        (
            f"- Status matches: **{s['status_matches']}/{s['total_scenarios']}** "
            f"(mismatches: {s['status_mismatches']})."
        ),
        (
            f"- Sideways 30d (+-5%/day) drag: bench {sw['bench_volatility_drag']} vs "
            f"real engine exact {sw['real_engine_drag_exact']} — "
            f"{'MATCH' if sw['drag_match'] else '**MISMATCH**'}."
        ),
        "",
        "| BTC shock | Stylized status | Stylized post-CR | Stylized NAV factor | Real engine status | Real NAV factor | Wiped out | Match |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in comparison["rows"]:
        lines.append(
            f"| {row['shock_pct']}% | {row['stylized_status']} | "
            f"{row['stylized_post_shock_cr']} | {row['stylized_inverse_nav_factor']} | "
            f"{row['real_engine_status']} | {row['real_engine_inverse_nav_factor']} | "
            f"{'yes' if row['real_engine_wiped_out'] else 'no'} | "
            f"{'yes' if row['status_match'] else '**NO**'} |"
        )
    lines += [
        "",
        "## Reading the divergence",
        "",
        "The inverse NAV factor agrees on every row (1 - shock): for a single",
        "day, a -1x token's arithmetic is the same on both sides, and the exact",
        "sideways drag over 30 days of +-5% also matches. The sides diverge on",
        "the *status rule*: the stylized profile derives status from a",
        "collateral ratio that moves WITH the BTC price (CR = 2.00 x (1 + shock)),",
        "so at -70% it reports `liquidate` (post-shock CR 0.60 < 1.00) — but a",
        "BTC fall is precisely when an inverse token GAINS (NAV factor 1.70).",
        "The real engine has no liquidation rule at all: the token is only",
        "wiped out when a single daily rise of +100% or more drives its factor",
        "to zero. The stylized CR direction is therefore misleading for the",
        "inverse profile; treat its `liquidate` label on deep BTC falls as a",
        "stylization artifact, not as engine behaviour.",
        "",
        "> " + comparison["honesty"],
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Item 5, slice 3: satoshi-mirror x Satoshi Mirror's REAL collateral engine.
#
# The sibling's engine is ``simulate.py`` at the root of the
# ``satoshi-mirror`` checkout: the collateral simulation whose numbers
# the sibling's WHITEPAPER.md section 3 verifies. Its core rule is
# two-legged -- CR1 = CR0 * (1 + btc_move) / (1 + asset_move) -- with
# per-class (target, liquidation) lines in ``CLASSES`` and an INCLUSIVE
# liquidation line (a position sitting exactly on it is closed).
# satoshi-bench executes it (never copies it) for the flagship Class A
# (target CR 1.80, liquidation CR 1.50).
#
# Two honest differences from slices 1-2, both recorded in the output:
# the sibling engine is float-based and emits no report digest, so
# satoshi-bench (a) quantizes the engine's own returned values to the
# bench's 4-place display with Decimal and judges status by the
# engine's own rule on the engine's own returned value, and (b) pins
# provenance by hashing the executed engine FILE itself
# (``engine_file_sha256``) instead of an engine report digest.
#
# The stylized bench profile has no asset leg at all: it implicitly
# assumes the mirrored asset is flat. The real engine's second leg is
# therefore also run with a simultaneous +10% asset move (the WP6
# simultaneous-shock shape), a scenario the stylized profile cannot
# express.
# ---------------------------------------------------------------------------

MIRROR_CLASS = "A"
MIRROR_SIMULTANEOUS_ASSET_MOVE = Decimal("0.10")


def _float_cr_to_r4(value: float) -> str:
    """Quantize the mirror engine's own float CR to the bench display."""
    return _r4(Decimal(value))


def _mirror_status(cr_value: float, liquidation_cr: float) -> tuple[str, str]:
    """Apply the engine's own rule: LIQ at or below the (inclusive) line."""
    engine_status = "LIQ" if cr_value <= liquidation_cr else "ok"
    return engine_status, ("liquidate" if engine_status == "LIQ" else "healthy")


def run_mirror_real_engine(
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Run Satoshi Mirror's real collateral engine (Class A) per shock.

    Returns one row per bench shock with the mirrored asset flat, plus
    the same rows under a simultaneous +10% asset move, the class
    parameters actually used, the engine's own maximum survivable flat
    BTC drop, and the SHA-256 of the executed engine file.
    """
    module, path = _load_engine_module("satoshi-mirror")
    cr_after = getattr(module, _SIBLING_ENGINES["satoshi-mirror"][2])
    cr0, liquidation = module.CLASSES[MIRROR_CLASS]
    max_drop = module.max_survivable_btc_drop(cr0, liquidation)

    rows: list[dict[str, Any]] = []
    simultaneous: list[dict[str, Any]] = []
    for shock in shocks:
        cr_flat = cr_after(cr0, float(shock), 0.0)
        engine_status, status = _mirror_status(cr_flat, liquidation)
        rows.append(
            {
                "protocol": "satoshi-mirror",
                "shock_pct": _r2(shock * Decimal(100)),
                "post_shock_cr": _float_cr_to_r4(cr_flat),
                "status": status,
                "engine_status": engine_status,
                "undercollateralized": cr_flat < 1.0,
            }
        )
        cr_sim = cr_after(cr0, float(shock), float(MIRROR_SIMULTANEOUS_ASSET_MOVE))
        sim_engine_status, sim_status = _mirror_status(cr_sim, liquidation)
        simultaneous.append(
            {
                "shock_pct": _r2(shock * Decimal(100)),
                "asset_move_pct": _r2(MIRROR_SIMULTANEOUS_ASSET_MOVE * Decimal(100)),
                "post_shock_cr": _float_cr_to_r4(cr_sim),
                "status": sim_status,
                "engine_status": sim_engine_status,
                "undercollateralized": cr_sim < 1.0,
            }
        )
    return {
        "profile": "satoshi-mirror",
        "engine_file": str(path),
        "engine_file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "asset_class": MIRROR_CLASS,
        "class_target_cr": _float_cr_to_r4(cr0),
        "class_liquidation_cr": _float_cr_to_r4(liquidation),
        "max_survivable_btc_drop": _float_cr_to_r4(max_drop),
        "rows": rows,
        "simultaneous_asset_plus_10pct": simultaneous,
    }


def compare_mirror(
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Side-by-side comparison: stylized profile vs Mirror's real engine."""
    profile = next(p for p in DEFAULT_PROFILES if p.key == "satoshi-mirror")
    real = run_mirror_real_engine(shocks)
    real_by_shock = {r["shock_pct"]: r for r in real["rows"]}
    sim_by_shock = {r["shock_pct"]: r for r in real["simultaneous_asset_plus_10pct"]}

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
                "real_engine_undercollateralized": engine["undercollateralized"],
                "status_match": match,
            }
        )

    stylized_max_drop = Decimal(1) - profile.liquidation_cr / profile.initial_cr

    core: dict[str, Any] = {
        "schema": REAL_ENGINE_SCHEMA,
        "profile": "satoshi-mirror",
        "engine": "satoshi-mirror/simulate.py (executed, not copied)",
        "engine_file": real["engine_file"],
        "engine_file_sha256": real["engine_file_sha256"],
        "engine_note": (
            "The sibling engine emits no report digest and is float-based; "
            "provenance is the SHA-256 of the executed engine file itself, "
            "and its returned CR values are quantized to 4 places for display."
        ),
        "asset_class": real["asset_class"],
        "real_engine_class": {
            "target_cr": real["class_target_cr"],
            "liquidation_cr": real["class_liquidation_cr"],
            "max_survivable_btc_drop": real["max_survivable_btc_drop"],
        },
        "stylized_profile": {
            "initial_cr": _r4(profile.initial_cr),
            "liquidation_cr": _r4(profile.liquidation_cr),
            "max_survivable_btc_drop": _r4(stylized_max_drop),
        },
        "summary": {
            "total_scenarios": len(rows),
            "status_matches": len(rows) - mismatches,
            "status_mismatches": mismatches,
        },
        "rows": rows,
        "simultaneous_asset_plus_10pct": [
            {
                **sim_by_shock[r["shock_pct"]],
                "stylized_status": r["stylized_status"],
            }
            for r in rows
        ],
        "honesty": (
            "Comparative/educational analysis of a sibling prototype's own "
            "collateral simulation. Not a solvency verdict, not a formal "
            "audit, not financial advice."
        ),
    }
    return {**core, "sha256": hashlib.sha256(_canonical_bytes(core)).hexdigest()}


def render_comparison_markdown_mirror(comparison: dict[str, Any]) -> str:
    """Render the stylized-vs-real-engine Mirror comparison as Markdown."""
    s = comparison["summary"]
    cls = comparison["real_engine_class"]
    sty = comparison["stylized_profile"]
    lines = [
        "# Satoshi Bench — Real Engine Comparison: satoshi-mirror (Satoshi Mirror)",
        "",
        "Generated by `python -m satoshi_bench.cli real-engine --profile satoshi-mirror`.",
        "The real-engine column is produced by **executing** the sibling repo's own",
        "`simulate.py` (`cr_after` / `CLASSES`, the collateral simulation whose",
        "numbers the sibling's WHITEPAPER.md section 3 verifies) for its flagship",
        "Class A. The engine emits no report digest and is float-based, so",
        "satoshi-bench pins provenance with the SHA-256 of the executed engine",
        "file itself and quantizes the engine's returned CR values to 4 places.",
        "",
        f"- Engine file SHA-256: `{comparison['engine_file_sha256']}`",
        f"- Comparison SHA-256: `{comparison['sha256']}`",
        (
            f"- Real engine Class A: target CR {cls['target_cr']}, liquidation CR "
            f"{cls['liquidation_cr']} (inclusive line), maximum survivable flat "
            f"BTC drop {cls['max_survivable_btc_drop']}."
        ),
        (
            f"- Stylized profile: initial CR {sty['initial_cr']}, liquidation CR "
            f"{sty['liquidation_cr']}, implied maximum survivable flat BTC drop "
            f"{sty['max_survivable_btc_drop']}."
        ),
        (
            f"- Status matches (asset flat): **{s['status_matches']}/{s['total_scenarios']}** "
            f"(mismatches: {s['status_mismatches']})."
        ),
        "",
        "| BTC shock | Stylized status | Stylized post-CR | Real engine status | Real post-CR | Real CR < 1.00 | Match |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in comparison["rows"]:
        lines.append(
            f"| {row['shock_pct']}% | {row['stylized_status']} | "
            f"{row['stylized_post_shock_cr']} | {row['real_engine_status']} | "
            f"{row['real_engine_post_shock_cr']} | "
            f"{'yes' if row['real_engine_undercollateralized'] else 'no'} | "
            f"{'yes' if row['status_match'] else '**NO**'} |"
        )
    lines += [
        "",
        "## Simultaneous shock: mirrored asset +10% at the same time",
        "",
        "The real engine is two-legged — CR1 = CR0 x (1 + BTC move) / (1 + asset",
        "move) — while the stylized profile has no asset leg and implicitly",
        "assumes the mirrored asset is flat. The same BTC shocks with the asset",
        "up +10% simultaneously (the sibling's WP6 simultaneous-shock shape):",
        "",
        "| BTC shock | Asset move | Stylized status (asset flat) | Real engine status | Real post-CR |",
        "|---|---|---|---|---|",
    ]
    for row in comparison["simultaneous_asset_plus_10pct"]:
        lines.append(
            f"| {row['shock_pct']}% | +{row['asset_move_pct']}% | "
            f"{row['stylized_status']} | {row['status']} | {row['post_shock_cr']} |"
        )
    lines += [
        "",
        "## Reading the divergence",
        "",
        "The stylized profile (initial CR 1.75, liquidation CR 1.20) is more",
        "optimistic than the sibling's real Class A on both parameters that",
        "matter: the real target is 1.80 and its liquidation line is 1.50, so",
        "the real maximum survivable flat BTC drop is 0.1667 against the",
        "stylized profile's implied 0.3143. At -30% the stylized profile still",
        "reports `healthy` (post-CR 1.2250 >= 1.20) where the real engine",
        "already liquidates (post-CR 1.2600 <= 1.50). At -50% and -70% both",
        "sides are undercollateralized (real post-CR below 1.00); the label",
        "differs only because the real engine has a single LIQ outcome at or",
        "below its line, while the bench splits `liquidate` from `insolvent`.",
        "And the stylized profile cannot express the second leg at all: with",
        "the mirrored asset up +10% at the same time, the real engine",
        "liquidates even at a -15% BTC shock (post-CR 1.3909).",
        "",
        "> " + comparison["honesty"],
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Item 5, slice 4: bitchem-niv x NIV's REAL mechanism ledger + VOL tranche.
#
# The sibling's deterministic mechanism ledger is ``Pool`` in
# ``simulator/hard_demo.py`` of the ``bitchem-niv`` checkout: issuance is
# refused below 400% coverage (``COBERTURA_MINIMA = 4.0``), a declared BTC
# shock moves the pool's external thermometer index, the junior VOL
# tranche (pool value minus the senior NIV claim) absorbs the loss
# first, and the senior claim takes a haircut only after VOL is wiped
# out. satoshi-bench executes that ledger (never copies it) for the
# sibling's own canonical position: 4 BTC locked at index 100 issuing
# 100 NIV (pool 400 internal units, senior claim 100, VOL 300).
#
# Independent cross-check, not a reimplementation: every shock is ALSO
# run through the sibling's second, separate engine,
# ``simulator/vol_tranche.py`` (``run_vol``), as a pure shock with no
# noise and no flight (btc_vol=0, flee_per_day=0, secondary regime,
# spread over 90 days) -- exactly the configuration the sibling's own
# pre-registered demo criterion C6 uses. The two engines must agree on
# the senior haircut for every shock; a disagreement is recorded in the
# output, never hidden.
#
# Honest differences, recorded in the output: both sibling engines are
# float-based and emit no report digest, so provenance is pinned by the
# SHA-256 of BOTH executed engine files, and returned values are
# quantized to 4 places. The mechanism ledger has no liquidation rule:
# the senior claim is either fully covered (``healthy``) or haircut
# (``insolvent``); there is no intermediate ``liquidate`` state. Fiat is
# only a thermometer in the sibling design -- it measures the pool, it
# is never a target or backing -- and that wording is kept here.
# ---------------------------------------------------------------------------

NIV_POSITION = {
    "collateral_btc": "4",
    "index_start": "100",
    "senior_niv": "100",
}
NIV_HONEST_LIMIT_SHOCK = Decimal("-0.80")


def _load_sibling_file(profile_key: str, filename: str):
    """Load another file from the same sibling checkout, by path."""
    engine_path = find_sibling_engine(profile_key)
    path = engine_path.parent / filename
    if not path.is_file():
        raise RealEngineUnavailable(f"sibling cross-check file not found: {path}")
    spec = importlib.util.spec_from_file_location(
        f"_satoshi_bench_sibling_{profile_key.replace('-', '_')}_{Path(filename).stem}",
        path,
    )
    if spec is None or spec.loader is None:
        raise RealEngineUnavailable(f"cannot load sibling file at {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module, path


def _niv_pool_row(module: Any, shock: Decimal) -> dict[str, Any]:
    pool_cls = getattr(module, _SIBLING_ENGINES["bitchem-niv"][2])
    pool = pool_cls()
    issued = pool.depositar_e_emitir(btc=4.0, niv=100.0)
    if not issued:
        raise RealEngineUnavailable("NIV real engine refused its canonical issuance")
    pool.choque(float(shock))
    haircut = Decimal(pool.haircut_senior)
    return {
        "shock_pct": _r2(shock * Decimal(100)),
        "post_shock_cr": _float_cr_to_r4(pool.cobertura),
        "senior_haircut": _float_cr_to_r4(pool.haircut_senior),
        "vol_value": _float_cr_to_r4(pool.valor_vol),
        "vol_wiped": pool.valor_vol == 0.0,
        "status": "insolvent" if haircut > 0 else "healthy",
        "conservation_ok": bool(pool.conservacao_ok()),
    }


def run_niv_real_engine(
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Run NIV's real mechanism ledger per shock, cross-checked by vol_tranche."""
    module, path = _load_engine_module("bitchem-niv")
    vol_module, vol_path = _load_sibling_file("bitchem-niv", "vol_tranche.py")
    run_vol = vol_module.run_vol
    vol_params = vol_module.VolParams

    rows: list[dict[str, Any]] = []
    for shock in shocks:
        row = _niv_pool_row(module, shock)
        cross = run_vol(
            vol_params(
                thickness=0.75,
                regime="secondary",
                flee_per_day=0.0,
                crash_size=float(shock),
                crash_days=90,
                btc_vol=0.0,
                seed=3,
            )
        )
        cross_haircut = _r4(Decimal(cross["senior_haircut"]))
        rows.append(
            {
                "protocol": "bitchem-niv",
                **row,
                "crosscheck_engine": "vol_tranche.run_vol (pure shock, no noise, no flight)",
                "crosscheck_senior_haircut": cross_haircut,
                "crosscheck_junior_wiped": bool(cross["junior_wiped"]),
                "crosscheck_match": cross_haircut == row["senior_haircut"],
            }
        )

    limit = _niv_pool_row(module, NIV_HONEST_LIMIT_SHOCK)
    min_coverage = Decimal(module.COBERTURA_MINIMA)
    return {
        "profile": "bitchem-niv",
        "engine_file": str(path),
        "engine_file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "crosscheck_file": str(vol_path),
        "crosscheck_file_sha256": hashlib.sha256(vol_path.read_bytes()).hexdigest(),
        "position": dict(NIV_POSITION),
        "minimum_coverage": _float_cr_to_r4(module.COBERTURA_MINIMA),
        "max_drop_before_senior_haircut": _r4(Decimal(1) - Decimal(1) / min_coverage),
        "rows": rows,
        "honest_limit_probe": {
            "shock_pct": limit["shock_pct"],
            "post_shock_cr": limit["post_shock_cr"],
            "senior_haircut": limit["senior_haircut"],
            "vol_wiped": limit["vol_wiped"],
            "status": limit["status"],
        },
        "all_crosschecks_match": all(r["crosscheck_match"] for r in rows),
        "all_conservation_ok": all(r["conservation_ok"] for r in rows),
    }


def compare_niv(
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Side-by-side comparison: stylized profile vs NIV's real engines."""
    profile = next(p for p in DEFAULT_PROFILES if p.key == "bitchem-niv")
    real = run_niv_real_engine(shocks)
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
                "real_engine_senior_haircut": engine["senior_haircut"],
                "real_engine_vol_value": engine["vol_value"],
                "real_engine_vol_wiped": engine["vol_wiped"],
                "crosscheck_match": engine["crosscheck_match"],
                "status_match": match,
            }
        )

    stylized_max_drop = Decimal(1) - Decimal(1) / profile.initial_cr

    core: dict[str, Any] = {
        "schema": REAL_ENGINE_SCHEMA,
        "profile": "bitchem-niv",
        "engine": (
            "bitchem-niv/simulator/hard_demo.py Pool (executed, not copied), "
            "cross-checked by bitchem-niv/simulator/vol_tranche.py run_vol"
        ),
        "engine_file": real["engine_file"],
        "engine_file_sha256": real["engine_file_sha256"],
        "crosscheck_file": real["crosscheck_file"],
        "crosscheck_file_sha256": real["crosscheck_file_sha256"],
        "engine_note": (
            "Both sibling engines emit no report digest and are float-based; "
            "provenance is the SHA-256 of both executed engine files, and "
            "their returned values are quantized to 4 places for display. "
            "The mechanism ledger has no liquidation rule: the senior claim "
            "is fully covered or haircut, with no intermediate state. Fiat "
            "is only a thermometer in the sibling design: it measures the "
            "pool, never a target or backing."
        ),
        "position": real["position"],
        "real_engine_parameters": {
            "minimum_coverage": real["minimum_coverage"],
            "max_drop_before_senior_haircut": real["max_drop_before_senior_haircut"],
        },
        "stylized_profile": {
            "initial_cr": _r4(profile.initial_cr),
            "liquidation_cr": _r4(profile.liquidation_cr),
            "max_drop_before_insolvency": _r4(stylized_max_drop),
        },
        "summary": {
            "total_scenarios": len(rows),
            "status_matches": len(rows) - mismatches,
            "status_mismatches": mismatches,
        },
        "rows": rows,
        "honest_limit_probe": real["honest_limit_probe"],
        "all_crosschecks_match": real["all_crosschecks_match"],
        "all_conservation_ok": real["all_conservation_ok"],
        "honesty": (
            "Comparative/educational analysis of a sibling prototype's own "
            "mechanism engines. Not a solvency verdict, not a formal audit, "
            "not financial advice. The sibling design is not a product: "
            "adoption is zero and real-world stability is unproven."
        ),
    }
    return {**core, "sha256": hashlib.sha256(_canonical_bytes(core)).hexdigest()}


def render_comparison_markdown_niv(comparison: dict[str, Any]) -> str:
    """Render the stylized-vs-real-engine NIV comparison as Markdown."""
    s = comparison["summary"]
    params = comparison["real_engine_parameters"]
    sty = comparison["stylized_profile"]
    probe = comparison["honest_limit_probe"]
    lines = [
        "# Satoshi Bench — Real Engine Comparison: bitchem-niv (BitChem / NIV)",
        "",
        "Generated by `python -m satoshi_bench.cli real-engine --profile bitchem-niv`.",
        "The real-engine column is produced by **executing** the sibling repo's own",
        "mechanism ledger (`simulator/hard_demo.py`, `Pool`: issuance refused below",
        "400% coverage, the junior VOL tranche absorbs a declared shock first, the",
        "senior NIV claim is haircut only after VOL is wiped out) for its canonical",
        "position (4 BTC locked at index 100 issuing 100 NIV). Every shock is also",
        "run through the sibling's second, separate engine (`simulator/vol_tranche.py`,",
        "`run_vol`, pure shock with no noise and no flight) as an independent",
        "cross-check of the senior haircut. Both engines are float-based and emit no",
        "report digest, so provenance is pinned by the SHA-256 of both executed",
        "engine files and returned values are quantized to 4 places. Fiat is only a",
        "thermometer in this design: it measures the pool, never a target or backing.",
        "",
        f"- Engine file SHA-256: `{comparison['engine_file_sha256']}`",
        f"- Cross-check file SHA-256: `{comparison['crosscheck_file_sha256']}`",
        f"- Comparison SHA-256: `{comparison['sha256']}`",
        (
            f"- Real engine: minimum coverage {params['minimum_coverage']} at issuance, "
            f"senior haircut only after a BTC drop of more than "
            f"{params['max_drop_before_senior_haircut']} (the VOL tranche, 75% of the "
            "pool at issuance, absorbs first)."
        ),
        (
            f"- Stylized profile: initial CR {sty['initial_cr']}, liquidation CR "
            f"{sty['liquidation_cr']}, insolvency from a drop of more than "
            f"{sty['max_drop_before_insolvency']}."
        ),
        (
            f"- Status matches: **{s['status_matches']}/{s['total_scenarios']}** "
            f"(mismatches: {s['status_mismatches']})."
        ),
        (
            f"- Cross-checks (hard_demo Pool vs vol_tranche): "
            f"**{'ALL MATCH' if comparison['all_crosschecks_match'] else 'MISMATCH'}**; "
            f"accounting conservation on every row: "
            f"**{'OK' if comparison['all_conservation_ok'] else 'FAILED'}**."
        ),
        "",
        "| BTC shock | Stylized status | Stylized post-CR | Stylized deficit | Real engine status | Real post-CR | Real senior haircut | VOL value | Cross-check | Match |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in comparison["rows"]:
        lines.append(
            f"| {row['shock_pct']}% | {row['stylized_status']} | "
            f"{row['stylized_post_shock_cr']} | {row['stylized_deficit_ratio']} | "
            f"{row['real_engine_status']} | {row['real_engine_post_shock_cr']} | "
            f"{row['real_engine_senior_haircut']} | {row['real_engine_vol_value']} | "
            f"{'yes' if row['crosscheck_match'] else '**NO**'} | "
            f"{'yes' if row['status_match'] else '**NO**'} |"
        )
    lines += [
        "",
        "## Honest-limit probe (outside the bench shock set)",
        "",
        (
            f"At a {probe['shock_pct']}% BTC shock the real pool's post-shock CR is "
            f"{probe['post_shock_cr']}: VOL is wiped out first "
            f"({'yes' if probe['vol_wiped'] else 'no'}) and only then does the senior "
            f"NIV claim take a haircut of {probe['senior_haircut']} — the sibling's own "
            "pre-registered honest limit, reproduced here by execution."
        ),
        "",
        "## Reading the divergence",
        "",
        "The stylized profile (initial CR 2.00, liquidation CR 1.25) understates",
        "the real mechanism on the parameter that matters most: real issuance",
        "requires 400% coverage, so the pool starts at CR 4.00 and the junior",
        "VOL tranche absorbs the first 75% of any fall before the senior claim",
        "is touched. At -50% the stylized profile already reports `liquidate`",
        "(post-CR 1.0000) while the real engine is still fully covered",
        "(post-CR 2.0000, VOL still worth 100 internal units, haircut zero).",
        "At -70% the stylized profile reports `insolvent` with a 0.4000 deficit",
        "where the real engine still covers the senior claim in full",
        "(post-CR 1.2000, haircut zero). The real ledger also has no",
        "`liquidate` state at all: the senior claim is either covered or",
        "haircut — the stylized middle label is an artifact of the bench's",
        "generic profile shape, not of the NIV mechanism.",
        "",
        "> " + comparison["honesty"],
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Item 5, slice 5: onioncoin x OnionCoin's REAL Python behavioral oracle.
#
# The sibling's declared source of truth (its AGENTS.md) is the executable
# Python oracle ``reference/onion_bft_prototype_v2.py`` in the ``OnionCoin``
# checkout: real Ed25519 signatures, zero dependencies, integer-only
# consensus arithmetic. Unlike the other slices there is no BTC-shock
# profile for OnionCoin in ``DEFAULT_PROFILES``: its bench counterpart is
# this repo's own stylized economics simulator
# (:mod:`satoshi_bench.onion_economics`). This slice therefore executes
# the oracle's BFT economics -- equivocation slashing (F7), the quadratic
# inactivity leak (F6), SETTLE_COOP with zero onion hashes, and the
# 4096-step anti-hash-bomb cap -- and compares each outcome against what
# the stylized simulator assumes, as a list of named checks.
#
# Honest gaps, recorded in the output, never hidden:
# * the oracle has NO QC fee split (no ``distribute_qc_fee``, no
#   ``validator_fee_rewards``): that rule exists only in the sibling's
#   Rust engine, which this Python slice does not execute. The stylized
#   simulator's 700-stream break-even (a rotation average over 7
#   validators / 5 signers) therefore has NO real-oracle counterpart.
# * the oracle's unit is abstract (bond 10_000 units); the stylized
#   simulator scales the same ratios to nano-ONION (bond 10_000 ONION).
#   All comparisons here are ratios, which are scale-free.
# * the stylized deflation stress burns one offline validator's FULL
#   bond as a single stress assumption; the real leak is cumulative over
#   stalled rounds and, on the oracle's own recovery path (its test_5
#   shape: 2 of 4 validators online), the quorum recovers after 6 rounds
#   with each offline bond at 3_000 units -- 70% burned, not 100%, and
#   no ejection (the ejection line is bond < required_bond // 10).
# ---------------------------------------------------------------------------

_ONION_ORACLE_WORLD_VALIDATORS = 4


def _onion_slashing(module: Any) -> dict[str, Any]:
    """Execute the oracle's F7 slashing on a fresh world (its test_4 shape)."""
    v_keys, bft, ledger, _, _, (_, wb_pk) = module._make_world()
    v0_sk, v0_pk = v_keys[0]
    uid, t1, t2 = b"u" * 32, b"1" * 32, b"2" * 32
    proof = module.EquivocationProof(
        v0_pk, uid, t1, module._sign(v0_sk, module.vote_message(uid, t1)),
        t2, module._sign(v0_sk, module.vote_message(uid, t2)),
    )
    bond_before = bft.validators[v0_pk].bond
    burned, reward = bft.slash_equivocation(proof, wb_pk)
    return {
        "bond": bond_before,
        "burned": burned,
        "reward": reward,
        "burn_fraction": _r4(Decimal(burned) / Decimal(bond_before)),
        "reward_fraction": _r4(Decimal(reward) / Decimal(bond_before)),
        "conservation_ok": burned + reward == bond_before,
        "supply_ok": ledger.total_supply_check() == ledger.genesis_supply,
        "slashed_and_inactive": bool(
            bft.validators[v0_pk].slashed and not bft.validators[v0_pk].active
        ),
    }


def _onion_leak(module: Any) -> dict[str, Any]:
    """Execute the oracle's F6 quadratic leak (its test_5 recovery shape)."""
    v_keys, bft, ledger, _, _, _ = module._make_world()
    online = [pk for _, pk in v_keys[:2]]
    rounds = 0
    recovered = False
    for _ in range(25):
        rounds += 1
        if bft.advance_round(online):
            recovered = True
            break
    bonds = [bft.validators[pk].bond for _, pk in v_keys]
    return {
        "rounds_to_recovery": rounds,
        "recovered": recovered,
        "online_bonds": bonds[:2],
        "offline_bonds": bonds[2:],
        "online_untouched": all(b == 10_000 for b in bonds[:2]),
        "offline_burned_per_validator": 10_000 - bonds[2],
        "offline_burn_fraction": _r4(Decimal(10_000 - bonds[2]) / Decimal(10_000)),
        "offline_ejected": any(not bft.validators[pk].active for _, pk in v_keys[2:]),
        "total_burned_supply": bft.burned_supply,
        "leak_base_penalty": bft.leak_base_penalty,
        "leak_trigger_rounds": bft.leak_trigger_rounds,
        "ejection_line": bft.required_bond // 10,
        "supply_ok": ledger.total_supply_check() == ledger.genesis_supply,
    }


def _onion_coop_and_cap(module: Any) -> dict[str, Any]:
    """Execute SETTLE_COOP (0 hashes) and the 4096-step cap on a fresh world."""
    _, _, ledger, (psk, ppk), (qsk, qpk), _ = module._make_world()
    uid, _chain = module._open(ledger, psk, ppk, qpk, step_value=5, max_steps=100)
    before = ledger.onion_hashes_executed
    msg = ledger._sign_msg(b"SETTLE_COOP", [uid, module._u64(300), module._u64(200), qpk, ppk])
    ledger.settle_coop(uid, 300, 200, module._sign(psk, msg), module._sign(qsk, msg))
    coop_hashes = ledger.onion_hashes_executed - before

    cap_refused = False
    try:
        module._open(ledger, psk, ppk, qpk, max_steps=4097)
    except module.ProtocolError:
        cap_refused = True
    return {
        "coop_onion_hashes": coop_hashes,
        "max_steps_over_cap_refused": cap_refused,
        "supply_ok": ledger.total_supply_check() == ledger.genesis_supply,
    }


def run_onion_real_engine() -> dict[str, Any]:
    """Run OnionCoin's real Python oracle economics on fresh worlds."""
    module, path = _load_engine_module("onioncoin")
    slashing = _onion_slashing(module)
    leak = _onion_leak(module)
    coop = _onion_coop_and_cap(module)
    return {
        "profile": "onioncoin",
        "engine_file": str(path),
        "engine_file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "oracle_validators": _ONION_ORACLE_WORLD_VALIDATORS,
        "oracle_required_bond": module.ChronoBondBFT.__dataclass_fields__[
            "required_bond"
        ].default,
        "has_qc_fee_split": hasattr(module.ChronoBondBFT, "distribute_qc_fee"),
        "slashing": slashing,
        "leak": leak,
        "coop_and_cap": coop,
        "all_supply_ok": bool(
            slashing["supply_ok"] and leak["supply_ok"] and coop["supply_ok"]
        ),
    }


def compare_onion() -> dict[str, Any]:
    """Side-by-side: stylized onion-economics simulator vs the real oracle."""
    from .onion_economics import OnionEconomicParams, simulate_onioncoin_economics

    stylized = simulate_onioncoin_economics()
    params = OnionEconomicParams()
    real = run_onion_real_engine()

    bond_nano = params.required_bond_onions * 1_000_000_000
    stylized_slash_burn_fraction = _r4(
        Decimal(stylized["deflation_stress"]["total_burned_nano"]
                - bond_nano  # offline leak part of the stylized stress
                - 1_000 * 25_000 * (params.fee_nano_per_open % params.qc_signers))
        / Decimal(2 * bond_nano)
    )
    checks = [
        {
            "check": "slashing_burn_fraction",
            "stylized": stylized_slash_burn_fraction,
            "real_engine": real["slashing"]["burn_fraction"],
            "match": stylized_slash_burn_fraction == real["slashing"]["burn_fraction"],
            "note": "Per slashed validator, both sides burn 90% of the bond (F7).",
        },
        {
            "check": "slashing_reward_not_burned",
            "stylized": "reward stays in supply (stress subtracts only the burn)",
            "real_engine": real["slashing"]["reward_fraction"],
            "match": bool(real["slashing"]["conservation_ok"]),
            "note": "Real: reward = bond // 10 to the whistleblower; burned + reward == bond exactly.",
        },
        {
            "check": "coop_rollover_zero_onion_hashes",
            "stylized": str(stylized["invariants"]["coop_rollover_onion_hashes"]),
            "real_engine": str(real["coop_and_cap"]["coop_onion_hashes"]),
            "match": real["coop_and_cap"]["coop_onion_hashes"]
            == stylized["invariants"]["coop_rollover_onion_hashes"],
            "note": "SETTLE_COOP executed by the oracle recalculates exactly 0 onion hashes.",
        },
        {
            "check": "max_steps_anti_hash_bomb_cap",
            "stylized": str(params.max_steps),
            "real_engine": "4097 refused" if real["coop_and_cap"]["max_steps_over_cap_refused"] else "4097 ACCEPTED",
            "match": bool(real["coop_and_cap"]["max_steps_over_cap_refused"])
            and params.max_steps == 4096,
            "note": "The oracle refuses max_steps > 4096, the simulator's own cap.",
        },
        {
            "check": "leak_burns_full_offline_bond",
            "stylized": "1.0000 (full bond of one offline validator, single stress)",
            "real_engine": real["leak"]["offline_burn_fraction"],
            "match": real["leak"]["offline_burn_fraction"] == "1.0000",
            "note": (
                "Real leak is cumulative over stalled rounds (500 x age^2 per round); "
                "on the recovery path the quorum returns after "
                f"{real['leak']['rounds_to_recovery']} rounds with each offline bond at "
                "3000/10000 (70% burned, above the 1000 ejection line). The stylized "
                "100% burn is a harsher stress assumption, not oracle behaviour."
            ),
        },
        {
            "check": "qc_fee_split_breakeven_executable",
            "stylized": (
                f"breakeven {stylized['breakeven']['streams_per_epoch_ceil']} streams/epoch "
                f"(rotation average, {params.validators_total} validators / {params.qc_signers} signers)"
            ),
            "real_engine": "not present in the Python oracle (Rust-only)",
            "match": bool(real["has_qc_fee_split"]),
            "note": (
                "The oracle has no distribute_qc_fee / validator_fee_rewards; the QC fee "
                "split exists only in the sibling's Rust engine, which this slice does "
                "not execute. The 700-stream break-even is a stylized expectation with "
                "no real-oracle counterpart, and the oracle world has 4 validators, "
                "not the simulator's 7."
            ),
        },
    ]
    matches = sum(1 for c in checks if c["match"])

    core: dict[str, Any] = {
        "schema": REAL_ENGINE_SCHEMA,
        "profile": "onioncoin",
        "engine": (
            "OnionCoin/reference/onion_bft_prototype_v2.py (executed, not copied; "
            "the sibling's declared behavioral oracle)"
        ),
        "engine_file": real["engine_file"],
        "engine_file_sha256": real["engine_file_sha256"],
        "engine_note": (
            "The oracle emits no report digest and uses abstract integer units "
            "(bond 10000); provenance is the SHA-256 of the executed engine file "
            "and every comparison is a scale-free ratio. The QC fee split is "
            "Rust-only in the sibling and is NOT executed by this slice."
        ),
        "stylized_simulator": {
            "schema": stylized["schema"],
            "sha256": stylized["sha256"],
            "validators_total": params.validators_total,
            "qc_signers": params.qc_signers,
            "breakeven_streams_per_epoch_ceil": stylized["breakeven"][
                "streams_per_epoch_ceil"
            ],
        },
        "real_engine": {
            "oracle_validators": real["oracle_validators"],
            "oracle_required_bond": real["oracle_required_bond"],
            "has_qc_fee_split": real["has_qc_fee_split"],
            "slashing": real["slashing"],
            "leak": real["leak"],
            "coop_and_cap": real["coop_and_cap"],
            "all_supply_ok": real["all_supply_ok"],
        },
        "summary": {
            "total_scenarios": len(checks),
            "status_matches": matches,
            "status_mismatches": len(checks) - matches,
        },
        "rows": checks,
        "honesty": (
            "Comparative/educational analysis of a sibling prototype's own "
            "behavioral oracle. Not a solvency verdict, not a formal audit, "
            "not financial advice. The sibling is an experimental prototype "
            "that must not hold real funds."
        ),
    }
    return {**core, "sha256": hashlib.sha256(_canonical_bytes(core)).hexdigest()}


def render_comparison_markdown_onion(comparison: dict[str, Any]) -> str:
    """Render the stylized-vs-real-oracle OnionCoin comparison as Markdown."""
    s = comparison["summary"]
    real = comparison["real_engine"]
    sty = comparison["stylized_simulator"]
    leak = real["leak"]
    lines = [
        "# Satoshi Bench — Real Engine Comparison: onioncoin (OnionCoin)",
        "",
        "Generated by `python -m satoshi_bench.cli real-engine --profile onioncoin`.",
        "The real-engine column is produced by **executing** the sibling repo's own",
        "Python behavioral oracle (`reference/onion_bft_prototype_v2.py`, the",
        "sibling's declared source of truth: real Ed25519, integer-only consensus",
        "arithmetic) on fresh worlds — equivocation slashing (F7), the quadratic",
        "inactivity leak (F6), SETTLE_COOP and the 4096-step cap. The oracle emits",
        "no report digest and uses abstract units (bond 10000), so provenance is",
        "pinned by the SHA-256 of the executed engine file and every comparison",
        "is a scale-free ratio. OnionCoin has no BTC-shock profile in the bench:",
        "its stylized counterpart is this repo's own `onion-economics` simulator,",
        "so the comparison is a list of named checks, not shock rows.",
        "",
        f"- Engine file SHA-256: `{comparison['engine_file_sha256']}`",
        f"- Comparison SHA-256: `{comparison['sha256']}`",
        (
            f"- Stylized simulator: {sty['validators_total']} validators, "
            f"{sty['qc_signers']} QC signers, break-even "
            f"{sty['breakeven_streams_per_epoch_ceil']} streams/epoch."
        ),
        (
            f"- Real oracle world: {real['oracle_validators']} validators, required "
            f"bond {real['oracle_required_bond']} units, QC fee split present: "
            f"**{'yes' if real['has_qc_fee_split'] else 'NO (Rust-only)'}**."
        ),
        (
            f"- Checks matching: **{s['status_matches']}/{s['total_scenarios']}** "
            f"(mismatches: {s['status_mismatches']}). Supply conservation in the "
            f"oracle after every scenario: **{'OK' if real['all_supply_ok'] else 'FAILED'}**."
        ),
        "",
        "| Check | Stylized simulator | Real oracle | Match |",
        "|---|---|---|---|",
    ]
    for row in comparison["rows"]:
        lines.append(
            f"| {row['check']} | {row['stylized']} | {row['real_engine']} | "
            f"{'yes' if row['match'] else '**NO**'} |"
        )
    lines += [
        "",
        "## Reading the divergence",
        "",
        "The hard invariants agree exactly: slashing burns 90% of the bond with",
        "the other 10% paid (not burned) to the whistleblower, cooperative",
        "settlement recalculates exactly 0 onion hashes, and the anti-hash-bomb",
        "cap is 4096 steps on both sides. Two stylized assumptions do NOT survive",
        "execution. First, the deflation stress burns one offline validator's",
        "full bond at once; the real leak is cumulative (500 x age^2 units per",
        f"stalled round, trigger after {leak['leak_trigger_rounds']} stalled rounds)",
        "and on the oracle's recovery path (2 of 4 online) the quorum recovers",
        f"after {leak['rounds_to_recovery']} rounds with each offline bond at 3000",
        "of 10000 — 70% burned, still above the 1000-unit ejection line. Second,",
        "the simulator's headline break-even (700 streams/epoch) rests on the QC",
        "fee split averaged over a 7-validator / 5-signer rotation — but the",
        "Python oracle has no fee split at all (that rule is Rust-only in the",
        "sibling, and this slice does not execute Rust), and its world has 4",
        "validators. The break-even is therefore a stylized expectation with no",
        "real-oracle counterpart, not an executed result.",
        "",
        "> " + comparison["honesty"],
        "",
    ]
    return "\n".join(lines)
