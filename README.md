# Violência registrada no Rio de Janeiro: dados, alertas e previsão

Projeto independente que transforma os dados oficiais de segurança pública do Instituto de Segurança Pública do Rio de Janeiro (ISP) em um **painel de alerta interativo** para a cidade do Rio. Ele mostra o que está aumentando, o que está diminuindo e o que ainda não pode ser comparado, e testa, com validação temporal rigorosa, se é possível antecipar o volume de roubos de rua com dois meses de antecedência.

![Topo do painel: resumo dos últimos 12 meses e variação por indicador](docs/painel.png)

- **Painel:** pasta [`painel/`](painel/), um site estático sem dependências que pode ser hospedado em qualquer servidor.
- **Dados do painel:** [`painel/dados/painel.json`](painel/dados/painel.json), gerado a partir do CSV oficial do ISP.
- **Resultados da previsão:** [`resultados/avaliacao_t2_v1.json`](resultados/avaliacao_t2_v1.json), com cada previsão retrospectiva e as métricas congeladas.

## Por que este projeto existe

Os dados de segurança do Rio são abertos, mas chegam em uma planilha com 62 colunas, 92 municípios e mais de uma década de meses. As definições mudam com o tempo, os meses recentes são provisórios e alguns totais não fecham com a soma das partes. Na prática, isso afasta quem mais precisa da informação: moradores, associações de bairro, conselhos comunitários de segurança, jornalistas e gestores locais.

O painel funciona como um **alerta comunitário**:

- **Sinaliza aumentos.** Compara os últimos 12 meses com os 12 anteriores e destaca as categorias que subiram, como roubo a comércio (+27%), furto a transeunte (+12%) e ameaça (+11%) no recorte nov/2025–out/2026.
- **Mostra tendências de longo prazo,** desde 2014, com leitura mensal ou em soma móvel de 12 meses, que elimina o efeito das estações do ano.
- **Avisa o que não pode ser comparado.** Quando o ISP muda a definição de um indicador, como a separação do feminicídio em out/2024, o painel não calcula uma variação enganosa.
- **Antecipa** o volume de roubos de rua com dois meses de antecedência, um prazo útil para planejar policiamento, iluminação ou campanhas.

