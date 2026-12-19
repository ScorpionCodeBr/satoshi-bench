# Satoshi Bench

**English** | [Português](README.pt-BR.md)

Deterministic comparative economic stress-testing benchmark for Bitcoin-backed protocols (**`satoshi-dollar`**, **`satoshi-forex-dex`**, **`satoshi-mirror`**, **`bitchem-niv`**, and **`btcdown-inverse-token`**).

- Exact `Decimal` arithmetic (zero external runtime dependencies, Python 3.10+).
- Standardized BTC price shocks (`-15%`, `-30%`, `-50%`, `-70%`, `+30%`, `+50%`) and 30-day sideways volatility drag (`±5%`/day).
- Emits canonical JSON carrying a top-level `sha256` digest (verifiable offline with `cypherverify`) plus a self-contained static HTML report.

## Usage
```bash
python3 -m satoshi_bench.cli run --out-json report.json --out-html report.html
```

## License
MIT
