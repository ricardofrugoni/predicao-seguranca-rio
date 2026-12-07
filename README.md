# Violência registrada no Rio de Janeiro

Painel público e pipeline de dados que organizam os registros oficiais de segurança pública da cidade do Rio de Janeiro, publicados pelo Instituto de Segurança Pública (ISP-RJ), para acompanhamento comunitário. O projeto mostra o que aumentou, o que diminuiu e onde os registros se concentram na cidade. Também indica quais comparações não podem ser feitas. Por fim, avalia, com validação temporal, uma previsão de roubos de rua com dois meses de antecedência.

**[Abrir o painel interativo →](https://codex42.ai/projetos/seguranca-rio/)**

[![Painel: resumo dos últimos 12 meses e variação por indicador](docs/painel.png)](https://codex42.ai/projetos/seguranca-rio/)

| Entrega | Local |
|---|---|
| Painel interativo (site estático) | [`painel/`](painel/) |
| Dados consumidos pelo painel | [`painel/dados/painel.json`](painel/dados/painel.json), [`painel/dados/mapa.json`](painel/dados/mapa.json) |
| Resultados congelados da previsão | [`resultados/avaliacao_t2_v1.json`](resultados/avaliacao_t2_v1.json) |
| Tratamento dos dados | [`src/predicao_seguranca_rio/painel.py`](src/predicao_seguranca_rio/painel.py), [`src/predicao_seguranca_rio/mapa.py`](src/predicao_seguranca_rio/mapa.py) |

## Sumário

1. [Contexto e finalidade](#1-contexto-e-finalidade)
2. [Principais achados](#2-principais-achados)
3. [O painel](#3-o-painel)
4. [Dados](#4-dados)
5. [Metodologia](#5-metodologia)
6. [Previsão de roubo de rua](#6-previsão-de-roubo-de-rua)
7. [Situação atual](#7-situação-atual)
8. [Limitações e uso responsável](#8-limitações-e-uso-responsável)
9. [Instalação e uso](#9-instalação-e-uso)
10. [Estrutura do repositório](#10-estrutura-do-repositório)
11. [Fonte, créditos e correções](#11-fonte-créditos-e-correções)
12. [Licença](#12-licença)

## 1. Contexto e finalidade

Os dados de segurança pública do Rio de Janeiro são abertos, mas pouco acessíveis. A base municipal tem 62 colunas, 92 municípios e mais de uma década de meses, e a base por delegacia tem mais de 38 mil linhas. As definições mudam com o tempo e os meses recentes são provisórios. Além disso, alguns totais não coincidem com a soma das partes. Na prática, a informação fica distante de quem mais precisa dela: moradores, associações de bairro, conselhos comunitários de segurança, jornalistas e gestores locais.

O painel foi desenhado como um instrumento de alerta para esse público. Ele faz quatro coisas:

- compara os últimos 12 meses com os 12 anteriores e sinaliza as categorias em alta;
- mostra em que áreas da cidade os registros se concentram e onde cresceram;
- explica as tendências de longo prazo, incluindo mudanças no perfil do crime;
- deixa de calcular uma variação quando o ISP muda a definição do indicador, em vez de exibir um número enganoso.

Um aumento sustentado é um ponto de partida para cobrar explicações, planejar prevenção e acompanhar políticas públicas. Não é prova de causa nem medida de risco individual.

## 2. Principais achados

Os números comparam anos completos (2019, último ano antes da pandemia, e 2025) na capital. Eles estão reproduzidos no painel, na seção "O crime mudou de forma?".

**Os golpes triplicaram, e o salto foi abrupto.** Os registros de estelionato passaram de 23.648 (2019) para 73.657 (2025), alta de 211,5%. O crescimento não foi gradual. A média mensal subiu de 3.216 (março a outubro de 2021) para 5.654 (janeiro a junho de 2022), um degrau de 75,8% em poucos meses. No mesmo intervalo, o furto de celular subiu 134,5% e o furto a transeunte, 85%. O roubo a transeunte ficou praticamente estável (+0,7%). Quando apenas os registros sem violência sobem juntos e de forma súbita, a explicação mais provável é uma mudança na forma ou na facilidade de registrar, somada à tendência real de crescimento das fraudes digitais.

**O roubo na rua caiu e não voltou.** O roubo a transeunte caiu 56,3% (de 40.456 para 17.662), e o total de roubos caiu 40,3%. A queda começou com o isolamento de 2020 e, ao contrário de outros crimes, não se reverteu.

**O celular continua sendo o alvo.** O furto de celular foi multiplicado por 3,1 (de 11.949 para 36.763), e o roubo de celular voltou a crescer (+21,8%). O aparelho dá acesso a contas bancárias e ao Pix, o que pode ligar o furto do celular ao golpe que vem depois. É uma hipótese coerente com os dados, mas o ISP não publica essa relação caso a caso.

**Decisões judiciais e leis aparecem nas séries.** As mortes por intervenção de agente do Estado caíram de 726 (2019) para 458 (2021) e 339 (2024), e voltaram a 450 em 2025. A queda coincide com as restrições a operações policiais em comunidades determinadas pelo STF na ADPF 635, a partir de junho de 2020, e aconteceu mesmo depois de a definição do indicador ser ampliada em fevereiro de 2020. Já o feminicídio passou a ser contado separadamente em outubro de 2024, depois que a Lei 14.994/2024 o tornou crime autônomo. Nesse caso, a série muda por definição, não por comportamento.

**A violência entre pessoas não diminuiu.** As ameaças estão 20,3% acima de 2019, o estupro 13,7% e as pessoas desaparecidas 38,9%. As mortes no trânsito (homicídio culposo) subiram 33,0%, de 603 para 802. São crimes historicamente subnotificados, e parte do aumento pode refletir mais disposição de registrar.

**Respondendo à pergunta "o crime mudou de modalidade?".** Os dados sustentam três conclusões:

- houve uma recomposição clara, com menos crimes de abordagem violenta, mais crimes sem contato e mais golpes;
- houve um degrau simultâneo no fim de 2021, apenas nos registros sem violência, típico de mudança na forma de registrar;
- mudanças de lei e decisões judiciais alteram as séries, às vezes por definição e às vezes por comportamento.

Os dados não permitem afirmar que os mesmos autores trocaram o roubo pelo golpe, porque os registros não identificam autoria. Também não dizem quanto do aumento é crime novo e quanto é registro mais fácil; para isso seria preciso comparar com pesquisas de vitimização.

**Alertas do último ano.** De novembro de 2025 a outubro de 2026, comparado aos 12 meses anteriores, as maiores altas foram:

| Indicador | Variação | Observação |
|---|---:|---|
| Roubo a comércio | +27,0% | |
| Latrocínio | +24,3% | menos de 100 casos |
| Furto a transeunte | +12,1% | |
| Ameaça | +10,7% | |
| Estelionato | +7,6% | |

**Distribuição na cidade.** No mesmo período, os maiores volumes de roubo de rua estão na área da 5ª DP (Centro, Lapa e Paquetá; 2.122 registros), da 32ª DP (Jacarepaguá, Cidade de Deus e Taquara; 1.825) e da 29ª DP (Madureira e arredores; 1.776). Os maiores volumes de estelionato estão em Campo Grande (35ª DP), Barra da Tijuca (16ª DP) e Jacarepaguá (32ª DP).

## 3. O painel

O painel é um site estático, sem bibliotecas externas, organizado em sete seções:

| Seção | Conteúdo |
|---|---|
| 01 Resumo | Frase-resumo e seis indicadores-chave com total, variação e tendência dos últimos 36 meses |
| 02 Variação | Variação de cada indicador comparável, ordenada e filtrável por grupo; indicadores bloqueados aparecem com o motivo |
| 03 Mapa | Mapa das 41 áreas de delegacia (CISP) colorido por registros, taxa por 100 mil habitantes ou variação. Ao passar o mouse sobre uma área, o painel lateral mostra todos os 26 tipos de registro dela |
| 04 Mudanças de padrão | Índice 2019 = 100 para roubos, furtos e golpes, achados comentados e o que os dados permitem ou não concluir |
| 05 Explorar | Série mensal ou soma móvel de 12 meses de qualquer indicador, com marcos de mudança de definição, meses provisórios e totais anuais |
| 06 Previsão | Previsão oficial vigente de roubo de rua e desempenho histórico do método |
| 07 Metodologia | Finalidade e o que os números não dizem |

[![Mapa por área: roubo de rua nos últimos 12 meses, com o detalhe da 12ª DP (Copacabana e Leme)](docs/mapa.png)](https://codex42.ai/projetos/seguranca-rio/#mapa)

Decisões de interface:

- todos os gráficos têm tooltip e uma tabela equivalente;
- os gráficos de linha podem ser navegados pelo teclado;
- há tema claro e escuro;
- a paleta foi validada para daltonismo;
- o layout se adapta ao celular.

## 4. Dados

### 4.1 Fontes

Todos os arquivos vêm do portal de dados abertos do ISP ([ispdados.rj.gov.br](https://www.ispdados.rj.gov.br/)).

| Arquivo | Conteúdo | Uso |
|---|---|---|
| `BaseMunicipioMensal.csv` | Registros mensais por município desde 2014 | Séries da capital, comparações e previsão |
| `BaseDPEvolucaoMensalCisp.csv` | Registros mensais por área de delegacia (CISP) desde 2003 | Mapa |
| `PopulacaoEvolucaoMensalCisp.csv` | População estimada por CISP | Taxas por 100 mil habitantes |
| `Relacao_RISPxAISPxCISP.csv` | Bairros cobertos por cada CISP | Nomes das áreas |
| `CISPshp.rar` | Limites geográficos das CISPs (shapefile, WGS 84) | Geometria do mapa |

### 4.2 Escopo e cobertura

- **Recorte:** município do Rio de Janeiro (código IBGE 3304557), 41 CISPs.
- **Período:** janeiro de 2014 a outubro de 2026 nas séries municipais. O mapa usa os últimos 24 meses publicados.
- **Indicadores:** 26, em quatro grupos: vida e integridade, roubos, furtos e outros registros.
- **Fora do escopo:** ocorrências não registradas na polícia, outros municípios e dados individuais de vítimas ou autores.

### 4.3 Arquivos publicados

`painel/dados/painel.json` traz:

- a origem do snapshot (URL, SHA-256 e data da coleta);
- a lista de meses e a fase de cada um;
- as séries mensais de cada indicador;
- por indicador, as comparações de 12 meses, do último mês e do acumulado do ano, além dos totais anuais e dos marcos de definição;
- a seção de previsão.

`painel/dados/mapa.json` traz:

- as janelas comparadas e a população de referência;
- para cada uma das 41 áreas: código, bairros, AISP, população, área em km², o contorno em SVG e, por indicador, total de 12 meses, variação, taxa por 100 mil habitantes e parcela do total da cidade.

## 5. Metodologia

O projeto seguiu um processo de especificação antes do código. Cada etapa teve objetivo, critério de conclusão e condição de parada registrados antes da execução. Nenhuma decisão foi tomada olhando o resultado que ela favoreceria. Esta seção descreve, na ordem em que foram feitas, todas as análises e técnicas usadas: o que cada etapa perguntava, como foi respondida e o que se concluiu.

### 5.1 Visão geral do processo

| Etapa | Pergunta | Técnicas principais | Resultado |
|---|---|---|---|
| 1. Coleta e preservação | Os dados analisados são exatamente os publicados? | Snapshot imutável, SHA-256, HTTPS verificado | Base auditável e reprodutível |
| 2. Análise de qualidade | A base é íntegra e coerente com o dicionário oficial? | Perfil estrutural, testes de identidade contábil, dupla implementação, confronto entre bases | Regras de validação e 739 divergências documentadas |
| 3. Disponibilidade e esparsidade | Que indicadores têm histórico suficiente? | Cobertura, proporção de zeros, sequências de zeros | Indicadores raros e séries curtas identificados |
| 4. Análise exploratória temporal | Como as séries evoluem e se comportam ao longo do ano? | Totais anuais por regime, índice sazonal normalizado por dias, extremos e variações interanuais | Tendências, sazonalidade descritiva e marcos de definição |
| 5. Estudo do alvo da previsão | O roubo de rua é previsível e com qual antecedência? | Estatística descritiva por período, decomposição por componente, autocorrelação de Pearson | Alvo, horizonte e contrato de informação |
| 6. Mudanças de padrão | O crime mudou de modalidade? | Índice de base 100, análise de degrau, comparação entre grupos, linha do tempo de marcos legais | Achados da seção 2 |
| 7. Comparações do painel | O que subiu ou caiu no último ano? | Janelas móveis de 12 meses, comparação interanual, acumulado do ano, bloqueio por regime | `painel.json` |
| 8. Análise espacial | Onde os registros se concentram? | Conferência de agregação, taxas por 100 mil, quintis, escala divergente, geometria computacional | `mapa.json` e mapa interativo |
| 9. Modelagem preditiva | Um método simples prevê o roubo de rua com dois meses de antecedência? | Validação com origem móvel, baselines, regressão linear (MQO), MAE/RMSE/viés/MASE, métricas de suficiência | Método escolhido e avaliado na reserva |
| 10. Operação prospectiva | A previsão pode ser verificada no futuro? | Emissão idempotente, máquina de estados de rótulos, pontuação em três conjuntos | Primeira previsão real registrada |

### 5.2 Coleta e preservação dos dados brutos

Cada arquivo baixado é guardado como snapshot imutável, identificado pelo SHA-256 dos bytes, e nunca é editado ou sobrescrito.

- **Coleta.** A base municipal é baixada por HTTPS com certificado TLS verificado, sem seguir redirecionamentos, com tempo máximo de 60 segundos e limite de 50 MB. Os cabeçalhos HTTP (data, `Last-Modified`, `ETag`, tamanho) são registrados como evidência.
- **Gravação atômica.** O download é gravado primeiro em uma pasta temporária e só é promovido a coleta válida depois de conferido o hash. Uma coleta interrompida nunca é confundida com uma coleta completa.
- **Bases por área.** Ficam em `data/raw/areas/<instante>/`, com um manifesto de hashes conferido a cada leitura. O arquivo de limites (`.rar` no formato RAR5) é extraído com a libarchive do sistema.
- **Verificação contínua.** Toda análise confere o hash do arquivo antes e depois do processamento e aborta se ele mudou durante a execução.

### 5.3 Análise de qualidade dos dados

Antes de qualquer gráfico ou modelo, a base municipal foi examinada como um objeto de auditoria. A primeira inspeção foi feita com pandas no script [`scripts/baixar_isp.py`](scripts/baixar_isp.py).

**Perfil estrutural.** Foram verificados:

- dimensões (13.984 linhas × 62 colunas no snapshot de 16/10/2026), tipos e período;
- unicidade da chave município + ano + mês, sem duplicatas;
- distribuição da coluna `fase` (13.800 linhas consolidadas e 184 provisórias);
- valores ausentes por coluna;
- consistência entre código e nome do município, incluindo variantes de grafia e nomes com problemas de codificação (padrões como `Ã` e `Â`, típicos de UTF-8 lido como latin-1).

**Testes de identidade contábil.** O dicionário oficial define vários indicadores como soma de outros. Cada definição foi testada linha a linha:

| Identidade testada | Resultado |
|---|---|
| `roubo_rua = roubo_transeunte + roubo_celular + roubo_em_coletivo` | Válida nas 13.984 linhas |
| `apreensao_drogas = posse + tráfico + apreensão sem autor` | 3.163 linhas divergentes, documentadas |
| `letalidade_violenta = hom_doloso + latrocinio + lesao_corp_morte + hom_por_interv_policial` | Diverge a partir de out/2024, e a diferença é exatamente o feminicídio |
| `cvli = hom_doloso + latrocinio + lesao_corp_morte` | Válida em todas as linhas, mas a documentação atual inclui o feminicídio desde out/2024, e os valores publicados não o incluem |
| `total_roubos` e `total_furtos` = soma das categorias | 739 registros divergentes |

**Investigação das 739 divergências.** As divergências de `total_roubos` (708) e `total_furtos` (738) foram reproduzidas e classificadas em três padrões:

- 707 diferenças pareadas, em que a diferença de roubos é exatamente o oposto da de furtos, concentradas em 2014–2018;
- 31 diferenças apenas em furtos, de setembro a dezembro de 2025;
- 1 diferença apenas em roubos, em abril de 2026.

Para descartar erro da própria análise, as somas foram refeitas em uma **segunda implementação independente**, com `csv.DictReader` e conversão inteira explícita, sem pandas. As duas produziram exatamente as mesmas diferenças.

**Confronto entre bases oficiais.** As divergências foram comparadas com três outras publicações do ISP: a base por delegacia (CISP, 38.410 linhas), a base estadual desde 1991 e uma edição municipal mais recente. Resultado: as divergências estão nas próprias publicações, e não em um arquivo local desatualizado. Como a fonte não explica a causa, **os valores oficiais foram mantidos**, sem substituir totais por somas nem excluir registros. Um pedido de esclarecimento ao ISP foi preparado com três exemplos concretos, ainda sem confirmação de recebimento.

**Catálogo de mudanças de definição.** A leitura das notas metodológicas e erratas do ISP gerou a lista de marcos que bloqueiam comparações:

- feminicídio separado de homicídio em outubro de 2024 (Lei 14.994/2024);
- nova titulação em homicídio doloso desde novembro de 2025;
- lesão seguida de morte incluída na morte por intervenção desde fevereiro de 2020;
- códigos de roubo e furto de bicicleta criados em junho de 2015.

**Decisão sobre índice agregado.** Indicadores com trajetórias, unidades e definições diferentes não devem ser somados. Por isso o projeto não cria um "índice de criminalidade".

### 5.4 Disponibilidade e esparsidade

Para cada um dos 55 indicadores foram calculados cobertura mensal, ausências, mínimo, máximo, número de valores distintos, proporção de zeros e a maior sequência de zeros por município, com as ausências interrompendo a sequência.

- Só feminicídio e tentativa de feminicídio têm ausências: existem apenas a partir de outubro de 2024 (23 meses no snapshot). Todos os demais têm os 152 meses.
- Vários indicadores são quase sempre zero: policiais civis mortos em serviço (99,8% de zeros), sequestro (99,7%) e roubo a banco (99,1%). Para eventos tão raros, uma variação percentual não tem sentido estatístico. Essa constatação deu origem ao aviso de "poucos casos" no painel.
- Zero não foi tratado como ausência, e ausência nunca foi tratada como zero.

### 5.5 Análise exploratória temporal

A análise exploratória descreve os registros publicados. Ela não mede risco individual nem causalidade e não serve como evidência de desempenho de previsão, porque usa todo o histórico.

**Totais anuais com cobertura.** Foram calculados 1.430 totais anuais (2 recortes × 55 indicadores × 13 anos). Cada total registra quantos meses foram observados, quais fases e se o ano mistura definições diferentes. Um ano incompleto não é anualizado, e um ano que atravessa um marco de definição é marcado como misto.

**Comparações com exposição equivalente.** Foram comparados 2025 com 2024 (anos completos) e janeiro a agosto de 2026 com o mesmo recorte de 2025. Um ano parcial nunca é comparado com um ano completo.

**Índice sazonal normalizado.** Para cada mês de cada ano:

```text
índice(mês) = (contagem do mês / dias do mês) / (contagem do ano / dias do ano)
```

A divisão pelos dias remove o efeito de meses com durações diferentes, como fevereiro. A divisão pelo nível anual remove o efeito de anos mais ou menos violentos. Foram usados somente anos completos de 2016 a 2023 dentro do mesmo regime de definição, exigindo pelo menos três anos. Entre os anos, foram calculados a mediana e os quartis, dando o mesmo peso a cada ano. Exemplos:

| Indicador | Mês mais alto (índice) | Mês mais baixo (índice) |
|---|---|---|
| Roubo de rua | fevereiro (1,112) | dezembro (0,928) |
| Roubo de veículo | março (1,116) | agosto (0,890) |
| Roubo de carga | dezembro (1,208) | julho (0,843) |
| Estelionato | agosto (1,088) | fevereiro (0,902) |

Os quartis descrevem a dispersão entre anos. Não são intervalos de confiança, e um pico de mediana não prova sazonalidade estável.

**Extremos e variações interanuais.** Para cada série foram registrados o máximo e a maior alta e a maior queda em relação ao mesmo mês do ano anterior, sempre dentro do mesmo regime. Esses pontos foram tratados como candidatos à inspeção, não como erros ou anomalias. Nenhuma observação foi removida, suavizada ou imputada.

**Verificação.** Os totais anuais foram recalculados por uma implementação independente sem pandas, com resultados idênticos.

### 5.6 Estudo do alvo da previsão: roubo de rua

O roubo de rua foi escolhido como primeiro alvo por quatro motivos: tem 152 meses completos na capital, sem lacunas nem zeros; sua composição foi confirmada; tem volume alto (cerca de 3.000 registros por mês); e é relevante para quem circula pela cidade.

**Estatística descritiva por período.** As médias mostram mudanças de nível que qualquer modelo precisa enfrentar:

| Período | Meses | Média mensal | Mediana | Desvio padrão |
|---|---:|---:|---:|---:|
| 2014–2019 | 72 | 5.011,9 | 5.111,0 | 966,7 |
| 2020–2021 | 24 | 3.262,8 | 3.150,0 | 741,3 |
| 2022–2025 | 48 | 3.020,8 | 3.033,5 | 340,2 |
| Jan–ago/2026 | 8 | 2.720,1 | 2.699,0 | 185,6 |

**Decomposição por componente.** O agregado foi separado em transeunte, celular e coletivo. Entre 2024 e 2026 (janeiro a agosto), a participação do celular passou de 37,9% para 44,9% e a do coletivo caiu de 11,3% para 6,3%. Ou seja, o agregado não é uma mistura fixa de componentes.

**Autocorrelação.** Foi calculada a correlação de Pearson entre a série e ela mesma deslocada em 1, 2 e 12 meses, por período, tanto no nível quanto nas diferenças de 1 e 12 meses:

| Período | Defasagem 1 | Defasagem 2 | Defasagem 12 |
|---|---:|---:|---:|
| 2014–2019 | 0,76 | 0,57 | 0,36 |
| 2020–2021 | 0,72 | 0,06 | 0,69 |
| 2022–2025 | 0,68 | 0,62 | −0,47 |

A leitura é a seguinte. O mês recente carrega muita informação sobre o seguinte, nos três períodos. A relação com o mesmo mês do ano anterior, por outro lado, é instável e chega a inverter o sinal depois de 2022. Isso antecipou o resultado da modelagem: métodos baseados no nível recente tendem a superar os baseados no calendário. Mesmo assim, as correlações não foram usadas para escolher o modelo automaticamente; a escolha ficou para a validação temporal.

**Definição do horizonte.** O ISP consolida os dados de um mês até o 11º dia útil do mês seguinte. Com o último mês publicado `t`, a emissão acontece durante `t+1`, e o primeiro mês ainda não iniciado é `t+2`. Por isso o horizonte é t+2, e uma previsão de t+1 seria a estimativa de um mês já em andamento. Se a publicação atrasar, a emissão é suspensa; o horizonte nunca é encurtado nem alongado silenciosamente.

**Contrato de informação (prevenção de vazamento).** Ao prever `t+2`, o modelo só pode usar valores até `t` que já estavam publicados. Ficam proibidos o valor de `t+1`, os componentes ou totais do mês-alvo, médias centradas e qualquer transformação ajustada com dados futuros.

### 5.7 Análise de mudanças de padrão

Esta análise responde à pergunta "o crime mudou de modalidade?" e gera os achados da seção 2.

1. **Comparação entre anos completos.** 2019, último ano antes da pandemia, contra 2025. Só entram anos com 12 meses observados e sem mistura de definições. Por isso a comparação de mortes por intervenção policial usa 2021, e não 2020, que atravessa a mudança de definição de fevereiro.
2. **Índice de base 100.** Roubos, furtos e estelionato foram reescalados para `100 × valor anual / valor de 2019`. Isso coloca séries de tamanhos muito diferentes no mesmo gráfico, com um só eixo, e torna visível a divergência das trajetórias.
3. **Análise de degrau.** Para separar crescimento gradual de mudança abrupta, foi comparada a média mensal de dois intervalos curtos em torno da mudança (março a outubro de 2021 contra janeiro a junho de 2022). O estelionato subiu 75,8% nesse intervalo.
4. **Comparação entre grupos.** O mesmo degrau foi medido em crimes com e sem violência. Os registros sem violência subiram juntos (furto de celular +134,5%, furto a transeunte +85%), enquanto o roubo a transeunte ficou estável (+0,7%). Um choque simultâneo apenas nos registros sem contato é a assinatura típica de uma mudança na forma de registrar, mais do que de uma mudança no comportamento criminal.
5. **Linha do tempo de marcos.** As quebras das séries foram alinhadas com marcos legais e judiciais (ADPF 635 em junho de 2020, Lei 14.994/2024, mudanças de titulação). Coincidência temporal foi tratada como hipótese, não como efeito causal estimado.

O que a análise não permite concluir também foi registrado: os registros não identificam autoria, então não é possível afirmar que os mesmos autores trocaram o roubo pelo golpe; e, sem pesquisa de vitimização, não é possível separar crime novo de registro mais fácil.

### 5.8 Comparações do painel

O módulo [`painel.py`](src/predicao_seguranca_rio/painel.py) aplica as regras da auditoria e recusa a entrada quando uma delas falha.

- **Validação de entrada:** uma linha por mês, sem meses faltantes; contagens inteiras não negativas; fase 2 ou 3; identidade do roubo de rua; hash do snapshot igual ao registrado na coleta.
- **Três comparações por indicador:**
  - janela móvel: soma dos últimos 12 meses contra os 12 anteriores, o que elimina a sazonalidade, porque cada janela contém todos os meses do ano;
  - último mês contra o mesmo mês do ano anterior;
  - acumulado do ano contra o mesmo recorte do ano anterior.
- **Bloqueio por regime.** Toda comparação verifica se as duas janelas estão no mesmo regime de definição. Se atravessam um marco, a variação não é calculada e o painel mostra o motivo.
- **Classificação.** Variações a partir de +5% são "aumento", a partir de −5% são "redução" e o intervalo entre elas é "estável". É uma convenção de leitura declarada, não um teste estatístico. Totais abaixo de 100 casos recebem o aviso "poucos casos".
- **Preservação.** Ausência nunca vira zero: o feminicídio antes de outubro de 2024 fica vazio, não zerado.

### 5.9 Análise espacial (mapa)

O módulo [`mapa.py`](src/predicao_seguranca_rio/mapa.py) monta o mapa sem bibliotecas geoespaciais.

**Conferência de agregação.** Para cada um dos 26 indicadores e cada um dos 24 meses, a soma das 41 áreas precisa reproduzir exatamente o total municipal. Na coleta de 04/12/2026 essa conferência fecha sem nenhuma diferença. Se não fechar, o mapa não é gerado.

**Medidas por área.**

- total dos últimos 12 meses e variação contra os 12 anteriores, com as mesmas regras de bloqueio do painel;
- taxa por 100 mil habitantes: `taxa = total / população × 100.000`, com a população estimada pelo ISP para cada área (referência: julho de 2022);
- parcela da cidade: `100 × total da área / total da cidade`.

A taxa não é calculada para áreas com menos de 20 mil moradores, como o trecho do Centro coberto pela 1ª DP, que tem 1.753 moradores e um fluxo diário muito maior. Nesses casos, a taxa por morador exageraria o risco artificialmente.

**Classificação das cores.**

- Totais e taxas: escala sequencial de uma só cor, com cinco classes por **quintis** (cortes nos percentis 20, 40, 60 e 80). Cada cor reúne cerca de um quinto das áreas, o que evita que poucas áreas extremas deixem todo o restante na mesma cor.
- Variação: escala **divergente** com duas cores e cinza no meio, cortes fixos em −15%, −5%, +5% e +15%, alinhados à convenção de estabilidade do painel.
- Áreas sem dado comparável aparecem hachuradas, nunca com a cor de zero.
- As paletas foram validadas para os três tipos principais de daltonismo e têm versões próprias para o tema escuro.

**Geometria computacional.**

1. **Leitura binária** do shapefile (polígonos, tipo 5) e da tabela `.dbf`, implementada com `struct` a partir da especificação do formato.
2. **Projeção equirretangular** centrada na cidade: a longitude é multiplicada pelo cosseno da latitude média, o que corrige a distorção leste-oeste numa área do tamanho de um município.
3. **Simplificação de Douglas-Peucker**, em versão iterativa: o algoritmo mantém apenas os vértices que se afastam mais de 0,6 unidade da linha simplificada, reduzindo o arquivo sem alterar a forma visível.
4. **Remoção de ilhas muito pequenas** com a área calculada pela fórmula de Gauss (shoelace), preservando sempre o maior polígono de cada área.
5. **Centroide ponderado por área** do maior polígono, para posicionar rótulos.

O resultado ocupa cerca de 220 KB.

### 5.10 Modelagem preditiva

**Protocolo de validação.** Foi definido e registrado antes de qualquer modelo:

- **Validação com origem móvel (rolling origin).** Para cada mês-alvo, o modelo é reajustado usando apenas o histórico disponível até a origem `t`. A janela é expansiva (sempre a partir de janeiro de 2014), com no mínimo 36 meses para cobrir três ciclos anuais. Cada origem simula exatamente o que se saberia naquele momento.
- **Divisão temporal em blocos:**

| Bloco | Meses-alvo | Quantidade | Uso |
|---|---|---:|---|
| Desenvolvimento | jan/2018 a out/2023 | 70 | Comparar métodos e escolher |
| Intervalo de separação | nov e dez/2023 | 2 | Não pontuados, para isolar a reserva dos rótulos usados na escolha |
| Reserva | jan/2024 a dez/2025 | 24 | Uma única avaliação, com a receita congelada |
| Extensões | 2026 | 8 | Diagnóstico separado, sem nova seleção |

- **Rótulos.** No desenvolvimento, só valores consolidados (fase 3) são aceitos como resposta correta.

**Métodos de referência (baselines).** Com `y_t` o último mês observado e alvo `y_{t+2}`:

| Método | Previsão de `y_{t+2}` |
|---|---|
| Último valor | `y_t` |
| Sazonal ingênuo | `y_{t-10}`, o mesmo mês do ano anterior ao alvo |
| Média de 3 meses | `(y_t + y_{t-1} + y_{t-2}) / 3` |
| Média de 12 meses | média de `y_{t-11}` a `y_t` |

O sazonal ingênuo foi fixado como referência de comparação antes dos resultados.

**Regressão linear direta.** O primeiro modelo candidato foi uma regressão com um preditor, ajustada por mínimos quadrados ordinários (MQO) em cada origem:

```text
previsão de y(t+2) = β0 + β1 · y(t)
β1 = Σ (x − x̄)(z − z̄) / Σ (x − x̄)²       β0 = z̄ − β1 · x̄
```

Os pares de ajuste são `(x, z) = (y_u, y_{u+2})`, usando apenas pares cujo rótulo `y_{u+2}` já era conhecido na origem. É uma previsão **direta** de dois passos, não uma previsão de um passo aplicada duas vezes. O último valor é um caso particular dela (`β0 = 0`, `β1 = 1`), então a regressão só seria adotada se corrigisse algum viés de forma consistente. Previsões negativas ou não finitas são registradas como falha, nunca corrigidas em silêncio.

**Métricas.** Com `e = previsão − observado`:

| Métrica | Fórmula | Papel |
|---|---|---|
| MAE | média de `\|e\|` | Métrica principal, em registros por mês |
| RMSE | raiz da média de `e²` | Penaliza erros grandes |
| Viés | média de `e` | Positivo indica superestimação |
| MASE | MAE dividido pela média de `\|y_m − y_{m−12}\|` no histórico | Compara com o erro sazonal ingênuo do próprio histórico |

**Regra de escolha.** A seleção seguiu a separação entre métrica a otimizar e métricas de suficiência (*optimizing* e *satisficing metrics*):

1. **Restrições de suficiência**, fixadas antes de medir: cobertura de 70 de 70 origens (S1); 100% de previsões válidas (S2); inferência com p95 ≤ 1 segundo (S3); emissão completa com p95 ≤ 60 segundos (S4); memória de pico ≤ 512 MiB (S5).
2. **Entre os métodos que atendem às restrições, minimizar o MAE de desenvolvimento.**
3. **Promoção por complexidade:** um modelo mais complexo só substitui o melhor baseline se reduzir o MAE em mais de 1 registro por mês nas mesmas 70 origens.
4. **Desempate:** menor RMSE, depois menor viés absoluto, depois a ordem pré-definida.

No benchmark de suficiência, os dois finalistas foram executados em três origens de referência, com repetições e aquecimento. Ambos atenderam com folga: inferência abaixo de 1 microssegundo, emissão completa em cerca de 1 segundo e pico de memória de cerca de 26 MB. Como nenhum dos dois violou as restrições, a decisão ficou só com o MAE.

**Resultado.** A regressão tem, por construção, erro menor nos próprios dados de ajuste. Na validação temporal, porém, ficou 35,5% pior que o último valor (MAE 520,72 contra 384,26). O método escolhido foi o mais simples, sem ensemble, e a receita foi congelada com hashes antes de abrir a reserva. Os números estão na seção 6.

### 5.11 Operação prospectiva

A avaliação retrospectiva usa dados já revisados pelo ISP. Por isso, a única confirmação verdadeira vem de previsões registradas antes do mês-alvo. O fluxo local foi construído para isso:

- **Emissão idempotente.** Cada previsão recebe um identificador igual ao SHA-256 da sua chave (município, indicador, origem, mês-alvo, horizonte e configuração congelada). Uma segunda execução para o mesmo mês devolve a emissão existente, em vez de criar outra.
- **Observação de rótulos como máquina de estados.** Cada nova coleta é classificada como referência provisória (primeiro valor fase 2), referência principal (primeiro valor fase 3), revisão posterior, reobservação idêntica, regressão de fase ou observação tardia. O histórico de revisões nunca é apagado.
- **Pontuação em três conjuntos.** A mesma previsão é pontuada contra o valor provisório, o consolidado e o revisado, em relatórios separados, sempre ao lado da referência sazonal.

### 5.12 Garantia de qualidade do código

- 207 testes automatizados com `unittest`, todos com dados sintéticos em diretórios temporários. Eles cobrem validação de entrada, bloqueio por regime, ausência que não vira zero, conferência da soma das áreas, hashes divergentes, simplificação geométrica, idempotência da emissão e transições de rótulos.
- Cálculos críticos (totais, somas e divergências) foram conferidos por duas implementações independentes.
- Toda falha de integridade interrompe o processamento, em vez de ser reparada silenciosamente.
- O pipeline de produção usa apenas a biblioteca padrão do Python. O pandas foi usado somente na análise exploratória.

## 6. Previsão de roubo de rua

**Problema.** O alvo é o número de roubos de rua na capital, com horizonte de dois meses (t+2). O dado de um mês só é publicado no mês seguinte: com dados até novembro, disponíveis em dezembro, prevê-se janeiro, um mês que ainda não começou. Se o dado atrasar, a previsão é cancelada, e o horizonte nunca é encurtado.

**Protocolo.** Validação com origem móvel, 70 meses-alvo de desenvolvimento (janeiro de 2018 a outubro de 2023), reserva de 24 meses (2024 e 2025) mantida fechada até a escolha final, MAE como métrica principal e o sazonal ingênuo como referência fixa. Os detalhes estão na [seção 5.10](#510-modelagem-preditiva).

**Seleção no desenvolvimento.**

| Método | MAE (70 meses) |
|---|---:|
| Último valor | 384,26 |
| Média de 3 meses | 403,13 |
| Média de 12 meses | 501,83 |
| Regressão linear direta | 520,72 |
| Sazonal ingênuo (referência) | 859,11 |

A regressão teve erro menor dentro da amostra, mas piorou 35,5% na validação temporal. O método escolhido foi o mais simples, sem ensemble.

**Avaliação final.** A receita foi congelada, com hashes, e aplicada uma única vez à reserva.

| Método (2024–2025, 24 meses) | MAE | RMSE | Viés | MASE |
|---|---:|---:|---:|---:|
| Último valor (escolhido) | 246,54 | 346,48 | −5,29 | 0,297 |
| Sazonal ingênuo (referência) | 449,54 | 548,13 | −284,29 | 0,541 |

O erro médio ficou em cerca de 8% do volume mensal, 45% menor que o da referência, com 24 de 24 origens válidas. A reserva foi consumida nesta versão e não será reutilizada como teste independente de uma receita alterada.

**Operação prospectiva.** Para que a previsão seja verificável, foi construído um fluxo local auditável:

- **coleta verificada** da fonte oficial;
- **emissão idempotente**, que nunca gera duas previsões para o mesmo mês;
- **observação de rótulos**, que distingue o primeiro valor provisório, o primeiro consolidado e as revisões posteriores;
- **pontuação em três relatórios** separados.

A primeira emissão real, em 18/10/2026, previu 2.451 roubos de rua para novembro de 2026.

## 7. Situação atual

Posição em 04/12/2026.

- A coleta municipal de 03/12/2026 vai até outubro de 2026. Os meses de julho a outubro ainda são provisórios.
- A coleta por área de 04/12/2026 cobre o mesmo período.
- Novembro de 2026 ainda não foi publicado, então a previsão de 2.451 aguarda pontuação.
- Não houve coleta em novembro, por isso não existe previsão oficial para dezembro de 2026. Ela não foi gerada retroativamente.
- A próxima emissão será para janeiro de 2027, se os dados de novembro forem publicados ainda em dezembro.

## 8. Limitações e uso responsável

- **Registro não é ocorrência.** Crimes subnotificados ficam subestimados, e mudanças na disposição ou na facilidade de registrar alteram as séries.
- **O mês e a área são os do registro**, não necessariamente os do fato. Meses em fase 2 podem ser revisados.
- **Taxas por área usam população estimada de 2022** e não medem risco individual. Em áreas de comércio e turismo, elas exageram o risco para quem mora ali.
- **Coincidência não é causa.** As leis e decisões citadas coincidem no tempo com as mudanças observadas; o projeto não estima efeitos causais.
- **Algumas divergências seguem sem explicação oficial**, como as dos totais de roubos e furtos e a composição atual do CVLI.
- **O desempenho retrospectivo da previsão não garante o futuro.** Um único mês pontuado não comprova estabilidade.

## 9. Instalação e uso

Requisitos: Python 3.13 ou superior e [uv](https://docs.astral.sh/uv/). O pipeline usa apenas a biblioteca padrão; o pandas, instalado pelo `uv sync`, é usado somente no script exploratório. A extração dos limites geográficos (`.rar`) usa a libarchive do sistema, já presente na maioria das distribuições Linux, ou o `bsdtar`.

```sh
uv sync --frozen
uv run --no-sync python -B -m unittest discover -s tests -v
```

Resultado em 04/12/2026: 207 testes, 206 aprovados e 1 ignorado (medição de memória específica do Windows). Todos os testes usam dados sintéticos em diretórios temporários.

### Atualizar os dados do painel

```sh
uv run --no-sync python -B -m src.predicao_seguranca_rio --coletar-fonte --dados data   # base municipal
uv run --no-sync python -B -m src.predicao_seguranca_rio.painel                         # painel.json
uv run --no-sync python -B -m src.predicao_seguranca_rio.mapa --coletar                 # bases por área
uv run --no-sync python -B -m src.predicao_seguranca_rio.mapa                           # mapa.json
```

Cada etapa usa a coleta íntegra mais recente e confere os hashes antes de processar. Se a soma das áreas não coincidir com o total municipal, o mapa não é gerado. A geração do `painel.json` também grava no `index.html` uma versão (`?v=<hash>`) do CSS e do JavaScript, para que os navegadores não usem cópias antigas guardadas em cache depois de uma atualização.

### Visualizar e hospedar

O painel precisa ser servido por HTTP, porque o navegador bloqueia `fetch` em `file://`:

```sh
cd painel && python3 -m http.server 8000   # http://localhost:8000
```

Para publicar, basta copiar a pasta `painel/` para qualquer servidor de arquivos estáticos. Para incorporar a uma página existente:

```html
<iframe src="/painel-rio/" title="Violência registrada no Rio de Janeiro" style="width:100%;height:2400px;border:0"></iframe>
```

### Operação da previsão

| Comando (`uv run --no-sync python -B -m src.predicao_seguranca_rio ...`) | Função |
|---|---|
| `caminho/arquivo.csv --dados DIR [--evidencia arquivo.json]` | Recebe um CSV manualmente, preserva e valida |
| `--coletar-fonte --dados data` | Coleta a fonte oficial por HTTPS |
| `--emitir-coleta ID --dados data` | Emite a previsão t+2 a partir de uma coleta, sem acessar a rede |
| `--consultar-emissao ID --dados data` | Consulta uma emissão sem recalcular |
| `--observar-rotulos ID --corte INSTANTE --dados data` | Classifica os rótulos observados até o corte |
| `--pontuar-novembro ID --corte INSTANTE --dados data` | Pontua a previsão de novembro de 2026 nos três conjuntos |

Cada operação faz uma única coisa e nunca dispara outra automaticamente. Registros corrompidos ou inconclusivos bloqueiam a operação em vez de serem reparados silenciosamente.

A reprodução exata da avaliação histórica depende do snapshot de 16/10/2026 e dos contratos locais em `sdd/`, que não são versionados. Um download atualizado não reproduz os números, porque o ISP revisa meses antigos.

## 10. Estrutura do repositório

```text
painel/                      Painel estático (index.html, estilo.css, app.js, dados/)
src/predicao_seguranca_rio/  Coleta, emissão, rótulos, pontuação, painel.py e mapa.py
scripts/                     Avaliações retrospectivas, benchmark e exportação de resultados
resultados/                  Resultados congelados da previsão
tests/                       Testes com dados sintéticos
docs/                        Imagens do README
data/raw/, data/local/       Snapshots e registros operacionais locais (fora do Git)
sdd/, SPEC.md                Especificações e evidências locais (fora do Git)
```

## 11. Fonte, créditos e correções

Dados: [Instituto de Segurança Pública do Rio de Janeiro (ISP)](https://www.ispdados.rj.gov.br/), publicados como dados abertos. Este é um projeto independente de portfólio, sem vínculo com o ISP ou com o Governo do Estado. Os valores da fonte são reproduzidos sem correção. Interpretações e eventuais erros de tratamento são do autor.

Correções e sugestões podem ser enviadas como [issue no repositório](https://github.com/ricardofrugoni/predicao-seguranca-rio/issues).

## 12. Licença

O projeto usa duas licenças, uma para cada tipo de conteúdo:

| Conteúdo | Licença | Arquivo |
|---|---|---|
| Código-fonte (`src/`, `scripts/`, `tests/` e o código do painel) | MIT | [`LICENSE`](LICENSE) |
| Textos, análises, imagens e dados derivados (`painel/dados/`, `resultados/`, `docs/`, README) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.pt-br) | [`LICENSE-CONTEUDO`](LICENSE-CONTEUDO) |

Ambas permitem reutilizar, adaptar e redistribuir o material, inclusive para fins comerciais, desde que o autor seja citado.

Os dados originais do ISP-RJ não são cobertos por essas licenças. Eles seguem os termos de uso do instituto e devem ser citados como fonte.
