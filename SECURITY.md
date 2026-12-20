# Security Policy / Política de Segurança

## Scope & Honest Status / Escopo e Estado Real

**Satoshi Bench** is an offline deterministic economic stress-testing and
calibration laboratory (`Decimal` / `Fraction` arithmetic, zero floats near
money, human-approved calibration proposals only).

- Refuses tampered input reports whose canonical `sha256` does not match,
  refuses symlinks, and enforces `MAX_INPUT_BYTES = 5 MiB`.
- Never performs silent parameter auto-tuning (`requires_human_approval: true`).
- Results model stylized and replayed balance-sheet scenarios; they are **not**
  financial advice or guarantees of live market solvency.

O **Satoshi Bench** é um laboratório offline determinístico de estresse e
calibração econômica (recusa relatórios com `sha256` divergente e nunca aplica
autoajuste silencioso). Seus modelos não constituem recomendação financeira.

## Reporting a Vulnerability / Como Reportar Falhas

Use GitHub **Private Vulnerability Reporting** ("Report a vulnerability" in the
**Security** tab) with a minimal JSON reproducer.
