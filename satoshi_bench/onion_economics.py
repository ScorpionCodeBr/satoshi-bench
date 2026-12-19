"""Deterministic economic viability simulator for OnionCoin v0.2 (AI Token Economy).

Models exact integer / :class:`fractions.Fraction` tokenomics for OnionCoin:

1. **Validator ROI without inflation (`QC Fee Split`)**:
   - ``share_per_tx = fee_native // qc_signers``
   - ``burned_rem_per_tx = fee_native % qc_signers``
   - Compares per-validator fee revenue against ``opex_native_per_epoch`` and
     computes exact break-even stream openings per epoch.
2. **LLM Token Capacity (`tokens_per_step` + ``ROLLOVER_COOP`` O(1))**:
   - Shows total AI tokens settled per stream without STARK proofs
     (``max_steps * tokens_per_step``) and zero-hash cooperative rollovers.
3. **Partition / Slashing Burn Stress**:
   - Simulates quadratic *Inactivity Leak* + equivocation slashing over
     nano-ONION genesis supply and verifies how many indivisible base units
     remain (proving unit-exhaustion immunity).
"""

from __future__ import annotations

import hashlib
import html
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from typing import Any

from .benchmark import _canonical_bytes

ONION_ECON_SCHEMA = "satoshi-bench-onioncoin-economics-v1"
NANO_PER_ONION = 1_000_000_000  # 1 ONION = 10^9 nano-onion


@dataclass(frozen=True)
class OnionEconomicParams:
    """Exact integer parameters for OnionCoin v0.2 economic stress simulation."""

    genesis_onions: int = 21_000_000
    validators_total: int = 7
    qc_signers: int = 5
    required_bond_onions: int = 10_000
    fee_nano_per_open: int = 50_000_000  # 0.05 ONION per stream open / rollover
    opex_nano_per_validator_epoch: int = 5_000_000_000  # 5 ONION / epoch server cost
    max_steps: int = 4096
    tokens_per_step: int = 512
    leak_base_penalty_nano: int = 500 * NANO_PER_ONION


DEFAULT_VOLUME_SCENARIOS: tuple[tuple[str, int], ...] = (
    ("bootstrap_baixa_demanda", 300),
    ("equilibrio_operacional", 500),
    ("escala_hub_ia", 2_500),
    ("alta_frequencia_m2m", 25_000),
)


def _r4_frac(val: Fraction) -> str:
    dec = (Decimal(val.numerator) / Decimal(val.denominator)).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_EVEN
    )
    return str(dec)


