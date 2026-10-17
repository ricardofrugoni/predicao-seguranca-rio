# Predição de segurança no Rio de Janeiro

Projeto de previsão mensal de registros de segurança pública com dados do Instituto de Segurança Pública do Rio de Janeiro (ISP). A primeira entrega avalia roubo de rua no município do Rio de Janeiro, com validação temporal e preservação dos dados brutos.

O método escolhido foi avaliado retrospectivamente. O dashboard e a operação prospectiva ainda não foram implementados.

## Problema e método escolhido

- Alvo: `roubo_rua`, na capital, código municipal `3304557`.
- Horizonte: `t+2`, sendo `t` o último mês observado.
- Previsão: valor observado em `t`, sem ajuste de parâmetros.
- Unidade: quantidade de registros em um único mês-alvo, não a soma de dois meses.

Exemplo: com dados até novembro, prever janeiro usando o valor de novembro. Para uma emissão operacional, os dados de novembro precisam estar publicados em dezembro, antes do início de janeiro. Se houver atraso, cancelar a emissão sem mudar o horizonte.

No desenvolvimento foram comparados último valor, sazonal ingênuo, média de três meses e média de 12 meses. A regressão linear direta com um preditor também foi avaliada, mas teve MAE maior que o último valor. Não foi utilizado ensemble.

## Validação e resultados

O protocolo usa origens móveis mensais e histórico disponível somente até cada origem. A receita permanece fixa; observações de meses anteriores podem entrar em previsões posteriores, sem retreino.

| Etapa | Meses-alvo | Origens | MAE do último valor |
|---|---|---:|---:|
| Desenvolvimento | Janeiro/2018 a outubro/2023 | 70 | 384,26 |
| Avaliação final | Janeiro/2024 a dezembro/2025 | 24 | 246,54 |

Resultados da avaliação final, com 24/24 origens válidas e zero falhas:

| Método | MAE | RMSE | Viés | MASE |
|---|---:|---:|---:|---:|
| Último valor, escolhido | 246,54 | 346,48 | −5,29 | 0,297 |
| Sazonal ingênuo, referência fixa | 449,54 | 548,13 | −284,29 | 0,541 |

O último valor reduziu o MAE em 45,16% frente à referência sazonal. Seu MAE foi 183,00 em 2024 e 310,08 em 2025. MAE e RMSE estão em registros por mês; viés é previsão menos observado. A escala do MASE é calculada apenas no histórico permitido de cada origem.

A reserva 2024–2025 foi consumida para esta versão. Não será reapresentada como teste independente de uma receita alterada. As extensões de 2026 continuam sem avaliação preditiva.

O benchmark local do método escolhido, em três origens de desenvolvimento, atendeu aos limites definidos de inferência, emissão e memória. O maior p95 de emissão foi 1,143 s e o pico máximo de memória foi 25,32 MiB. Esses resultados não representam um SLA de produção.

## Dados e limitações

A entrada atual é o CSV oficial municipal do ISP, mantido localmente em `data/raw/BaseMunicipioMensal.csv`. Não há integração por API no fluxo avaliado.

Os dados brutos foram preservados. O indicador `roubo_rua` corresponde à soma de roubo a transeunte, roubo de celular e roubo em coletivo. Agregados, sobreposições e divergências em outros indicadores foram investigados sem corrigir os valores publicados na fonte.

A avaliação utiliza um snapshot revisado, sem reconstruir as versões disponíveis em cada emissão histórica. A análise exploratória já havia examinado períodos posteriores; portanto, a reserva não é um conjunto totalmente intocado. Fase 3 não significa que o registro seja imutável.

Os resultados não demonstram causalidade ou utilidade operacional. A validação prospectiva de publicação e emissão permanece pendente.

## Organização

```text
scripts/          Coleta exploratória, avaliações e benchmark
tests/           Testes de cortes temporais, métricas e falhas
data/raw/        Dados brutos locais, ignorados pelo Git
sdd/             Decisões e artefatos locais, ignorados pelo Git
SPEC.md          Especificação local, ignorada pelo Git
pyproject.toml   Configuração Python e dependências
uv.lock          Versões das dependências
```

Os avaliadores estão em `scripts/avaliar_baselines.py`, `scripts/avaliar_regressao.py` e `scripts/avaliar_reserva.py`. O benchmark está em `scripts/medir_suficiencia.py`.

A avaliação usa a biblioteca padrão do Python. O projeto declara pandas para a leitura e exploração dos dados. O script `scripts/baixar_isp.py` realiza coleta exploratória e sobrescreve o CSV de destino; não deve ser executado sobre o snapshot preservado.

## Ambiente local

Requisitos: Python 3.13 ou superior e uv. Na raiz do projeto:

```sh
uv sync --frozen
uv run --no-sync python -B -m unittest discover -s tests -v
```

A suíte passou nos 31 testes do ambiente local. A reprodução a partir de um clone limpo ainda depende de disponibilizar o snapshot e os contratos locais de execução, que não são versionados. Não substituir a fonte por um download atualizado para tentar reproduzir os números apresentados.

Os resultados detalhados ficam localmente em `sdd/avaliacao_final_reserva_v1/`, incluindo previsões antes da pontuação, métricas anuais, cobertura, hashes e verificação independente. Os avaliadores recusam sobrescrever resultados existentes.

## Dashboard e próximos passos

O dashboard não será desenvolvido em Streamlit. A tecnologia e a forma de publicação serão decididas ao final, conforme as necessidades da entrega.

Esta seção será atualizada com:

- Tecnologia escolhida e motivo da decisão.
- Visualizações e forma de apresentar previsões e limitações.
- Origem dos dados exibidos e rotina de atualização.
- Instruções de execução e endereço de acesso, quando houver.

Antes de uma operação real, ainda é necessário definir a entrega, validar a disponibilidade dos dados e registrar emissões prospectivas. Novas ferramentas ou modelos dependerão de uma necessidade documentada.
