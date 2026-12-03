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
src/predicao_seguranca_rio/  Regras e persistência da recepção local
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

Na etapa de pontuação sintética de 18/10/2026, passaram 186 testes completos. Os 155 testes de recepção, evidência, coleta, emissão, rótulos e pontuação também passaram em cópia isolada, sem dados reais ou SDD, incluindo 39 novos testes de pontuação. Os testes históricos permanecem separados dessa comprovação isolada. A reprodução a partir de um clone limpo ainda depende de disponibilizar o snapshot e os contratos locais de execução, que não são versionados. Não substituir a fonte por um download atualizado para tentar reproduzir os números apresentados.

Os resultados detalhados ficam localmente em `sdd/avaliacao_final_reserva_v1/`, incluindo previsões antes da pontuação, métricas anuais, cobertura, hashes e verificação independente. Os avaliadores recusam sobrescrever resultados existentes.

## Recepção local de CSV

A recepção preserva os bytes em um snapshot identificado por SHA-256 e registra a validação em JSON. Conteúdo repetido reutiliza o snapshot e recebe um novo registro de tentativa. Arquivos inválidos também são preservados, com o motivo da rejeição.

Na raiz do projeto, com arquivo e diretório de destino escolhidos:

```sh
uv run --no-sync python -B -m src.predicao_seguranca_rio caminho/arquivo.csv --dados caminho/dados_locais
```

A validação confere estrutura, chaves e o histórico de roubo de rua da capital. A competência usa o relógio real em America/Sao_Paulo. Validar um CSV não comprova sua publicação na fonte: esta etapa não coleta dados nem emite previsões.

Opcionalmente, acrescentar `--evidencia caminho/evidencia.json` para preservar e validar um registro manual de observação da fonte. O JSON exige `schema_version` igual a `1.0`, `tipo` igual a `observacao_manual`, `fonte_url`, `observado_em` com fuso, `csv_sha256`, `registrado_por` e `descricao`.

A validação confere a URL municipal do ISP, o hash dos bytes recebidos, o horário e a janela mensal. JSON inválido, hash divergente ou evidência rejeitada retornam erro sem apagar os arquivos recebidos. Um registro manual consistente continua identificado como manual: não há consulta à fonte, verificação independente ou autorização de emissão.

A recepção foi exercitada somente com arquivos sintéticos temporários. Os dados brutos e resultados reais existentes não foram modificados.

## Coleta HTTPS

A entrada `--coletar-fonte`, no lugar do caminho do CSV, executa uma única coleta do endereço municipal fixado. Usa TLS verificado, bloqueia proxies e redirecionamentos e não aceita URL ou data retroativa informada pelo operador. Limites: 15 segundos por operação, orçamento lógico de 60 segundos, corpo de 50 MiB e blocos de 64 KiB. Não há retentativa automática.

O fluxo reutiliza snapshots e validação do CSV. Registra `coleta.json`, eventos e manifesto ligados por SHA-256. Corpo incompleto fica em pendências; falhas não qualificam disponibilidade. A recepção manual continua aceitando somente `observacao_manual`.

A implementação foi testada com transporte e relógios simulados. Registros simulados identificam `ambiente=sintetico` e mantêm a disponibilidade real como não comprovada. Em 18/10/2026, uma coleta real separada confirmou HTTPS, corpo íntegro e dados até setembro/2026. O arquivo original foi preservado e a coleta recebeu snapshot próprio. Essa observação não garante a disponibilidade ou a revisão mais recente em outro instante.

Mesmo uma coleta real íntegra não emite previsões nem demonstra a primeira publicação absoluta dos dados. O orçamento é cooperativo; não garante interrupção imediata de DNS ou chamadas bloqueantes do sistema.

## Emissão local idempotente

A entrada `--emitir-coleta ID`, no lugar do caminho do CSV, usa uma coleta concluída para emitir o último valor t+2. Não acessa a rede. Confere evidência, snapshot, histórico e janela mensal antes de calcular. A chave inclui município, indicador, origem, alvo, horizonte e configuração; uma revisão do CSV não cria outra previsão oficial.

Repetir uma emissão confirmada retorna sua identificação e valor originais, sem recalcular. `--consultar-emissao ID` consulta um registro existente sem gravar tentativa. Revisões de entrada ficam identificadas pelos hashes, preservando a previsão e a escala MASE. A observação local de rótulos foi implementada com testes sintéticos; pontuação prospectiva permanece pendente.

