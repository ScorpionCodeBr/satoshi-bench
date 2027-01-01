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
Os perfis de `DEFAULT_PROFILES` são **parâmetros estilizados de colateralização e liquidação** para comparação lado a lado. Desde a v0.2.0, quatro perfis — o **`satoshi-dollar`**, o **`btcdown-inverse`**, o **`satoshi-mirror`** e o **`bitchem-niv`** — também podem ser executados pelos **motores reais** de seus repositórios irmãos, e o simulador econômico do **OnionCoin** pode ser executado contra o oráculo comportamental real de seu irmão (ver *Comparação com o Motor Real* abaixo), completando as cinco fatias nomeadas do item 5 da régua. Um perfil do bench, o `satoshi-forex-dex`, segue apenas estilizado, e nenhuma fatia executa a pilha completa de contratos Solidity/Rust de um irmão (o QC Fee Split do OnionCoin, que no irmão é só Rust, explicitamente não é executado). Portanto, todo o relatório serve para análise comparativa e educativa, não como auditoria formal ou recomendação financeira.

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

Relatório versionado: [`docs/real-engine-satoshi-mirror.md`](docs/real-engine-satoshi-mirror.md). Achado principal: o perfil estilizado (CR inicial 1,75, CR de liquidação 1,20) implica uma queda máxima sobrevivível do BTC (ativo estável) de 0,3143, mais que o dobro dos 0,1667 do motor real da Classe A — em −30% o perfil estilizado ainda reporta `healthy` enquanto o motor real já liquida (3/6 status coincidem; em −50%/−70% os dois lados estão subcolateralizados e diferem só no rótulo). O motor real também tem duas pernas (o CR se move com o ativo espelhado também): com o ativo em alta simultânea de +10%, ele liquida já num choque de −15% no BTC, um cenário que o perfil estilizado não consegue expressar.

Para o `bitchem-niv`, o satoshi-bench executa o livro-caixa do mecanismo do próprio repositório irmão (`simulator/hard_demo.py`, `Pool`: emissão recusada abaixo de 400% de cobertura, a tranche júnior VOL absorve um choque declarado primeiro, o crédito sênior da NIV só sofre haircut depois que a VOL é zerada) na sua posição canônica (4 BTC travados ao índice 100 emitindo 100 NIV), e confere cada choque contra o segundo motor, separado, do irmão (`simulator/vol_tranche.py`, `run_vol`, choque puro sem ruído e sem fuga). Os dois motores usam floats e não emitem digest de relatório, então o satoshi-bench fixa a procedência com o SHA-256 dos dois arquivos de motor executados e quantiza os valores retornados a 4 casas:

```bash
python3 -m satoshi_bench.cli real-engine --profile bitchem-niv \
  --out-json real-engine.json --out-md real-engine.md
```

Relatório versionado: [`docs/real-engine-bitchem-niv.md`](docs/real-engine-bitchem-niv.md). Achado principal: o perfil estilizado (CR inicial 2,00, CR de liquidação 1,25) subestima o mecanismo real — a emissão real exige 400% de cobertura, então em −50% o perfil estilizado já reporta `liquidate` enquanto o motor real segue totalmente coberto (CR pós-choque 2,0000, haircut sênior zero), e em −70% o perfil estilizado reporta `insolvent` com déficit de 0,4000 onde o crédito sênior real ainda está coberto por inteiro; o haircut sênior só começa após uma queda de 75%, e a sonda de limite honesto do próprio irmão em −80% (VOL zerada primeiro, depois haircut de 0,2000) é reproduzida por execução (4/6 status coincidem; os dois motores reais concordam em todas as linhas).

Para o `onioncoin`, o satoshi-bench executa o oráculo comportamental em Python do próprio repositório irmão (`OnionCoin/reference/onion_bft_prototype_v2.py`, a fonte da verdade declarada do irmão: Ed25519 real, aritmética de consenso só com inteiros) em mundos novos — slashing por equivocação (F7), o vazamento quadrático por inatividade (F6), o `SETTLE_COOP` e o teto anti-hash-bomb de 4096 passos — e o compara com o simulador estilizado `onion-economics` deste próprio repositório como uma lista de verificações nomeadas (o OnionCoin não tem perfil de choque de BTC). O oráculo não emite digest de relatório e usa unidades abstratas (fiança 10000), então a procedência é fixada pelo SHA-256 do próprio arquivo de motor executado e cada comparação é uma razão sem escala:

```bash
python3 -m satoshi_bench.cli real-engine --profile onioncoin \
  --out-json real-engine.json --out-md real-engine.md
```

Relatório versionado: [`docs/real-engine-onioncoin.md`](docs/real-engine-onioncoin.md). Achado principal: os invariantes duros concordam exatamente (o slashing queima 90% da fiança, com 10% pagos — não queimados — ao denunciante; a liquidação cooperativa recalcula exatamente 0 hashes da cebola; o teto é 4096 passos dos dois lados), mas duas premissas estilizadas não sobrevivem à execução (4/6 verificações coincidem): o estresse de deflação queima a fiança inteira de um validador offline de uma vez, enquanto o vazamento real é cumulativo (500 × idade² por rodada parada) e recupera o quórum após 6 rodadas com cada fiança offline em 3000/10000 (70% queimado, acima da linha de ejeção); e o break-even de 700 streams do simulador repousa no QC Fee Split mediado por uma rotação de 7 validadores/5 signatários, enquanto o oráculo Python não tem fee split algum (no irmão é só Rust, não executado aqui) e seu mundo tem 4 validadores — o break-even não tem contrapartida no oráculo real. Com esta fatia, as cinco fatias nomeadas do item 5 da régua estão completas.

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
