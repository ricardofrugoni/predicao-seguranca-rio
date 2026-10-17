from pathlib import Path
from urllib.request import urlretrieve

import pandas as pd


URL = "https://www.ispdados.rj.gov.br/Arquivos/BaseMunicipioMensal.csv"
ARQUIVO = Path("data/raw/BaseMunicipioMensal.csv")


ARQUIVO.parent.mkdir(parents=True, exist_ok=True)

urlretrieve(URL, ARQUIVO)

df = pd.read_csv(
    ARQUIVO,
    sep=";",
    encoding="latin-1",
    low_memory=False,
)

print(df.head())
print()
print(f"Linhas: {len(df)}")
print(f"Colunas: {len(df.columns)}")
print()
print(df.columns.tolist())
print("\nTipos das colunas:")
print(df.dtypes)

print("\nPeríodo:")
print(f"{df['ano'].min()} até {df['ano'].max()}")

print("\nQuantidade de nomes distintos de municípios:")
print(df["fmun"].nunique())

print("\nDuplicatas por município + ano + mês:")
duplicatas = df.duplicated(
    subset=["fmun_cod", "ano", "mes"]
).sum()
print(duplicatas)

print("\nValores da coluna fase:")
print(df["fase"].value_counts(dropna=False))

print("\nValores ausentes:")
ausentes = df.isna().sum()
print(ausentes[ausentes > 0])
print("\nQuantidade de códigos de município:")
print(df["fmun_cod"].nunique())

nomes_por_codigo = df.groupby("fmun_cod")["fmun"].nunique()

print("\nCódigos com mais de um nome:")
print(nomes_por_codigo[nomes_por_codigo > 1])
codigos_multiplos_nomes = nomes_por_codigo[nomes_por_codigo > 1].index

nomes_variantes = (
    df[df["fmun_cod"].isin(codigos_multiplos_nomes)]
    [["fmun_cod", "fmun"]]
    .drop_duplicates()
    .sort_values(["fmun_cod", "fmun"])
)

print("\nVariações de nomes:")
print(nomes_variantes.to_string(index=False))
nomes_corrompidos = df["fmun"].str.contains(r"Ã|Â", regex=True, na=False)

print("\nQuantidade de linhas com nome aparentemente corrompido:")
print(nomes_corrompidos.sum())

print("\nPeríodo em que aparecem nomes corrompidos:")
print(
    df.loc[nomes_corrompidos]
    .groupby(["ano", "mes"])
    .size()
    .to_string()
)
niteroi = df[
    (df["fmun_cod"] == 3303302) &
    (df["ano"] == 2026)
][["ano", "mes", "fmun"]]

print("\nNiterói em 2026:")
print(niteroi.to_string(index=False))
print("\nFase por período:")
print(
    df.groupby(["ano", "mes", "fase"])
    .size()
    .tail(12)
    .to_string()
)
for coluna in ["feminicidio", "tentativa_feminicidio"]:
    dados_disponiveis = df[df[coluna].notna()]

    print(f"\n{coluna}:")
    print(
        dados_disponiveis[
            ["ano", "mes"]
        ]
        .drop_duplicates()
        .sort_values(["ano", "mes"])
        .head()
        .to_string(index=False)
    )
    validos = df[
    df["feminicidio"].notna()
    & df["tentativa_feminicidio"].notna()
]

iguais = (
    validos["feminicidio"]
    == validos["tentativa_feminicidio"]
)

print("\nComparação feminicídio x tentativa de feminicídio:")
print(f"Linhas comparadas: {len(validos)}")
print(f"Valores iguais: {iguais.sum()}")
print(f"Valores diferentes: {(~iguais).sum()}")
feminicidio = validos["feminicidio"]
tentativa = validos["tentativa_feminicidio"]

ambos_zero = ((feminicidio == 0) & (tentativa == 0)).sum()

iguais_positivos = (
    (feminicidio == tentativa)
    & (feminicidio > 0)
).sum()

feminicidio_maior = (feminicidio > tentativa).sum()
tentativa_maior = (tentativa > feminicidio).sum()

print("\nDetalhamento da comparação:")
print(f"Ambos zero: {ambos_zero}")
print(f"Iguais e maiores que zero: {iguais_positivos}")
print(f"Feminicídio maior: {feminicidio_maior}")
print(f"Tentativa maior: {tentativa_maior}")
diferentes = validos[
    validos["feminicidio"] != validos["tentativa_feminicidio"]
]

