"""Deterministic calibration of stylized profiles against REAL sibling reports.

Cycle (never silent self-tuning):

1. **detect** – read real ``schema_version: 1`` reports emitted by sibling
   projects (``satoshi-dollar`` stress matrix, ``btcdown-inverse-token``
   volatility drag, ``satoshi-mirror`` peg series), refusing any file whose
   embedded ``sha256`` does not match its canonical JSON;
2. **prove** – replay every real scenario with the stylized profile and with
   the candidate profile, using exact :class:`fractions.Fraction` arithmetic,
   and count status mismatches before/after;
3. **propose** – emit ``proposals`` flagged ``requires_human_approval: true``;
4. **approve/apply** – only :func:`apply_proposals`, called explicitly with the
   ids a human approved, produces a new hashed profile set
   (``satoshi-bench-profiles-v1``) that ``run --profiles`` can consume.

Everything is offline; no network, no telemetry.
"""

from __future__ import annotations

import hashlib
import html
import json
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from .benchmark import DEFAULT_PROFILES, ProtocolProfile, _canonical_bytes

CALIBRATION_SCHEMA = "satoshi-bench-calibration-v1"
PROFILES_SCHEMA = "satoshi-bench-profiles-v1"
BPS = 10_000
MAX_INPUT_BYTES = 5 * 1024 * 1024

_REAL_TO_BENCH_STATUS = {"SOLVENT": "healthy", "LIQUIDATED": "liquidate", "INSOLVENT": "insolvent"}

# Reference sideways path used by run_benchmark (30 days, +5%/-5%).
_BENCH_SIDEWAYS = [Fraction(5, 100), Fraction(-5, 100)] * 15


class CalibrationError(ValueError):
    """Raised when an input report is missing, tampered or malformed."""


def _sha(core: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_bytes(core)).hexdigest()


def _with_hash(core: dict[str, Any]) -> dict[str, Any]:
    return {**core, "sha256": _sha(core)}


def _dec4(value: Fraction) -> str:
    return str((Decimal(value.numerator) / Decimal(value.denominator)).quantize(Decimal("0.0001")))


