"""Deterministic comparative stress-testing models for BTC-backed protocols.

All calculations use exact :class:`decimal.Decimal` arithmetic and emit
canonical JSON payloads with an embedded SHA-256 digest verifiable offline
(including by ``cypherverify``).
"""

from __future__ import annotations

import hashlib
import html
import json
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

SCHEMA = "satoshi-bench-report-v1"
Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
ONE = Decimal("1")


@dataclass(frozen=True)
class ProtocolProfile:
    """Stylized balance-sheet / collateralization parameters for a protocol."""

    key: str
    name: str
    initial_cr: Decimal  # e.g., Decimal("1.50") = 150%
    liquidation_cr: Decimal  # e.g., Decimal("1.10") = 110%
    daily_leverage: Decimal = Decimal("0")  # -1 for inverse daily token


DEFAULT_PROFILES: tuple[ProtocolProfile, ...] = (
    ProtocolProfile("satoshi-dollar", "Satoshi Dollar (DLC/ZK)", Decimal("1.50"), Decimal("1.10")),
    ProtocolProfile("satoshi-forex-dex", "Satoshi Forex DEX (SATX)", Decimal("1.60"), Decimal("1.15")),
    ProtocolProfile("satoshi-mirror", "Satoshi Mirror (Synthetic)", Decimal("1.75"), Decimal("1.20")),
    ProtocolProfile("bitchem-niv", "BitChem / NIV", Decimal("2.00"), Decimal("1.25")),
    ProtocolProfile("btcdown-inverse", "BTCDOWN (-1x Vault 2x NAV)", Decimal("2.00"), Decimal("1.00"), Decimal("-1")),
)

DEFAULT_SHOCKS: tuple[Decimal, ...] = (
    Decimal("-0.15"),
    Decimal("-0.30"),
    Decimal("-0.50"),
    Decimal("-0.70"),
    Decimal("0.30"),
    Decimal("0.50"),
)


def _canonical_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _r2(value: Decimal) -> str:
    return str(value.quantize(Q2, rounding=ROUND_HALF_EVEN))


def _r4(value: Decimal) -> str:
    return str(value.quantize(Q4, rounding=ROUND_HALF_EVEN))


def evaluate_shock(profile: ProtocolProfile, shock: Decimal) -> dict[str, Any]:
    """Evaluate a single BTC price shock against a protocol profile."""
    price_factor = ONE + shock
    if price_factor <= 0:
        raise ValueError("shock must keep BTC price strictly positive")

    post_cr = profile.initial_cr * price_factor
    if profile.daily_leverage == Decimal("-1"):
        # For a -1x daily inverse token backed by 2x NAV, equity moves inversely
        # against the shock while liability tracks the target inverse leg.
        nav_factor = ONE - shock
        if nav_factor <= 0:
            status = "insolvent"
            deficit = -nav_factor
        else:
            status = "healthy" if post_cr >= profile.liquidation_cr else "liquidate"
            deficit = Decimal("0")
        return {
            "protocol": profile.key,
            "name": profile.name,
            "shock_pct": _r2(shock * Decimal("100")),
            "initial_cr": _r4(profile.initial_cr),
            "post_shock_cr": _r4(post_cr),
            "inverse_nav_factor": _r4(nav_factor),
            "status": status,
            "deficit_ratio": _r4(deficit),
        }

    if post_cr >= profile.liquidation_cr:
        status = "healthy"
        deficit = Decimal("0")
    elif post_cr >= ONE:
        status = "liquidate"
        deficit = Decimal("0")
    else:
        status = "insolvent"
        deficit = ONE - post_cr

    return {
        "protocol": profile.key,
        "name": profile.name,
        "shock_pct": _r2(shock * Decimal("100")),
        "initial_cr": _r4(profile.initial_cr),
        "post_shock_cr": _r4(post_cr),
        "status": status,
        "deficit_ratio": _r4(deficit),
    }


