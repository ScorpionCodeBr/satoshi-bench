"""Command-line interface for Satoshi Bench."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .benchmark import DEFAULT_PROFILES, render_html_report, run_benchmark
from .calibration import (
    CalibrationError,
    apply_proposals,
    calibrate,
    load_profiles,
    load_verified_report,
    render_calibration_html,
)
from .onion_economics import render_onioncoin_html, simulate_onioncoin_economics
from .real_engines import (
    RealEngineUnavailable,
    compare_btcdown,
    compare_mirror,
    compare_niv,
    compare_onion,
    compare_satd,
    render_comparison_markdown,
    render_comparison_markdown_btcdown,
    render_comparison_markdown_mirror,
    render_comparison_markdown_niv,
    render_comparison_markdown_onion,
)


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="satoshi-bench",
        description="Laboratório comparativo determinístico de stress econômico para protocolos lastreados em BTC.",
    )
    parser.add_argument("--version", action="version", version=f"satoshi-bench {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Executa a matriz de stress e gera JSON (e opcionalmente HTML)")
    p_run.add_argument("--out-json", help="Caminho para gravar o relatório JSON")
    p_run.add_argument("--out-html", help="Caminho para gravar o relatório HTML estático")
    p_run.add_argument("--profiles", help="Perfis aprovados (satoshi-bench-profiles-v1) em vez dos estilizados")

    p_cal = sub.add_parser(
        "calibrate",
        help="Compara perfis com relatórios REAIS dos projetos irmãos e gera propostas (sem aplicar)",
    )
    p_cal.add_argument("inputs", nargs="+", help="Relatórios JSON reais (stress_matrix, volatility_drag, peg_series)")
    p_cal.add_argument("--out-json", help="Gravar satoshi-bench-calibration-v1")
    p_cal.add_argument("--out-html", help="Gravar resumo HTML offline")

    p_apply = sub.add_parser("apply", help="Aplica SOMENTE as propostas aprovadas por um humano")
    p_apply.add_argument("calibration", help="Arquivo satoshi-bench-calibration-v1")
    p_apply.add_argument("--approve", required=True, help="IDs aprovados separados por vírgula")
    p_apply.add_argument("--out", required=True, help="Gravar satoshi-bench-profiles-v1")

    p_real = sub.add_parser(
        "real-engine",
        help="Executa o motor REAL de um projeto irmão e compara com o perfil estilizado",
    )
    p_real.add_argument("--profile", default="satoshi-dollar",
                        help="Perfil com fatia de motor real (hoje: satoshi-dollar, btcdown-inverse, satoshi-mirror, bitchem-niv, onioncoin)")
    p_real.add_argument("--out-json", help="Gravar satoshi-bench-real-engine-v1")
    p_real.add_argument("--out-md", help="Gravar relatório Markdown da comparação")

    p_onion = sub.add_parser(
        "onion-economics",
        help="Simula viabilidade econômica determinística do OnionCoin v0.2 (QC Fee Split + tokens IA)",
    )
    p_onion.add_argument("--out-json", help="Gravar satoshi-bench-onioncoin-economics-v1")
    p_onion.add_argument("--out-html", help="Gravar relatório HTML offline")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "run":
            profiles = load_profiles(args.profiles) if args.profiles else DEFAULT_PROFILES
            report = run_benchmark(profiles)
            serialized = _dump(report)
            if args.out_json:
                Path(args.out_json).write_text(serialized, encoding="utf-8")
            else:
                print(serialized, end="")
            if args.out_html:
                Path(args.out_html).write_text(render_html_report(report), encoding="utf-8")
            return 0

        if args.command == "calibrate":
            cal = calibrate(args.inputs)
            if args.out_json:
                Path(args.out_json).write_text(_dump(cal), encoding="utf-8")
            if args.out_html:
                Path(args.out_html).write_text(render_calibration_html(cal), encoding="utf-8")
            for p in cal["proposals"]:
                print(f"[PROPOSTA] {p['id']}: {p['current']} -> {p['proposed']} (requer aprovação humana)")
            for o in cal["observations"]:
                print(f"[OBS] {o}")
            print(f"{len(cal['inputs'])} relatório(s) verificados | {len(cal['proposals'])} proposta(s) | "
                  f"sha256 {cal['sha256']}")
            if not args.out_json:
                print(_dump(cal), end="")
            return 0

        if args.command == "apply":
            cal = load_verified_report(args.calibration)
            ids = [i.strip() for i in args.approve.split(",") if i.strip()]
            out = apply_proposals(cal, ids)
            Path(args.out).write_text(_dump(out), encoding="utf-8")
            print(f"Perfis aprovados gravados em {args.out} (sha256 {out['sha256']})")
            return 0

        if args.command == "real-engine":
            if args.profile == "satoshi-dollar":
                comparison = compare_satd()
                renderer = render_comparison_markdown
            elif args.profile == "btcdown-inverse":
                comparison = compare_btcdown()
                renderer = render_comparison_markdown_btcdown
            elif args.profile == "satoshi-mirror":
                comparison = compare_mirror()
                renderer = render_comparison_markdown_mirror
            elif args.profile == "bitchem-niv":
                comparison = compare_niv()
                renderer = render_comparison_markdown_niv
            elif args.profile == "onioncoin":
                comparison = compare_onion()
                renderer = render_comparison_markdown_onion
            else:
                raise RealEngineUnavailable(
                    f"real-engine slice not implemented yet for {args.profile!r}; "
                    "available: satoshi-dollar, btcdown-inverse, satoshi-mirror, bitchem-niv, onioncoin"
                )
            if args.out_json:
                Path(args.out_json).write_text(_dump(comparison), encoding="utf-8")
            if args.out_md:
                Path(args.out_md).write_text(renderer(comparison), encoding="utf-8")
            if not args.out_json and not args.out_md:
                print(_dump(comparison), end="")
            s = comparison["summary"]
            print(
                f"real-engine {args.profile}: {s['status_matches']}/{s['total_scenarios']} "
                f"status matches vs stylized | sha256 {comparison['sha256']}"
            )
            return 0

        if args.command == "onion-economics":
            rep = simulate_onioncoin_economics()
            serialized = _dump(rep)
            if args.out_json:
                Path(args.out_json).write_text(serialized, encoding="utf-8")
            else:
                print(serialized, end="")
            if args.out_html:
                Path(args.out_html).write_text(render_onioncoin_html(rep), encoding="utf-8")
            return 0
    except (CalibrationError, KeyError, ValueError, RealEngineUnavailable) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
