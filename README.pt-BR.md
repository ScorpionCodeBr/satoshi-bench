# Satoshi Bench

[English](README.md) | **Português**

Laboratório comparativo determinístico de stress econômico para protocolos lastreados em Bitcoin (**`satoshi-dollar`**, **`satoshi-forex-dex`**, **`satoshi-mirror`**, **`bitchem-niv`** e **`btcdown-inverse-token`**).

- Aritmética exata com `Decimal` (zero dependências externas, Python 3.10+).
- Choques padronizados de BTC (`-15%`, `-30%`, `-50%`, `-70%`, `+30%`, `+50%`) e simulação de decaimento por volatilidade lateral (30 dias, `±5%`/dia).
- Gera JSON canônico com `sha256` embutido (verificável offline pelo `cypherverify`) e relatório HTML estático offline.

## Uso
```bash
python3 -m satoshi_bench.cli run --out-json report.json --out-html report.html
```

## Licença
MIT
