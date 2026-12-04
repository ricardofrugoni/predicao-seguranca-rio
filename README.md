# Violência registrada no Rio de Janeiro

Painel público e pipeline de dados que organizam os registros oficiais de segurança pública da cidade do Rio de Janeiro, publicados pelo Instituto de Segurança Pública (ISP-RJ), para acompanhamento comunitário. O projeto mostra o que aumentou, o que diminuiu e onde os registros se concentram na cidade. Também indica quais comparações não podem ser feitas. Por fim, avalia, com validação temporal, uma previsão de roubos de rua com dois meses de antecedência.

![Painel: resumo dos últimos 12 meses e variação por indicador](docs/painel.png)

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

![Mapa por área: roubo de rua nos últimos 12 meses, com o detalhe da 12ª DP (Copacabana e Leme)](docs/mapa.png)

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

O projeto seguiu um processo de especificação antes do código. Cada etapa teve objetivo, critério de conclusão e condição de parada registrados antes da execução. Nenhuma decisão foi tomada olhando o resultado que ela favoreceria.

### 5.1 Preservação dos dados brutos

Cada arquivo baixado é guardado como snapshot imutável, identificado pelo SHA-256 dos bytes, e nunca é editado ou sobrescrito.

- A base municipal é coletada por HTTPS, com TLS verificado, sem redirecionamento e com limites de tempo e tamanho.
- As bases por área ficam em `data/raw/areas/<instante>/`, com um manifesto de hashes conferido a cada leitura.

### 5.2 Auditoria das regras dos dados

Antes de qualquer análise, os 55 indicadores da base municipal foram mapeados contra o dicionário oficial e as notas metodológicas do ISP.

- **Identidades confirmadas.** Roubo de rua é exatamente a soma de roubo a transeunte, de celular e em coletivo nas 13.984 linhas.
- **Divergências preservadas.** Em 739 registros, sobretudo de 2014 a 2018, os totais publicados de roubos e furtos não coincidem com a soma das categorias. Os valores oficiais foram mantidos, sem correção automática.
- **Mudanças de definição catalogadas:**
  - feminicídio separado de homicídio em outubro de 2024;
  - nova titulação em homicídio doloso desde novembro de 2025;
  - lesão seguida de morte incluída na morte por intervenção desde fevereiro de 2020.
- **Sem índice agregado.** Indicadores com trajetórias, unidades e definições diferentes não devem ser somados, por isso o projeto não cria um "índice de criminalidade".

### 5.3 Tratamento para o painel

O módulo [`painel.py`](src/predicao_seguranca_rio/painel.py) aplica as regras da auditoria e recusa a entrada quando uma delas falha:

- **Validação:**
  - uma linha por mês, sem meses faltantes;
  - contagens inteiras não negativas;
  - fase 2 (provisória) ou 3 (consolidada);
  - identidade do roubo de rua;
  - hash do snapshot igual ao registrado na coleta.
- **Preservação:** valores publicados são mantidos, e ausência nunca vira zero (o feminicídio antes de outubro de 2024 fica vazio, não zerado).
- **Comparações:**
  - são bloqueadas quando atravessam uma mudança de definição ou quando falta cobertura;
  - variações dentro de ±5% são classificadas como "estáveis". É uma convenção de leitura declarada, não um teste estatístico;
  - totais abaixo de 100 casos recebem o aviso "poucos casos".

### 5.4 Mapa por área

O módulo [`mapa.py`](src/predicao_seguranca_rio/mapa.py) monta o mapa em quatro passos.

1. **Consistência.** Para cada um dos 26 indicadores e cada um dos 24 meses, a soma das 41 áreas precisa reproduzir exatamente o total municipal. Na coleta de 04/12/2026 essa conferência fecha sem nenhuma diferença.
2. **Mesmas regras do painel.** Ele aplica os marcos de definição, mantém as ausências como ausências e marca os casos com poucos registros.
3. **Taxas.** Usam a população estimada pelo ISP para cada área (referência: julho de 2022). Não são calculadas para áreas com menos de 20 mil moradores, como o trecho do Centro coberto pela 1ª DP, onde circula muito mais gente do que mora.
4. **Geometria.** Os limites são lidos diretamente do shapefile, projetados e simplificados (Douglas-Peucker) em Python puro, sem dependências geoespaciais. O resultado ocupa cerca de 220 KB.

## 6. Previsão de roubo de rua

**Problema.** O alvo é o número de roubos de rua na capital, com horizonte de dois meses (t+2). O dado de um mês só é publicado no mês seguinte: com dados até novembro, disponíveis em dezembro, prevê-se janeiro, um mês que ainda não começou. Se o dado atrasar, a previsão é cancelada, e o horizonte nunca é encurtado.

**Protocolo.** O protocolo foi definido antes de qualquer modelo:

- origens móveis mensais, usando apenas o histórico disponível em cada origem;
- desenvolvimento com 70 meses-alvo (janeiro de 2018 a outubro de 2023);
- reserva de 24 meses (2024 e 2025), mantida fechada até a escolha final;
- erro médio absoluto (MAE) como métrica principal;
- referência fixa: o mesmo mês do ano anterior (sazonal ingênuo).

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

Requisitos: Python 3.13 ou superior e [uv](https://docs.astral.sh/uv/). O código usa apenas a biblioteca padrão. A extração dos limites geográficos (`.rar`) usa a libarchive do sistema, já presente na maioria das distribuições Linux, ou o `bsdtar`.

```sh
uv sync --frozen
uv run --no-sync python -B -m unittest discover -s tests -v
```

Resultado em 04/12/2026: 206 testes, 205 aprovados e 1 ignorado (medição de memória específica do Windows). Todos os testes usam dados sintéticos em diretórios temporários.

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
