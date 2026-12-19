# Satoshi Bench

**English** | [Português](README.pt-BR.md)

**Satoshi Bench** is a **deterministic comparative economic stress-testing lab** for Bitcoin-backed protocols in the ScorpionCodeBr ecosystem (**`satoshi-dollar`**, **`satoshi-forex-dex`**, **`satoshi-mirror`**, **`bitchem-niv`**, and **`btcdown-inverse-token`**).

## What it is for in practice
Instead of testing each protocol separately with different assumptions, Satoshi Bench applies the **same standardized BTC price shocks** across all profiles using exact `Decimal` arithmetic (zero external runtime dependencies, Python 3.10+):
- **Directional BTC shocks:** `-15%`, `-30%`, `-50%`, `-70%`, `+30%`, and `+50%`, classifying each profile as `healthy`, `liquidate`, or `insolvent` and reporting any residual `deficit_ratio`.
- **Sideways volatility drag:** simulates 30 days alternating `±5%`/day to compare cumulative BTC performance against a daily rebalanced `-1x` inverse token.
- **Offline auditable output:** emits canonical JSON carrying a top-level `sha256` digest (verifiable offline with **`cypherverify`**) plus a self-contained static **HTML report**.

## Usage
```bash
python3 -m satoshi_bench.cli run --out-json report.json --out-html report.html
```

## Honest limitation of v0.1.0
`DEFAULT_PROFILES` uses **stylized collateralization and liquidation parameters** for side-by-side comparison. It does **not yet execute** the full simulation engines or Solidity/Rust contracts of each individual repository — treat the output as comparative/educational analysis, not as a formal audit or financial advice.

## License
MIT