def simulate_sideways_drag(daily_moves: list[Decimal]) -> dict[str, str]:
    """Compare cumulative BTC return vs a daily -1x rebalanced inverse token."""
    btc_nav = ONE
    inv_nav = ONE
    for move in daily_moves:
        btc_nav *= ONE + move
        inv_nav *= ONE - move
    ideal_inverse = ONE - (btc_nav - ONE)
    drag = inv_nav - ideal_inverse
    return {
        "days": str(len(daily_moves)),
        "btc_nav": _r4(btc_nav),
        "inverse_1x_nav": _r4(inv_nav),
        "ideal_linear_inverse": _r4(ideal_inverse),
        "volatility_drag": _r4(drag),
    }


def run_benchmark(
    profiles: tuple[ProtocolProfile, ...] = DEFAULT_PROFILES,
    shocks: tuple[Decimal, ...] = DEFAULT_SHOCKS,
) -> dict[str, Any]:
    """Run the full deterministic stress matrix and attach its SHA-256 digest."""
    rows = [evaluate_shock(profile, shock) for profile in profiles for shock in shocks]
    sideways = simulate_sideways_drag([Decimal("0.05"), Decimal("-0.05")] * 15)

    summary = {
        "total_scenarios": len(rows),
        "healthy": sum(1 for r in rows if r["status"] == "healthy"),
        "liquidate": sum(1 for r in rows if r["status"] == "liquidate"),
        "insolvent": sum(1 for r in rows if r["status"] == "insolvent"),
    }
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "summary": summary,
        "sideways_30d_5pct": sideways,
        "rows": rows,
    }
    digest = hashlib.sha256(_canonical_bytes(payload)).hexdigest()
    return {**payload, "sha256": digest}


def render_html_report(report: dict[str, Any]) -> str:
    """Render a self-contained offline HTML comparison table from a report."""
    esc = html.escape
    body_rows = []
    for row in report["rows"]:
        badge = {
            "healthy": "#16a34a",
            "liquidate": "#d97706",
            "insolvent": "#dc2626",
        }.get(row["status"], "#64748b")
        body_rows.append(
            "<tr>"
            f"<td>{esc(row['name'])}</td>"
            f"<td>{esc(row['shock_pct'])}%</td>"
            f"<td>{esc(row['initial_cr'])}</td>"
            f"<td>{esc(row['post_shock_cr'])}</td>"
            f"<td><span style='color:{badge};font-weight:600'>{esc(row['status'])}</span></td>"
            f"<td>{esc(row['deficit_ratio'])}</td>"
            "</tr>"
        )
    s = report["summary"]
    drag = report["sideways_30d_5pct"]
    return (
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
        "<title>Satoshi Bench — Relatório Comparativo de Stress</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:920px;margin:2rem auto;padding:0 1rem;"
        "background:#0f172a;color:#e2e8f0}table{width:100%;border-collapse:collapse;margin-top:1rem}"
        "th,td{padding:.55rem .7rem;border-bottom:1px solid #334155;text-align:left;font-size:.9rem}"
        "th{color:#94a3b8;font-size:.78rem;text-transform:uppercase}"
        ".meta{color:#94a3b8;font-size:.85rem;font-family:monospace;word-break:break-all}</style></head>"
        "<body><h1>Satoshi Bench — Stress Comparativo</h1>"
        f"<p>Cenários: <b>{s['total_scenarios']}</b> · Saudáveis: <b>{s['healthy']}</b> · "
        f"Liquidação: <b>{s['liquidate']}</b> · Insolvência: <b>{s['insolvent']}</b></p>"
        f"<p>Lateralização 30d (±5%/dia) — BTC NAV: <b>{esc(drag['btc_nav'])}</b> · "
        f"-1x NAV: <b>{esc(drag['inverse_1x_nav'])}</b> · Drag: <b>{esc(drag['volatility_drag'])}</b></p>"
        f"<p class='meta'>SHA-256: {esc(report['sha256'])}</p>"
        "<table><thead><tr><th>Protocolo</th><th>Choque BTC</th><th>CR Inicial</th>"
        "<th>CR Pós-Choque</th><th>Status</th><th>Déficit</th></tr></thead><tbody>"
        + "".join(body_rows)
        + "</tbody></table></body></html>\n"
    )