print("\nExemplos de valores diferentes:")
print(
    diferentes[
        [
            "fmun_cod",
            "fmun",
            "ano",
            "mes",
            "feminicidio",
            "tentativa_feminicidio",
        ]
    ]
    .head(20)
    .to_string(index=False)
)
colunas_metadata = [
    "fmun_cod",
    "fmun",
    "ano",
    "mes",
    "mes_ano",
    "regiao",
    "fase",
]

indicadores = [
    coluna
    for coluna in df.columns
    if coluna not in colunas_metadata
]

print("\nQuantidade de indicadores:")
print(len(indicadores))

print("\nIndicadores:")
for indicador in indicadores:
    print(indicador)
roubo_rua_calculado = (
    df["roubo_transeunte"]
    + df["roubo_celular"]
    + df["roubo_em_coletivo"]
)

print("\nValidação de roubo_rua:")
print((df["roubo_rua"] == roubo_rua_calculado).value_counts())


apreensao_drogas_calculada = (
    df["posse_drogas"]
    + df["trafico_drogas"]
    + df["apreensao_drogas_sem_autor"]
)

print("\nValidação de apreensao_drogas:")
print(
    (df["apreensao_drogas"] == apreensao_drogas_calculada)
    .value_counts()
)
diferenca_drogas = (
    apreensao_drogas_calculada
    - df["apreensao_drogas"]
)

print("\nDiferença nas apreensões de drogas:")
print(f"Soma maior que total: {(diferenca_drogas > 0).sum()}")
print(f"Soma igual ao total: {(diferenca_drogas == 0).sum()}")
print(f"Soma menor que total: {(diferenca_drogas < 0).sum()}")
print(f"Maior diferença encontrada: {diferenca_drogas.max()}")
letalidade_calculada = (
    df["hom_doloso"]
    + df["latrocinio"]
    + df["lesao_corp_morte"]
    + df["hom_por_interv_policial"]
)

print("\nValidação de letalidade_violenta:")
print(
    (df["letalidade_violenta"] == letalidade_calculada)
    .value_counts()
)
divergencias_letalidade = df[
    df["letalidade_violenta"] != letalidade_calculada
].copy()

divergencias_letalidade["letalidade_calculada"] = (
    letalidade_calculada[divergencias_letalidade.index]
)

divergencias_letalidade["diferenca"] = (
    divergencias_letalidade["letalidade_violenta"]
    - divergencias_letalidade["letalidade_calculada"]
)

print("\nDivergências de letalidade por período:")
print(
    divergencias_letalidade
    .groupby(["ano", "mes"])
    .size()
    .to_string()
)

print("\nValores das diferenças:")
print(
    divergencias_letalidade["diferenca"]
    .value_counts()
    .sort_index()
)
divergencias_letalidade["feminicidio"] = df.loc[
    divergencias_letalidade.index,
    "feminicidio"
]

print("\nDiferença da letalidade é igual ao feminicídio?")
print(
    (
        divergencias_letalidade["diferenca"]
        == divergencias_letalidade["feminicidio"]
    ).value_counts()
)
cvli_calculado = (
    df["hom_doloso"]
    + df["latrocinio"]
    + df["lesao_corp_morte"]
)

print("\nValidação inicial de CVLI:")
print(
    (df["cvli"] == cvli_calculado)
    .value_counts()
)
periodo_novo = df[
    (df["ano"] > 2024)
    | ((df["ano"] == 2024) & (df["mes"] >= 10))
].copy()

cvli_metodologia_atual = (
    periodo_novo["hom_doloso"]
    + periodo_novo["feminicidio"]
    + periodo_novo["latrocinio"]
    + periodo_novo["lesao_corp_morte"]
)

diferenca_cvli = (
    cvli_metodologia_atual
    - periodo_novo["cvli"]
)

print("\nCVLI após outubro/2024:")
print(f"Igual à fórmula atual: {(diferenca_cvli == 0).sum()}")
print(f"Diferente: {(diferenca_cvli != 0).sum()}")

print("\nDiferença é exatamente feminicídio?")
print(
    (
        diferenca_cvli
        == periodo_novo["feminicidio"]
    ).value_counts()
)