Um aumento sustentado é um **ponto de partida** para cobrar explicações, planejar prevenção e acompanhar políticas públicas. Não é prova de causa nem medida de risco individual. As limitações aparecem no próprio painel e na seção [Limitações e uso responsável](#limitações-e-uso-responsável).

## O painel

| Seção | O que mostra |
|---|---|
| Últimos 12 meses | Resumo em uma frase e seis indicadores-chave com total, variação e tendência dos últimos 36 meses |
| O que subiu e o que caiu | Variação de cada indicador comparável (hoje, 24 de 26), ordenada, com filtro por grupo; indicadores bloqueados são listados com o motivo |
| Explore um indicador | Série mensal ou soma de 12 meses, períodos de 2014, 5 anos ou 24 meses, marcos de mudança de definição, meses provisórios tracejados, totais anuais e tabela de dados |
| Previsão de roubo de rua | Previsão oficial vigente, último dado publicado, próxima emissão e desempenho histórico do método |
| Como ler este painel | Finalidade comunitária e o que os números não dizem |

Decisões de interface:

- Tooltips em todos os gráficos.
- Navegação por teclado nos gráficos de linha (setas, Home e End).
- Tema claro e escuro.
- Paleta validada para daltonismo.
- Tabelas como alternativa aos gráficos.
- Layout responsivo para celular.

### Hospedar no seu site

O painel é composto apenas por arquivos estáticos (`index.html`, `estilo.css`, `app.js` e `dados/painel.json`). Basta copiar a pasta `painel/` para o servidor, por exemplo em `https://seusite/painel-rio/`. Para incorporar em uma página existente:

```html
<iframe src="/painel-rio/" title="Violência registrada no Rio de Janeiro" style="width:100%;height:2400px;border:0"></iframe>
```

Para visualizar localmente, o arquivo precisa ser servido por HTTP, porque o navegador bloqueia `fetch` em `file://`:

```sh
cd painel && python3 -m http.server 8000   # abrir http://localhost:8000
```

### Atualizar os dados

O ISP publica os dados com cerca de dois meses de defasagem. Para atualizar:

```sh
uv run --no-sync python -B -m src.predicao_seguranca_rio --coletar-fonte --dados data   # 1. coleta HTTPS verificada
uv run --no-sync python -B -m src.predicao_seguranca_rio.painel                         # 2. regenera painel/dados/painel.json
```

O passo 2 usa sempre a coleta real íntegra mais recente e confere o SHA-256 do arquivo antes de processá-lo. Depois é só publicar a pasta `painel/` novamente.

## Como o projeto foi feito, passo a passo

O projeto seguiu um processo de especificação antes do código: cada etapa teve objetivo, critério de conclusão e condição de parada registrados antes de executar, e nenhuma decisão foi tomada olhando o resultado que ela favoreceria. Esse registro está em `SPEC.md` e `sdd/`, mantidos localmente.

### 1. Fonte e preservação dos dados brutos

- **Fonte:** CSV municipal mensal oficial do ISP ([BaseMunicipioMensal.csv](https://www.ispdados.rj.gov.br/Arquivos/BaseMunicipioMensal.csv)), com 55 indicadores para os 92 municípios do estado desde jan/2014.
- **Preservação:** cada arquivo baixado vira um snapshot imutável, identificado pelo SHA-256 dos bytes. Os dados brutos nunca são editados ou sobrescritos.

### 2. Auditoria das regras dos dados

Antes de qualquer análise, os 55 indicadores foram mapeados contra o dicionário oficial e as notas metodológicas do ISP.

- **Identidades confirmadas:** roubo de rua é exatamente a soma de roubo a transeunte, de celular e em coletivo, em todas as 13.984 linhas. Letalidade violenta segue a composição documentada em cada período.
- **Divergências preservadas:** em 739 registros, sobretudo de 2014–2018, os totais publicados de roubos e furtos não batem com a soma das categorias. Em 707 deles, as diferenças se anulam entre os dois totais. A divergência foi reproduzida com duas leituras independentes. Os valores oficiais foram mantidos, sem "correção" automática.
- **Mudanças de definição catalogadas:**
  - feminicídio separado de homicídio em out/2024;
  - nova titulação em homicídio doloso desde nov/2025;
  - lesão seguida de morte por intervenção desde fev/2020;
  - códigos de bicicleta criados em jun/2015.
- **Esclarecimento com o ISP:** um pedido foi redigido e enviado pelo canal oficial, mas o formulário exigiu verificação humana e o envio não foi confirmado.

### 3. Análise exploratória temporal

Totais anuais, comparações de períodos equivalentes, sazonalidade normalizada por dias do mês e meses extremos dos 55 indicadores. Os 1.430 totais anuais foram conferidos por uma implementação independente. Conclusão principal: **não existe um "índice de criminalidade" legítimo**. As séries têm trajetórias, unidades e definições diferentes e não devem ser somadas.

### 4. Definição do problema de previsão

- **Alvo:** roubo de rua na capital. A série é longa (desde 2014), tem identidade de composição verificada e relevância cotidiana.
- **Horizonte de dois meses (t+2):** o dado de um mês só é publicado no mês seguinte. Com dados até novembro, disponíveis em dezembro, prevê-se janeiro, um mês que ainda não começou. Se o dado atrasar, a previsão é cancelada, e o horizonte nunca é encurtado para parecer melhor.

### 5. Protocolo de validação, definido antes de qualquer modelo

- **Origens móveis mensais:** cada previsão usa apenas o histórico disponível até aquele momento, sem vazamento de informação futura.
- **Divisão:** desenvolvimento com 70 meses-alvo (jan/2018–out/2023); reserva de 24 meses (2024–2025), mantida fechada até a escolha final.
- **Métricas:** MAE (erro médio absoluto) como métrica principal; RMSE, viés e MASE como auxiliares. Referência fixa: repetir o mesmo mês do ano anterior (sazonal ingênuo).
- **Regras fixadas antes dos resultados:** critérios de desempate e limiar de promoção de um novo modelo.

### 6. Baselines e um modelo candidato

Quatro métodos simples (último valor, sazonal ingênuo, média de 3 e de 12 meses) e uma regressão linear direta foram avaliados somente no desenvolvimento.

| Método (desenvolvimento, 70 meses) | MAE |
|---|---:|
| **Último valor** | **384,26** |
| Média de 3 meses | 403,13 |
| Média de 12 meses | 501,83 |
| Regressão linear direta | 520,72 |
| Sazonal ingênuo (referência) | 859,11 |

A regressão teve erro de ajuste menor dentro da amostra, mas **piorou 35,5% na validação temporal**. É uma ilustração concreta de que erro de treino não mede capacidade de prever. O método escolhido foi o mais simples, sem ensemble.

### 7. Avaliação final na reserva

A receita foi congelada (com hashes) e só então aplicada uma única vez aos 24 meses reservados:

| Método (2024–2025, 24 meses) | MAE | RMSE | Viés | MASE |
|---|---:|---:|---:|---:|
| **Último valor (escolhido)** | **246,54** | 346,48 | −5,29 | 0,297 |
| Sazonal ingênuo (referência) | 449,54 | 548,13 | −284,29 | 0,541 |

- **Resultado:** o erro médio ficou em cerca de 8% do volume mensal, com redução de 45% frente à referência; 24 de 24 origens válidas e nenhuma falha. O MAE foi 183,00 em 2024 e 310,08 em 2025.
- **Ressalvas:**
  - a reserva foi consumida nesta versão e não será reutilizada como teste independente de uma receita alterada;
  - a análise exploratória já havia examinado esse período, então ele não era totalmente intocado;
  - a avaliação usa um snapshot revisado, não as versões disponíveis em cada data.

### 8. Operação prospectiva local

Para que a previsão seja verificável, e não apenas retrospectiva, foi construído um fluxo local auditável, testado com dados sintéticos antes de tocar dados reais:

- **Coleta HTTPS** do endereço oficial fixado:
  - TLS verificado;
  - sem proxy nem redirecionamento;
  - limites de tempo e tamanho;
  - registro do horário em que a fonte foi observada.
- **Emissão idempotente:** a mesma previsão nunca é emitida duas vezes, e revisões do CSV não geram previsões "oficiais" novas.
- **Observação de rótulos:** distingue o primeiro valor provisório (fase 2), o primeiro consolidado (fase 3) e as revisões posteriores.
- **Pontuação** em três relatórios separados (provisório, principal e revisado), com identidades determinísticas e bloqueio diante de qualquer corrupção.

Em 18/10/2026 foi feita a primeira emissão real: **2.451 roubos de rua previstos para novembro/2026**, a partir de setembro/2026. A previsão está congelada e aguarda o dado oficial.

### 9. Tratamento dos dados para o painel

O módulo [`painel.py`](src/predicao_seguranca_rio/painel.py) aplica ao painel as regras da auditoria.

**Validação:**

- uma linha por mês, sem meses faltantes;
- contagens inteiras não negativas;
- fase 2 ou 3;
- identidade do roubo de rua;
- hash do snapshot igual ao da coleta.

**Preservação:**

- valores publicados mantidos;
- ausência nunca vira zero (por exemplo, feminicídio antes de out/2024);
- totais oficiais mantidos mesmo quando divergem das partes.

**Comparações:**

- últimos 12 meses contra os 12 anteriores, mês contra o mesmo mês do ano anterior e acumulado do ano contra o mesmo recorte do ano anterior;
- bloqueadas quando atravessam uma mudança de definição ou quando falta cobertura;
- variações dentro de ±5% são classificadas como "estáveis". O limiar é uma convenção de leitura declarada, não um teste estatístico;
- totais abaixo de 100 casos recebem o aviso "poucos casos", porque o percentual oscila muito.

**Recorte:** apenas a capital. Sem dados de população, comparar contagens entre municípios seria enganoso.

**Previsão:** os resultados congelados são copiados sem recálculo por [`exportar_resultados.py`](scripts/exportar_resultados.py), que confere o MAE registrado antes de exportar.

### 10. Painel estático

HTML, CSS e JavaScript puros, sem bibliotecas: um arquivo JSON de cerca de 80 KB e gráficos SVG desenhados à mão. A escolha prioriza hospedagem em qualquer site, carregamento rápido e ausência de dependências a manter.

## Situação atual (03/12/2026)

- A coleta de 03/12/2026 trouxe dados até **outubro/2026**. Julho a outubro ainda estão em fase 2 (provisórios).
- Novembro/2026 ainda não foi publicado, então a previsão de 2.451 para novembro **aguarda pontuação**.
- Não houve coleta em novembro/2026: **não existe previsão oficial para dezembro/2026**. Ela não foi gerada retroativamente.
- **Próxima emissão:** janeiro/2027, se os dados de novembro forem publicados ainda em dezembro.

## Limitações e uso responsável

- **Registro não é ocorrência.** Crimes subnotificados, como estupro e furtos, ficam subestimados, e mudanças na disposição de registrar alteram as séries.
- **O mês é o do registro**, não necessariamente o do fato. Meses em fase 2 podem ser revisados.
- **Sem taxas por habitante:** não há comparação de risco entre municípios nem medida de risco individual.
- **Sem causalidade:** os resultados não explicam por que algo subiu ou caiu e não demonstram, sozinhos, utilidade operacional da previsão.
- **Divergências não explicadas:** as dos totais de roubos e furtos e a composição atual do CVLI continuam sem esclarecimento oficial.
- **Previsão:** o desempenho retrospectivo não garante o futuro. Um único mês pontuado não comprovará estabilidade.

## Como reproduzir

Requisitos: Python 3.13 ou superior e [uv](https://docs.astral.sh/uv/). Na raiz do projeto:

```sh
uv sync --frozen
uv run --no-sync python -B -m unittest discover -s tests -v
```

Resultado em 03/12/2026: 199 testes executados, **198 aprovados** e 1 ignorado, uma medição de memória específica do Windows. Os testes de recepção, coleta, emissão, rótulos, pontuação e painel usam apenas dados sintéticos em diretórios temporários.

- **Painel:** pode ser regenerado a partir de qualquer snapshot com `--csv caminho/BaseMunicipioMensal.csv`.
- **Avaliação histórica:** a reprodução exata depende do snapshot de 16/10/2026 e dos contratos locais em `sdd/`, que não são versionados. **Não substitua a fonte por um download atualizado para tentar reproduzir os números da avaliação:** o ISP revisa meses antigos.

### Comandos da operação local

| Comando (`uv run --no-sync python -B -m src.predicao_seguranca_rio ...`) | Função |
|---|---|
| `caminho/arquivo.csv --dados DIR [--evidencia arquivo.json]` | Recebe um CSV manualmente, preserva e valida |
| `--coletar-fonte --dados data` | Faz uma coleta HTTPS verificada da fonte oficial |
| `--emitir-coleta ID --dados data` | Emite a previsão t+2 a partir de uma coleta, sem acessar a rede |
| `--consultar-emissao ID --dados data` | Consulta uma emissão sem recalcular |
| `--observar-rotulos ID --corte INSTANTE --dados data` | Classifica os rótulos de novembro/2026 observados até o corte |
| `--pontuar-novembro ID --corte INSTANTE --dados data` | Pontua a previsão de novembro/2026 nos três conjuntos |

Cada operação faz uma única coisa e nunca dispara outra automaticamente. Registros corrompidos ou inconclusivos bloqueiam a operação em vez de serem reparados silenciosamente.

## Organização

```text
painel/                      Painel estático (index.html, estilo.css, app.js, dados/painel.json)
src/predicao_seguranca_rio/  Recepção, coleta, emissão, rótulos, pontuação e tratamento do painel
scripts/                     Avaliações retrospectivas, benchmark e exportação de resultados
resultados/                  Resultados congelados da previsão, versionados
tests/                       Testes com dados sintéticos
docs/                        Imagens do README
data/raw/, data/local/       Snapshots e registros operacionais locais (ignorados pelo Git)
sdd/, SPEC.md                Especificações e evidências locais (ignoradas pelo Git)
```

## Fonte e créditos

Dados: [Instituto de Segurança Pública do Rio de Janeiro (ISP)](https://www.ispdados.rj.gov.br/), publicados como dados abertos. Este é um projeto independente de portfólio, sem vínculo com o ISP ou com o Governo do Estado. Os valores da fonte são reproduzidos sem correção; interpretações e eventuais erros de tratamento são do autor.
