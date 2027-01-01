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

## Honest limitation (updated in v0.2.0)
`DEFAULT_PROFILES` uses **stylized collateralization and liquidation parameters** for side-by-side comparison. Since v0.2.0, four profiles — **`satoshi-dollar`**, **`btcdown-inverse`**, **`satoshi-mirror`**, and **`bitchem-niv`** — can also be run through their sibling repositories' **real engines**, and the **OnionCoin** economics simulator can be run against its sibling's real behavioral oracle (see *Real Engine Comparison* below), completing ruler item 5's five named slices. One bench profile, `satoshi-forex-dex`, remains stylized-only, and no slice executes a sibling's full Solidity/Rust contract stack (the OnionCoin QC fee split, which is Rust-only in its sibling, is explicitly not executed). Treat all output as comparative/educational analysis, not as a formal audit or financial advice.

## Real Engine Comparison (`v0.2`)
For `satoshi-dollar`, satoshi-bench loads and **executes** the sibling repo's own `prototype/tools/stress_matrix.py` (exact `Fraction` arithmetic), independently verifies the engine report's SHA-256, and emits a hashed side-by-side comparison (`satoshi-bench-real-engine-v1`) against the stylized profile:

```bash
# Sibling checkout expected next to this repo (or set SATOSHI_BENCH_SIBLINGS_ROOT)
python3 -m satoshi_bench.cli real-engine --profile satoshi-dollar \
  --out-json real-engine.json --out-md real-engine.md
```

Checked-in report: [`docs/real-engine-satoshi-dollar.md`](docs/real-engine-satoshi-dollar.md). Headline finding: at a -15% BTC shock the stylized profile reports `healthy` while SATD's real engine reports `liquidate` — the engine's minimum collateral ratio is 1.50, not the stylized 1.10 (5/6 status matches; post-shock CR agrees on every row).

For `btcdown-inverse`, satoshi-bench executes the sibling repo's own `simulation/volatility_drag_report.py` (exact `Fraction` arithmetic for a daily-rebalanced -1x token), verifies its regime report SHA-256 independently, runs each bench shock as a single-day path through the real engine, and compares the exact 30-day sideways drag on both sides:

```bash
python3 -m satoshi_bench.cli real-engine --profile btcdown-inverse \
  --out-json real-engine.json --out-md real-engine.md
```

Checked-in report: [`docs/real-engine-btcdown-inverse.md`](docs/real-engine-btcdown-inverse.md). Headline finding: the inverse NAV factor (1 − shock) and the exact sideways drag agree on every row, but at a −70% BTC shock the stylized profile reports `liquidate` — its collateral ratio moves *with* the BTC price — while the real engine reports `healthy`, because a BTC fall is exactly when an inverse token gains (NAV factor 1.70); the real engine has no liquidation rule, only wipe-out on a +100% single-day rise (5/6 status matches).

For `satoshi-mirror`, satoshi-bench executes the sibling repo's own `simulate.py` (`cr_after` / `CLASSES`, the collateral simulation whose numbers the sibling's WHITEPAPER.md section 3 verifies) for its flagship Class A (target CR 1.80, liquidation CR 1.50, inclusive line). That engine emits no report digest and is float-based, so satoshi-bench pins provenance with the SHA-256 of the executed engine file itself and quantizes the engine's returned CR values to 4 places:

```bash
python3 -m satoshi_bench.cli real-engine --profile satoshi-mirror \
  --out-json real-engine.json --out-md real-engine.md
```

Checked-in report: [`docs/real-engine-satoshi-mirror.md`](docs/real-engine-satoshi-mirror.md). Headline finding: the stylized profile (initial CR 1.75, liquidation CR 1.20) implies a maximum survivable flat BTC drop of 0.3143, more than double the real Class A engine's 0.1667 — at −30% the stylized profile still reports `healthy` where the real engine already liquidates (3/6 status matches; at −50%/−70% both sides are undercollateralized and differ only in label). The real engine is also two-legged (CR moves with the mirrored asset too): with the asset up +10% simultaneously, it liquidates even at a −15% BTC shock, a scenario the stylized profile cannot express.

For `bitchem-niv`, satoshi-bench executes the sibling repo's own mechanism ledger (`simulator/hard_demo.py`, `Pool`: issuance refused below 400% coverage, the junior VOL tranche absorbs a declared shock first, the senior NIV claim is haircut only after VOL is wiped out) for its canonical position (4 BTC locked at index 100 issuing 100 NIV), and cross-checks every shock against the sibling's second, separate engine (`simulator/vol_tranche.py`, `run_vol`, pure shock with no noise and no flight). Both engines are float-based and emit no report digest, so satoshi-bench pins provenance with the SHA-256 of both executed engine files and quantizes returned values to 4 places:

```bash
python3 -m satoshi_bench.cli real-engine --profile bitchem-niv \
  --out-json real-engine.json --out-md real-engine.md
```

Checked-in report: [`docs/real-engine-bitchem-niv.md`](docs/real-engine-bitchem-niv.md). Headline finding: the stylized profile (initial CR 2.00, liquidation CR 1.25) understates the real mechanism — real issuance requires 400% coverage, so at −50% the stylized profile already reports `liquidate` while the real engine is still fully covered (post-CR 2.0000, senior haircut zero), and at −70% the stylized profile reports `insolvent` with a 0.4000 deficit where the real senior claim is still covered in full; the senior haircut starts only after a 75% drop, and the sibling's own honest-limit probe at −80% (VOL wiped first, then a 0.2000 haircut) is reproduced by execution (4/6 status matches; both real engines agree on every row).

For `onioncoin`, satoshi-bench executes the sibling repo's own Python behavioral oracle (`OnionCoin/reference/onion_bft_prototype_v2.py`, the sibling's declared source of truth: real Ed25519, integer-only consensus arithmetic) on fresh worlds — equivocation slashing (F7), the quadratic inactivity leak (F6), `SETTLE_COOP`, and the 4096-step anti-hash-bomb cap — and compares it against this repo's own stylized `onion-economics` simulator as a list of named checks (OnionCoin has no BTC-shock profile). The oracle emits no report digest and uses abstract units (bond 10000), so provenance is pinned by the SHA-256 of the executed engine file and every comparison is a scale-free ratio:

```bash
python3 -m satoshi_bench.cli real-engine --profile onioncoin \
  --out-json real-engine.json --out-md real-engine.md
```

Checked-in report: [`docs/real-engine-onioncoin.md`](docs/real-engine-onioncoin.md). Headline finding: the hard invariants agree exactly (slashing burns 90% of the bond with 10% paid — not burned — to the whistleblower; cooperative settlement recalculates exactly 0 onion hashes; the cap is 4096 steps on both sides), but two stylized assumptions do not survive execution (4/6 checks match): the deflation stress burns one offline validator's full bond at once, while the real leak is cumulative (500 × age² per stalled round) and recovers the quorum after 6 rounds with each offline bond at 3000/10000 (70% burned, above the ejection line); and the simulator's 700-stream break-even rests on the QC fee split averaged over a 7-validator/5-signer rotation, while the Python oracle has no fee split at all (Rust-only in the sibling, not executed here) and its world has 4 validators — the break-even has no real-oracle counterpart. With this slice, ruler item 5's five named slices are complete.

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
