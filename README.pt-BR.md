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

## Limite honesto (atualizado na v0.2.0)
Os perfis de `DEFAULT_PROFILES` são **parâmetros estilizados de colateralização e liquidação** para comparação lado a lado. Desde a v0.2.0, três perfis — o **`satoshi-dollar`**, o **`btcdown-inverse`** e o **`satoshi-mirror`** — também podem ser executados pelos **motores reais** de seus repositórios irmãos (ver *Comparação com o Motor Real* abaixo); os outros dois perfis **ainda não executam** os motores completos ou contratos Solidity/Rust de seus repositórios. Portanto, todo o relatório serve para análise comparativa e educativa, não como auditoria formal ou recomendação financeira.

## Comparação com o Motor Real (`v0.2`)
Para o `satoshi-dollar`, o satoshi-bench carrega e **executa** o `prototype/tools/stress_matrix.py` do próprio repositório irmão (aritmética exata com `Fraction`), verifica de forma independente o SHA-256 do relatório do motor e emite uma comparação lado a lado com hash (`satoshi-bench-real-engine-v1`) contra o perfil estilizado:

```bash
# Checkout do irmão esperado ao lado deste repo (ou defina SATOSHI_BENCH_SIBLINGS_ROOT)
python3 -m satoshi_bench.cli real-engine --profile satoshi-dollar \
  --out-json real-engine.json --out-md real-engine.md
```

Relatório versionado: [`docs/real-engine-satoshi-dollar.md`](docs/real-engine-satoshi-dollar.md). Achado principal: num choque de -15% no BTC, o perfil estilizado reporta `healthy` enquanto o motor real do SATD reporta `liquidate` — a razão mínima de colateral do motor é 1,50, e não os 1,10 estilizados (5/6 status coincidem; o CR pós-choque coincide em todas as linhas).

Para o `btcdown-inverse`, o satoshi-bench executa o `simulation/volatility_drag_report.py` do próprio repositório irmão (aritmética exata com `Fraction` para um token -1x rebalanceado diariamente), verifica o SHA-256 do relatório de regimes de forma independente, roda cada choque do bench como um caminho de um único dia pelo motor real e compara o drag lateral exato de 30 dias dos dois lados:

```bash
python3 -m satoshi_bench.cli real-engine --profile btcdown-inverse \
  --out-json real-engine.json --out-md real-engine.md
```

Relatório versionado: [`docs/real-engine-btcdown-inverse.md`](docs/real-engine-btcdown-inverse.md). Achado principal: o fator NAV inverso (1 − choque) e o drag lateral exato coincidem em todas as linhas, mas num choque de −70% no BTC o perfil estilizado reporta `liquidate` — sua razão de colateral se move *junto* com o preço do BTC — enquanto o motor real reporta `healthy`, porque a queda do BTC é exatamente quando um token inverso ganha (fator NAV 1,70); o motor real não tem regra de liquidação, apenas exaustão (*wipe-out*) numa alta diária única de +100% (5/6 status coincidem).

Para o `satoshi-mirror`, o satoshi-bench executa o `simulate.py` do próprio repositório irmão (`cr_after` / `CLASSES`, a simulação de colateral cujos números a seção 3 do WHITEPAPER.md do irmão verifica) para sua Classe A principal (CR-alvo 1,80, CR de liquidação 1,50, linha inclusiva). Esse motor não emite digest de relatório e usa floats, então o satoshi-bench fixa a procedência com o SHA-256 do próprio arquivo do motor executado e quantiza os CRs retornados pelo motor a 4 casas:

```bash
python3 -m satoshi_bench.cli real-engine --profile satoshi-mirror \
  --out-json real-engine.json --out-md real-engine.md
```

Relatório versionado: [`docs/real-engine-satoshi-mirror.md`](docs/real-engine-satoshi-mirror.md). Achado principal: o perfil estilizado (CR inicial 1,75, CR de liquidação 1,20) implica uma queda máxima sobrevivível do BTC (ativo estável) de 0,3143, mais que o dobro dos 0,1667 do motor real da Classe A — em −30% o perfil estilizado ainda reporta `healthy` enquanto o motor real já liquida (3/6 status coincidem; em −50%/−70% os dois lados estão subcolateralizados e diferem só no rótulo). O motor real também tem duas pernas (o CR se move com o ativo espelhado também): com o ativo em alta simultânea de +10%, ele liquida já num choque de −15% no BTC, um cenário que o perfil estilizado não consegue expressar. As fatias dos demais perfis (`bitchem-niv` e o perfil do simulador do OnionCoin) estão na fila.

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