Eventos e manifestos de emissão usam esquema 1.3. Uma confirmação separada após a publicação diferencia uma gravação concluída de uma interrupção. Registro corrompido, confirmação ausente ou emissão invalidada bloqueiam reposição automática e exigem inspeção.

A emissão foi exercitada somente com dados sintéticos em diretórios temporários, sem acessar o ISP ou emitir previsões reais. Testes com relógio injetado exigem raiz temporária explícita e mantêm `ambiente=sintetico`. Em 18/10/2026, a primeira emissão real confirmou 2.451 registros de roubo de rua na capital para novembro/2026, usando setembro/2026 em fase 2 como origem. A previsão foi congelada; o rótulo e a avaliação prospectiva permanecem pendentes.

## Rótulos e revisões de novembro/2026

`--observar-rotulos ID --corte INSTANTE` classifica as coletas locais confirmadas até o corte ISO 8601 com fuso. ID identifica a emissão existente. A operação não acessa a rede, emite previsões ou calcula métricas. O escopo atual é roubo de rua da capital em novembro/2026.

A primeira observação elegível em fase 2 fica como referência provisória. A primeira fase 3 fica como principal congelada; revisões posteriores não a substituem. Repetir a mesma coleta não duplica observações. Outra coleta com a mesma fase e valor é reobservação, mesmo quando outros dados do CSV mudaram. Regressões de fase, ausências e histórico descoberto depois ficam registrados separadamente.

A validação do rótulo aceita CSV com meses posteriores ao alvo. Exige mês encerrado, evidência direta íntegra e contagem/fase válidas. Eventos e manifestos usam esquema 1.4, com confirmação terminal e vínculos à emissão e às coletas. O processamento considera todas as coletas locais dentro do corte, em ordem documentada.

O fluxo foi executado somente com rótulos fictícios em diretórios temporários, sem novas consultas ao ISP ou métricas. O rótulo real de novembro e seu desempenho prospectivo continuam pendentes. Não há agendamento ou previsão de quando a fase 3 será publicada.

## Pontuação local de novembro/2026

`--pontuar-novembro ID --corte INSTANTE` pontua somente registros locais confirmados. ID identifica a emissão; o corte exige ISO 8601 com fuso e não pode ser futuro. O comando não coleta dados, observa rótulos, emite previsões ou treina modelos. Foi exercitado somente com dados sintéticos.

Os três relatórios são separados: provisória usa a primeira fase 2; principal preserva a primeira fase 3; revisada usa a última revisão fase 3 posterior à principal, aceita até o corte. Sem revisão posterior, a revisada fica ausente. Tanto a observação da fonte quanto a confirmação local precisam estar disponíveis no corte. Previsão, referência sazonal e escala MASE continuam congeladas na emissão.

Erro é previsão menos observado. MAE, RMSE, viés, MASE e ganho frente ao sazonal usam a mesma referência de cada conjunto. Sem rótulo, as métricas ficam nulas; escala zero deixa MASE ausente; MAE sazonal zero deixa o ganho ausente, com motivo. Cada conjunto contém no máximo um alvo, com cobertura e denominadores explícitos. Um mês não comprova estabilidade ou utilidade operacional.

Contribuições são identificadas por emissão/conjunto/observação/protocolo. Relatórios são identificados pelo escopo, conjunto, corte UTC e seleções/ocorrências. Repetições reutilizam as identidades; revisões não aumentam a amostra do relatório. Esquema 1.5 reutiliza a trava e a confirmação terminal. Corrupção ou publicação inconclusiva bloqueiam a operação, sem reparo automático ou placar parcial.

Para verificar apenas essa entrega com fixtures temporárias, sem dados reais ou SDD:

```sh
uv run --no-sync python -B -m unittest discover -s tests -p test_pontuacao.py -v
```

Nenhum rótulo real de novembro foi pontuado nesta implementação. O desempenho prospectivo continua pendente. O comando operacional não foi executado sobre os registros reais.

## Dashboard e próximos passos

O dashboard não será desenvolvido em Streamlit. A tecnologia e a forma de publicação serão decididas ao final, conforme as necessidades da entrega.

Esta seção será atualizada com:

- Tecnologia escolhida e motivo da decisão.
- Visualizações e forma de apresentar previsões e limitações.
- Origem dos dados exibidos e rotina de atualização.
- Instruções de execução e endereço de acesso, quando houver.

Antes de uma operação real, ainda é necessário definir a entrega, validar a disponibilidade dos dados e registrar emissões prospectivas. Novas ferramentas ou modelos dependerão de uma necessidade documentada.
