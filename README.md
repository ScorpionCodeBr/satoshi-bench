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

## Deterministic Calibration (`v0.2`)

Satoshi Bench never tunes itself silently. Instead it follows a verifiable
**detect -> prove -> propose -> approve** loop against real `schema_version: 1`
reports from sibling projects (`satoshi-dollar` stress matrix,
`btcdown-inverse-token` volatility drag, `satoshi-mirror` peg series):

```bash
# 1. Verify input SHA-256 hashes, compare scenarios and emit proposals
python -m satoshi_bench.cli calibrate stress.json drag.json \
  --out-json calibration.json --out-html calibration.html

# 2. Explicitly apply ONLY human-approved proposal IDs
python -m satoshi_bench.cli apply calibration.json \
  --approve satoshi-dollar.liquidation_cr --out profiles.json

# 3. Re-run benchmark using the approved hashed profile set
python -m satoshi_bench.cli run --profiles profiles.json --out-json report.json
```

Every proposal carries `requires_human_approval: true`. Tampered input reports
or calibration files are refused by canonical `sha256`.

## OnionCoin v0.2 AI-Token Economic Simulator

Simulates deterministic non-inflationary validator break-even (`QC Fee Split`),
LLM token capacity per stream (`4096 * 512 = 2,097,152` tokens), and nano-unit
burn resilience:

```bash
python -m satoshi_bench.cli onion-economics --out-json onion_econ.json --out-html onion_econ.html
```