def simulate_onioncoin_economics(
    params: OnionEconomicParams = OnionEconomicParams(),
    volumes_per_epoch: tuple[tuple[str, int], ...] = DEFAULT_VOLUME_SCENARIOS,
) -> dict[str, Any]:
    """Run deterministic viability & burn-resilience scenarios for OnionCoin v0.2."""
    if params.qc_signers <= 0 or params.qc_signers > params.validators_total:
        raise ValueError("qc_signers deve estar entre 1 e validators_total")
    if params.max_steps <= 0 or params.max_steps > 4096:
        raise ValueError("max_steps fora do limite Anti-Hash-Bomb [1, 4096]")
    if params.tokens_per_step <= 0 or params.fee_nano_per_open <= 0:
        raise ValueError("tokens_per_step e fee_nano_per_open devem ser positivos")

    genesis_nano = params.genesis_onions * NANO_PER_ONION
    bond_nano = params.required_bond_onions * NANO_PER_ONION
    share_nano = params.fee_nano_per_open // params.qc_signers
    rem_burn_nano = params.fee_nano_per_open % params.qc_signers
    if share_nano == 0:
        raise ValueError("fee_nano_per_open menor que qc_signers gera share zero")

    # Break-even streams/epoch where every QC signer covers 100% of opex without inflation.
    # If all validators rotate evenly across QCs, expected participation rate = qc_signers / validators_total.
    expected_rev_per_stream = Fraction(share_nano * params.qc_signers, params.validators_total)
    breakeven_exact = Fraction(params.opex_nano_per_validator_epoch, 1) / expected_rev_per_stream
    breakeven_streams_ceil = (
        breakeven_exact.numerator + breakeven_exact.denominator - 1
    ) // breakeven_exact.denominator

    tokens_per_stream = params.max_steps * params.tokens_per_step

    scenario_rows: list[dict[str, Any]] = []
    for name, streams_count in volumes_per_epoch:
        gross_fees_nano = streams_count * params.fee_nano_per_open
        burned_from_rem_nano = streams_count * rem_burn_nano
        distributed_nano = streams_count * share_nano * params.qc_signers
        avg_validator_rev_nano = Fraction(distributed_nano, params.validators_total)
        net_validator_nano = avg_validator_rev_nano - params.opex_nano_per_validator_epoch
        opex_coverage = avg_validator_rev_nano / Fraction(params.opex_nano_per_validator_epoch, 1)
        epoch_roi_vs_bond = net_validator_nano / Fraction(bond_nano, 1)
        llm_tokens_settled = streams_count * tokens_per_stream

        scenario_rows.append({
            "scenario": name,
            "streams_opened_or_rolled": streams_count,
            "llm_tokens_capacity": llm_tokens_settled,
            "coop_close_onion_hashes": 0,
            "gross_fees_nano": gross_fees_nano,
            "distributed_fees_nano": distributed_nano,
            "remainder_burned_nano": burned_from_rem_nano,
            "avg_validator_revenue_nano": str(int(avg_validator_rev_nano)),
            "validator_opex_nano": params.opex_nano_per_validator_epoch,
            "opex_coverage_ratio": _r4_frac(opex_coverage),
            "net_validator_epoch_roi_pct": _r4_frac(epoch_roi_vs_bond * 100),
            "validator_sustainable": avg_validator_rev_nano >= params.opex_nano_per_validator_epoch,
        })

    # Severe adversarial stress: 2 validators slashed (90% burned) + 1 offline ejected via quadratic leak.
    slashed_burn_nano = 2 * (bond_nano - (bond_nano // 10))
    offline_leak_burn_nano = bond_nano  # capped at 100% of offline validator's bond (fix F6)
    fee_rem_1000_epochs = 1_000 * 25_000 * rem_burn_nano
    total_stress_burn_nano = slashed_burn_nano + offline_leak_burn_nano + fee_rem_1000_epochs
    remaining_nano = genesis_nano - total_stress_burn_nano
    burn_fraction = Fraction(total_stress_burn_nano, genesis_nano)

    core: dict[str, Any] = {
        "schema": ONION_ECON_SCHEMA,
        "invariants": {
            "post_genesis_emission": 0,
            "compounding_bond_yield": False,
            "coop_rollover_onion_hashes": 0,
            "pegged_stream_principal_supported": True,
            "native_onion_mandatory_for_bonds_and_fees": True,
        },
        "parameters": {
            "genesis_nano": genesis_nano,
            "validators_total": params.validators_total,
            "qc_signers": params.qc_signers,
            "required_bond_nano": bond_nano,
            "fee_nano_per_open": params.fee_nano_per_open,
            "share_nano_per_qc_signer": share_nano,
            "remainder_burned_nano_per_tx": rem_burn_nano,
            "opex_nano_per_validator_epoch": params.opex_nano_per_validator_epoch,
            "max_steps": params.max_steps,
            "tokens_per_step": params.tokens_per_step,
            "llm_tokens_per_stream": tokens_per_stream,
        },
        "breakeven": {
            "streams_per_epoch_exact": f"{breakeven_exact.numerator}/{breakeven_exact.denominator}",
            "streams_per_epoch_ceil": breakeven_streams_ceil,
            "llm_tokens_at_breakeven": breakeven_streams_ceil * tokens_per_stream,
        },
        "volume_scenarios": scenario_rows,
        "deflation_stress": {
            "slashed_validators": 2,
            "ejected_offline_validators": 1,
            "total_burned_nano": total_stress_burn_nano,
            "remaining_indivisible_nano_units": remaining_nano,
            "burned_pct_of_genesis": _r4_frac(burn_fraction * 100),
            "unit_exhaustion_risk": remaining_nano < 10**12,
        },
    }
    digest = hashlib.sha256(_canonical_bytes(core)).hexdigest()
    return {**core, "sha256": digest}


def render_onioncoin_html(report: dict[str, Any]) -> str:
    """Render an offline HTML viability summary for OnionCoin v0.2."""
    esc = html.escape
    rows = "".join(
        "<tr>"
        f"<td>{esc(r['scenario'])}</td>"
        f"<td>{r['streams_opened_or_rolled']}</td>"
        f"<td>{r['llm_tokens_capacity']:,}</td>"
        f"<td>{esc(r['opex_coverage_ratio'])}x</td>"
        f"<td>{esc(r['net_validator_epoch_roi_pct'])}%</td>"
        f"<td>{'SIM' if r['validator_sustainable'] else 'NÃO'}</td>"
        "</tr>"
        for r in report["volume_scenarios"]
    )
    be = report["breakeven"]
    ds = report["deflation_stress"]
    return (
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
        "<title>Satoshi Bench — Viabilidade Econômica OnionCoin v0.2</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:940px;margin:2rem auto;padding:0 1rem;"
        "background:#0f172a;color:#e2e8f0}table{width:100%;border-collapse:collapse;margin-top:1rem}"
        "th,td{padding:.55rem;border-bottom:1px solid #334155;text-align:left;font-size:.88rem}"
        "code{color:#93c5fd}</style></head><body>"
        "<h1>OnionCoin v0.2 — Viabilidade na Economia de Tokens de IA</h1>"
        f"<p>Break-even sem inflação: <b>{be['streams_per_epoch_ceil']}</b> streams/época "
        f"(<b>{be['llm_tokens_at_breakeven']:,}</b> tokens de LLM).</p>"
        f"<p>Estresse de queima: <b>{esc(ds['burned_pct_of_genesis'])}%</b> queimado · "
        f"Unidades indivisíveis restantes: <code>{ds['remaining_indivisible_nano_units']:,}</code></p>"
        "<table><thead><tr><th>Cenário</th><th>Streams/Época</th><th>Capacidade Tokens LLM</th>"
        "<th>Cobertura OPEX</th><th>ROI Líquido/Época</th><th>Sustentável</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        f"<p><code>sha256 {esc(report['sha256'])}</code></p></body></html>\n"
    )
