# Changelog

## Unreleased

- **Real-engine slice 3 (ruler item 5, third sibling):** the
  `real-engine` CLI now also supports `--profile satoshi-mirror`,
  executing Satoshi Mirror's own collateral simulation
  (`satoshi-mirror/simulate.py`, `cr_after` / `CLASSES`) for its
  flagship Class A (target CR 1.80, liquidation CR 1.50, inclusive
  line), and running the same BTC shocks under a simultaneous +10%
  mirrored-asset move — the engine's second leg, which the stylized
  profile cannot express. That engine emits no report digest and is
  float-based, so provenance is pinned by the SHA-256 of the executed
  engine file itself and its returned CR values are quantized to 4
  places. Checked-in report: `docs/real-engine-satoshi-mirror.md`.
  Headline finding: the stylized profile implies a maximum survivable
  flat BTC drop of 0.3143, more than double the real Class A engine's
  0.1667; at a −30% BTC shock the stylized profile reports `healthy`
  while the real engine reports `liquidate`, and with the asset up
  +10% simultaneously the real engine liquidates even at −15%
  (3/6 status matches; at −50%/−70% both sides are
  undercollateralized and differ only in label). Remaining item-5
  slices: `bitchem-niv`, OnionCoin.
- **Real-engine slice 2 (ruler item 5, second sibling):** the
  `real-engine` CLI now also supports `--profile btcdown-inverse`,
  executing BTCDOWN's own volatility-drag engine
  (`btcdown-inverse-token/simulation/volatility_drag_report.py`, exact
  `Fraction` arithmetic), verifying its regime report SHA-256
  independently, running each bench shock as a single-day path through
  the real engine, and comparing the exact 30-day sideways drag on both
  sides. Checked-in report: `docs/real-engine-btcdown-inverse.md`.
  Headline finding: the inverse NAV factor (1 − shock) and the exact
  sideways drag agree on every row, but at a −70% BTC shock the stylized
  profile reports `liquidate` (its collateral ratio moves with the BTC
  price) while the real engine reports `healthy` — a BTC fall is when an
  inverse token gains (NAV factor 1.70); the real engine has no
  liquidation rule, only wipe-out on a +100% single-day rise (5/6 status
  matches). Remaining item-5 slices: `satoshi-mirror`, `bitchem-niv`,
  OnionCoin.
- Calibration proposals are unchanged and still require explicit human
  approval (`apply --approve`); nothing here applies one.

## 0.2.0 — 2026-12-31

- **Real-engine slice 1 (ruler item 5, first sibling):** new
  `real-engine` CLI command and `satoshi_bench.real_engines` module. For
  the `satoshi-dollar` profile, satoshi-bench now **executes the sibling
  repo's own stress engine** (`satoshi-dollar/prototype/tools/
  stress_matrix.py`, exact `Fraction` arithmetic) instead of relying only
  on stylized parameters, verifies the engine report's SHA-256
  independently, and emits a hashed side-by-side comparison
  (`satoshi-bench-real-engine-v1`) of stylized vs real-engine outcomes.
  Checked-in report: `docs/real-engine-satoshi-dollar.md`. Headline
  finding: at a -15% BTC shock the stylized profile reports `healthy`
  while SATD's real engine reports `liquidate`, because the engine's
  minimum collateral ratio is 1.50, not the stylized 1.10 (5/6 status
  matches; post-shock CR agrees on every row).
- The remaining four profiles (`satoshi-forex-dex`, `satoshi-mirror`,
  `bitchem-niv`, `btcdown-inverse`) are still stylized; their real-engine
  slices are the next items in the queue.
- Calibration proposals are unchanged and still require explicit human
  approval (`apply --approve`); nothing in this release applies one.

## 0.1.0

- Deterministic stress matrix over stylized profiles, canonical JSON +
  SHA-256 report, offline HTML report, sideways volatility-drag
  comparison, deterministic calibration (detect -> prove -> propose ->
  approve), and the OnionCoin v0.2 economic simulator.
