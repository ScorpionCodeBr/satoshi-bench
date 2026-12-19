"""Command-line interface for Satoshi Bench."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from .benchmark import render_html_report, run_benchmark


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
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "run":
        report = run_benchmark()
        serialized = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        if args.out_json:
            Path(args.out_json).write_text(serialized, encoding="utf-8")
        else:
            print(serialized, end="")
        if args.out_html:
            Path(args.out_html).write_text(render_html_report(report), encoding="utf-8")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
