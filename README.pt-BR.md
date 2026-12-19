# Satoshi Bench

[English](README.md) | **Português**

O **Satoshi Bench** é um **laboratório comparativo determinístico de stress econômico** para protocolos lastreados em Bitcoin do ecossistema ScorpionCodeBr (**`satoshi-dollar`**, **`satoshi-forex-dex`**, **`satoshi-mirror`**, **`bitchem-niv`** e **`btcdown-inverse-token`**).

## Para que serve na prática
Em vez de testar cada protocolo isoladamente com premissas diferentes, o Satoshi Bench submete todos aos **mesmos choques padronizados de preço** usando aritmética exata (`Decimal`, zero dependências externas, Python 3.10+):
- **Choques direcionais de BTC:** `-15%`, `-30%`, `-50%`, `-70%`, `+30%` e `+50%`, classificando cada perfil como `healthy`, `liquidate` ou `insolvent` e calculando o déficit residual (`deficit_ratio`).
- **Decaimento por volatilidade lateral (*volatility drag*):** simula 30 dias alternando `±5%`/dia para comparar o retorno acumulado do BTC contra um token inverso `-1x` rebalanceado diariamente.
- **Saída auditável offline:** gera um JSON canônico com `sha256` embutido (verificável offline pelo **`cypherverify`**) e um relatório **HTML estático** legível sem internet.

## Uso
```bash
python3 -m satoshi_bench.cli run --out-json report.json --out-html report.html
```

## Limite honesto da v0.1.0
Os perfis de `DEFAULT_PROFILES` são **parâmetros estilizados de colateralização e liquidação** para comparação lado a lado. Eles **não executam ainda** os motores completos ou contratos Solidity/Rust de cada repositório individual — portanto, o relatório serve para análise comparativa e educativa, não como auditoria formal ou recomendação financeira.

## Licença
MIT

## Calibração Determinística (`v0.2`)

O Satoshi Bench nunca se autoajusta em silêncio. Ele segue o ciclo auditável
**detectar -> provar -> propor -> aprovar** usando relatórios reais
(`schema_version: 1`) dos projetos irmãos (`satoshi-dollar`,
`btcdown-inverse-token`, `satoshi-mirror`):

```bash
# 1. Valida o SHA-256 dos relatórios, compara cenários e gera propostas
python -m satoshi_bench.cli calibrate stress.json drag.json \
  --out-json calibration.json --out-html calibration.html

# 2. Aplica SOMENTE os IDs aprovados explicitamente por um humano
python -m satoshi_bench.cli apply calibration.json \
  --approve satoshi-dollar.liquidation_cr --out profiles.json

# 3. Roda o benchmark usando o conjunto de perfis aprovado
python -m satoshi_bench.cli run --profiles profiles.json --out-json report.json
```

Toda proposta sai com `requires_human_approval: true`. Relatórios ou arquivos
de calibração adulterados são recusados pelo `sha256` canônico.

## Simulador Econômico do OnionCoin v0.2 (Economia de Tokens de IA)

Simula deterministicamente o ponto de equilíbrio (*break-even*) de validadores
sem inflação (`QC Fee Split`), capacidade de tokens de LLM por stream
(`4096 * 512 = 2.097.152` tokens) e resiliência contra exaustão de unidades sob
queima severa:

```bash
python -m satoshi_bench.cli onion-economics --out-json onion_econ.json --out-html onion_econ.html
```