def _frac_str(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def load_verified_report(path: str | Path) -> dict[str, Any]:
    """Load a JSON report and verify its embedded canonical SHA-256."""
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise CalibrationError(f"arquivo inválido (ou symlink): {p}")
    if p.stat().st_size > MAX_INPUT_BYTES:
        raise CalibrationError(f"arquivo excede {MAX_INPUT_BYTES} bytes: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CalibrationError(f"JSON inválido em {p}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("sha256"), str):
        raise CalibrationError(f"{p.name}: relatório sem sha256 embutido — recusado")
    core = {k: v for k, v in data.items() if k != "sha256"}
    if _sha(core) != data["sha256"].lower():
        raise CalibrationError(f"{p.name}: sha256 DIVERGENTE — relatório adulterado, recusado")
    return data


def detect_kind(report: dict[str, Any]) -> str:
    """Classify a real report by shape (same rules as cypherverify.interop)."""
    keys = set(report)
    if report.get("schema_version") == 1:
        if {"parameters", "summary", "scenarios"} <= keys:
            return "satoshi-dollar/stress-matrix"
        if {"leverage", "regimes"} <= keys:
            return "btcdown-inverse-token/volatility-drag"
        if {"asset", "series", "persistent_depeg_alert"} <= keys:
            return "satoshi-mirror/peg-series"
        if {"delivery_rate", "latency_p95_s"} <= keys:
            return "resilientmesh-protocol/partition-sim"
    return "desconhecido"


def _stylized_status(initial_cr: Fraction, liq_cr: Fraction, shock: Fraction) -> str:
    post = initial_cr * (1 + shock)
    if post >= liq_cr:
        return "healthy"
    if post >= 1:
        return "liquidate"
    return "insolvent"


def _profile(profiles: tuple[ProtocolProfile, ...], key: str) -> ProtocolProfile:
    for prof in profiles:
        if prof.key == key:
            return prof
    raise CalibrationError(f"perfil {key!r} não encontrado")


def _calibrate_stress(report: dict[str, Any], profiles: tuple[ProtocolProfile, ...]) -> dict[str, Any]:
    params = report["parameters"]
    btc = Fraction(str(params["collateral_btc"]))
    debt = Fraction(str(params["debt_usd"]))
    spot = Fraction(str(params["btc_price_usd"]))
    if debt <= 0:
        raise CalibrationError("debt_usd deve ser positivo")
    real_initial = btc * spot / debt
    real_liq = Fraction(int(params["min_cr_bps"]), BPS)

    prof = _profile(profiles, "satoshi-dollar")
    cur_initial = Fraction(str(prof.initial_cr))
    cur_liq = Fraction(str(prof.liquidation_cr))

    rows = []
    before = after = 0
    for sc in report["scenarios"]:
        shock = Fraction(int(sc["shock_bps"]), BPS)
        real = _REAL_TO_BENCH_STATUS.get(sc["status"], "desconhecido")
        stylized = _stylized_status(cur_initial, cur_liq, shock)
        candidate = _stylized_status(real_initial, real_liq, shock)
        before += stylized != real
        after += candidate != real
        rows.append({
            "shock_bps": int(sc["shock_bps"]),
            "real_status": real,
            "stylized_status": stylized,
            "candidate_status": candidate,
        })

    proposals = []
    for param, cur, new in (("initial_cr", cur_initial, real_initial), ("liquidation_cr", cur_liq, real_liq)):
        if cur != new:
            proposals.append({
                "id": f"satoshi-dollar.{param}",
                "profile": "satoshi-dollar",
                "parameter": param,
                "current": _dec4(cur),
                "proposed": _dec4(new),
                "proposed_exact": _frac_str(new),
                "evidence": {"mismatches_before": before, "mismatches_after": after, "scenarios": len(rows)},
                "requires_human_approval": True,
                "status": "pending",
            })
    return {
        "kind": "satoshi-dollar/stress-matrix",
        "profile": "satoshi-dollar",
        "real_initial_cr": _dec4(real_initial),
        "real_liquidation_cr": _dec4(real_liq),
        "mismatches_before": before,
        "mismatches_after": after,
        "rows": rows,
        "proposals": proposals,
    }


def _bench_sideways_drag() -> Fraction:
    btc = inv = Fraction(1)
    for m in _BENCH_SIDEWAYS:
        btc *= 1 + m
        inv *= 1 - m
    return inv - (2 - btc)


def _calibrate_drag(report: dict[str, Any]) -> dict[str, Any]:
    bench_drag = _bench_sideways_drag()
    rows = []
    worst: tuple[Fraction, str] | None = None
    wiped = []
    for reg in report["regimes"]:
        drag = Fraction(str(reg["drag_exact"]))
        rows.append({"regime": reg["regime"], "drag": _dec4(drag), "wiped_out": bool(reg.get("wiped_out"))})
        if reg.get("wiped_out"):
            wiped.append(reg["regime"])
        if worst is None or drag < worst[0]:
            worst = (drag, reg["regime"])
    proposals = []
    if worst is not None and worst[0] < bench_drag:
        proposals.append({
            "id": "btcdown-inverse.drag_reference",
            "profile": "btcdown-inverse",
            "parameter": "drag_reference",
            "current": _dec4(bench_drag),
            "proposed": _dec4(worst[0]),
            "proposed_exact": _frac_str(worst[0]),
            "evidence": {"regime": worst[1], "reason": "regime real com drag pior que a referência lateral do bench"},
            "requires_human_approval": True,
            "status": "pending",
        })
    observations = []
    if wiped:
        observations.append(f"regimes com zeragem do token (-1x): {', '.join(wiped)} — o bench só marca "
                            "insolvência para choque único >= +100%; considerar cenário dependente de caminho")
    return {
        "kind": "btcdown-inverse-token/volatility-drag",
        "profile": "btcdown-inverse",
        "bench_sideways_drag": _dec4(bench_drag),
        "rows": rows,
        "proposals": proposals,
        "observations": observations,
    }


def _calibrate_peg(report: dict[str, Any]) -> dict[str, Any]:
    statuses: dict[str, int] = {}
    for s in report.get("series", []):
        statuses[s.get("status", "?")] = statuses.get(s.get("status", "?"), 0) + 1
    obs = []
    if report.get("persistent_depeg_alert"):
        obs.append(
            f"{report.get('asset')}: desvio persistente de peg ({report.get('max_consecutive_off_peg')} "
            "observações seguidas) — revisar margem de liquidação do perfil satoshi-mirror"
        )
    return {
        "kind": "satoshi-mirror/peg-series",
        "profile": "satoshi-mirror",
        "asset": report.get("asset"),
        "status_counts": dict(sorted(statuses.items())),
        "persistent_depeg_alert": bool(report.get("persistent_depeg_alert")),
        "proposals": [],
        "observations": obs,
    }


def calibrate(
    paths: list[str | Path],
    profiles: tuple[ProtocolProfile, ...] = DEFAULT_PROFILES,
) -> dict[str, Any]:
    """Run detect → prove → propose over real reports and return a hashed result."""
    if not paths:
        raise CalibrationError("informe ao menos um relatório real")
    inputs, comparisons, proposals, observations = [], [], [], []
    for path in paths:
        report = load_verified_report(path)
        kind = detect_kind(report)
        inputs.append({"file": Path(path).name, "kind": kind, "sha256": report["sha256"], "verified": True})
        if kind == "satoshi-dollar/stress-matrix":
            comp = _calibrate_stress(report, profiles)
        elif kind == "btcdown-inverse-token/volatility-drag":
            comp = _calibrate_drag(report)
        elif kind == "satoshi-mirror/peg-series":
            comp = _calibrate_peg(report)
        else:
            observations.append(f"{Path(path).name}: tipo {kind} sem regra de calibração (apenas verificado)")
            continue
        proposals.extend(comp.pop("proposals"))
        observations.extend(comp.pop("observations", []))
        comparisons.append(comp)
    proposals.sort(key=lambda p: p["id"])
    core = {
        "schema": CALIBRATION_SCHEMA,
        "policy": "detectar -> provar -> propor -> aprovação humana; nunca autoajuste silencioso",
        "inputs": sorted(inputs, key=lambda i: (i["kind"], i["sha256"])),
        "comparisons": comparisons,
        "proposals": proposals,
        "observations": observations,
    }
    return _with_hash(core)


def apply_proposals(
    calibration: dict[str, Any],
    approved_ids: list[str],
    profiles: tuple[ProtocolProfile, ...] = DEFAULT_PROFILES,
) -> dict[str, Any]:
    """Apply ONLY explicitly approved proposals and emit a hashed profile set."""
    core = {k: v for k, v in calibration.items() if k != "sha256"}
    if calibration.get("schema") != CALIBRATION_SCHEMA or _sha(core) != calibration.get("sha256"):
        raise CalibrationError("calibração inválida ou adulterada — recusada")
    by_id = {p["id"]: p for p in calibration["proposals"]}
    unknown = sorted(set(approved_ids) - set(by_id))
    if unknown:
        raise CalibrationError(f"ids de proposta desconhecidos: {', '.join(unknown)}")
    table = {
        p.key: {
            "key": p.key,
            "name": p.name,
            "initial_cr": str(p.initial_cr),
            "liquidation_cr": str(p.liquidation_cr),
            "daily_leverage": str(p.daily_leverage),
        }
        for p in profiles
    }
    applied = []
    for pid in sorted(set(approved_ids)):
        prop = by_id[pid]
        if prop["parameter"] not in ("initial_cr", "liquidation_cr"):
            applied.append({"id": pid, "applied": False, "reason": "parâmetro apenas informativo"})
            continue
        table[prop["profile"]][prop["parameter"]] = prop["proposed"]
        applied.append({"id": pid, "applied": True, "value": prop["proposed"]})
    out = {
        "schema": PROFILES_SCHEMA,
        "calibration_sha256": calibration["sha256"],
        "approved": applied,
        "profiles": [table[k] for k in sorted(table)],
    }
    return _with_hash(out)


def load_profiles(path: str | Path) -> tuple[ProtocolProfile, ...]:
    """Load a hashed ``satoshi-bench-profiles-v1`` file produced by :func:`apply_proposals`."""
    data = load_verified_report(path)
    if data.get("schema") != PROFILES_SCHEMA:
        raise CalibrationError("arquivo não é satoshi-bench-profiles-v1")
    return tuple(
        ProtocolProfile(
            p["key"],
            p["name"],
            Decimal(p["initial_cr"]),
            Decimal(p["liquidation_cr"]),
            Decimal(p["daily_leverage"]),
        )
        for p in data["profiles"]
    )


def render_calibration_html(cal: dict[str, Any]) -> str:
    """Self-contained offline HTML summary of a calibration result."""
    esc = html.escape
    props = "".join(
        f"<tr><td>{esc(p['id'])}</td><td>{esc(p['current'])}</td><td><b>{esc(p['proposed'])}</b></td>"
        f"<td>{esc(json.dumps(p['evidence'], ensure_ascii=False))}</td><td>pendente de aprovação</td></tr>"
        for p in cal["proposals"]
    ) or "<tr><td colspan='5'>Nenhuma proposta — perfis consistentes com os relatórios reais.</td></tr>"
    inputs = "".join(
        f"<li>{esc(i['file'])} — {esc(i['kind'])} — <code>{esc(i['sha256'][:16])}…</code> ✔</li>"
        for i in cal["inputs"]
    )
    obs = "".join(f"<li>{esc(o)}</li>" for o in cal["observations"]) or "<li>—</li>"
    return (
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
        "<title>Satoshi Bench — Calibração</title><style>body{font-family:system-ui,sans-serif;"
        "max-width:960px;margin:2rem auto;padding:0 1rem;background:#0f172a;color:#e2e8f0}"
        "table{width:100%;border-collapse:collapse}th,td{padding:.5rem;border-bottom:1px solid #334155;"
        "text-align:left;font-size:.88rem}code{color:#93c5fd}</style></head><body>"
        "<h1>Calibração determinística</h1>"
        f"<p>{esc(cal['policy'])}</p><h2>Relatórios reais verificados</h2><ul>{inputs}</ul>"
        "<h2>Propostas</h2><table><thead><tr><th>ID</th><th>Atual</th><th>Proposto</th><th>Evidência</th>"
        f"<th>Status</th></tr></thead><tbody>{props}</tbody></table>"
        f"<h2>Observações</h2><ul>{obs}</ul><p><code>sha256 {esc(cal['sha256'])}</code></p></body></html>\n"
    )
