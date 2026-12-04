"""Tratamento dos dados do ISP para o painel público da capital.

Lê um snapshot municipal preservado, valida a estrutura e gera um único JSON
consumido pelo painel estático. Regras herdadas da auditoria dos dados:

- valores publicados não são corrigidos; ausência nunca vira zero;
- indicadores não são somados entre si nem viram um "índice de criminalidade";
- comparações que atravessam mudanças de definição conhecidas são bloqueadas;
- meses em fase 2 são provisórios e aparecem marcados;
- contagens sem população não comparam risco entre municípios: o painel é da capital.

Somente biblioteca padrão. Uso, na raiz do projeto:

    uv run --no-sync python -B -m src.predicao_seguranca_rio.painel
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

MUNICIPIO = '3304557'
URL_FONTE = 'https://www.ispdados.rj.gov.br/Arquivos/BaseMunicipioMensal.csv'
PAGINA_FONTE = 'https://www.ispdados.rj.gov.br/'
LIMIAR_ESTAVEL_PCT = 5.0
# Abaixo disso, poucas ocorrências movem muito o percentual: o painel avisa o leitor.
CONTAGEM_BAIXA = 100
RAIZ = Path(__file__).resolve().parents[2]

# Mudanças de definição documentadas pelo ISP (mês em que o novo regime começa).
# Mesma tabela usada na análise exploratória; comparações não atravessam esses marcos.
MARCOS = {
    'hom_doloso': ('2024-10', '2025-11'),
    'tentat_hom': ('2024-10',),
    'feminicidio': ('2024-10',),
    'tentativa_feminicidio': ('2024-10',),
    'letalidade_violenta': ('2024-10', '2025-11'),
    'hom_por_interv_policial': ('2020-02',),
}
DESCRICAO_MARCOS = {
    '2024-10': 'Feminicídio passa a ser contado separadamente de homicídio (e tentativas, de tentativas).',
    '2025-11': 'Nova titulação incluída em homicídio doloso; afeta também a letalidade violenta.',
    '2020-02': 'Lesão corporal seguida de morte por intervenção passa a integrar o indicador.',
}

GRUPOS = (
    ('vida', 'Vida e integridade'),
    ('rua', 'Roubos'),
    ('furto', 'Furtos'),
    ('outros', 'Outros registros'),
)

# (coluna, nome, unidade, grupo, nota para leitura)
INDICADORES = (
    ('letalidade_violenta', 'Letalidade violenta', 'vítimas', 'vida',
     'Soma de homicídio doloso, lesão seguida de morte, latrocínio e mortes por intervenção de agente do Estado.'),
    ('hom_doloso', 'Homicídio doloso', 'vítimas', 'vida',
     'Desde out/2024 não inclui feminicídio, que passou a ter indicador próprio.'),
    ('hom_por_interv_policial', 'Mortes por intervenção de agente do Estado', 'vítimas', 'vida', ''),
    ('latrocinio', 'Latrocínio (roubo seguido de morte)', 'vítimas', 'vida', ''),
    ('feminicidio', 'Feminicídio', 'vítimas', 'vida',
     'Série publicada separadamente apenas desde out/2024; meses anteriores não existem e não são zero.'),
    ('tentat_hom', 'Tentativa de homicídio', 'vítimas', 'vida', ''),
    ('tentativa_feminicidio', 'Tentativa de feminicídio', 'vítimas', 'vida',
     'Série publicada separadamente apenas desde out/2024.'),
    ('estupro', 'Estupro', 'vítimas', 'vida', 'Crime com alta subnotificação: o registro mede denúncias, não a ocorrência total.'),
    ('lesao_corp_dolosa', 'Lesão corporal dolosa', 'vítimas', 'vida',
     'Inclui casos de violência doméstica, mas não se limita a eles.'),
    ('ameaca', 'Ameaça', 'vítimas', 'vida', ''),
    ('pessoas_desaparecidas', 'Pessoas desaparecidas', 'pessoas', 'vida', ''),
    ('hom_culposo', 'Mortes no trânsito (homicídio culposo)', 'vítimas', 'vida', ''),
    ('roubo_rua', 'Roubo de rua', 'registros', 'rua',
     'Soma de roubo a transeunte, de celular e em transporte coletivo. É o indicador com previsão.'),
    ('roubo_transeunte', 'Roubo a transeunte', 'registros', 'rua', 'Parcela do roubo de rua.'),
    ('roubo_celular', 'Roubo de celular', 'registros', 'rua', 'Parcela do roubo de rua.'),
    ('roubo_em_coletivo', 'Roubo em transporte coletivo', 'registros', 'rua', 'Parcela do roubo de rua.'),
    ('roubo_veiculo', 'Roubo de veículo', 'registros', 'rua', ''),
    ('roubo_carga', 'Roubo de carga', 'registros', 'rua', ''),
    ('roubo_comercio', 'Roubo a comércio', 'registros', 'rua', ''),
    ('roubo_residencia', 'Roubo a residência', 'registros', 'rua', ''),
    ('total_roubos', 'Total de roubos', 'registros', 'rua',
     'Total publicado pelo ISP. Em alguns meses antigos difere da soma das categorias; o valor publicado é mantido.'),
    ('furto_celular', 'Furto de celular', 'registros', 'furto', ''),
    ('furto_transeunte', 'Furto a transeunte', 'registros', 'furto', ''),
    ('furto_veiculos', 'Furto de veículo', 'registros', 'furto', ''),
    ('total_furtos', 'Total de furtos', 'registros', 'furto',
     'Total publicado pelo ISP. Em alguns meses antigos difere da soma das categorias; o valor publicado é mantido.'),
    ('estelionato', 'Estelionato (golpes)', 'registros', 'outros', ''),
)
DESTAQUES = ('letalidade_violenta', 'roubo_rua', 'roubo_veiculo', 'total_furtos', 'estupro', 'estelionato')


class ErroPainel(ValueError):
    """Entrada inválida para o painel; nada é gravado."""


def deslocar(mes: str, passos: int) -> str:
    ano, m = map(int, mes.split('-'))
    total = ano*12 + (m-1) + passos
    return f'{total//12:04d}-{total % 12 + 1:02d}'


NOMES_MESES = ('jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez')


def rotulo_mes(mes: str) -> str:
    return f'{NOMES_MESES[int(mes[5:]) - 1]}/{mes[:4]}'


def regime(coluna: str, mes: str) -> int:
    return sum(mes >= marco for marco in MARCOS.get(coluna, ()))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for bloco in iter(lambda: stream.read(1 << 16), b''):
            digest.update(bloco)
    return digest.hexdigest()


def ler_capital(path: Path) -> tuple[list[str], list[dict]]:
    """Lê o CSV oficial (latin-1, ';') e devolve as linhas da capital ordenadas por mês."""
    with path.open(encoding='latin-1', newline='') as stream:
        leitor = csv.DictReader(stream, delimiter=';', strict=True)
        colunas = list(leitor.fieldnames or [])
        faltantes = {'fmun_cod', 'ano', 'mes', 'fase'} | {c for c, *_ in INDICADORES}
        faltantes -= set(colunas)
        if faltantes:
            raise ErroPainel(f'Colunas ausentes no CSV: {sorted(faltantes)}')
        linhas = [l for l in leitor if l['fmun_cod'] == MUNICIPIO]
    if not linhas:
        raise ErroPainel('Capital ausente no CSV.')
    return colunas, linhas


def _inteiro(texto: str, coluna: str, mes: str) -> int | None:
    texto = (texto or '').strip()
    if texto == '':
        return None
    if not texto.isdigit():
        raise ErroPainel(f'{coluna} em {mes} não é inteiro não negativo: {texto!r}')
    return int(texto)


def montar_series(linhas: list[dict]) -> dict:
    """Valida chave, continuidade, fase e identidade de roubo de rua; devolve séries alinhadas."""
    por_mes: dict[str, dict] = {}
    for linha in linhas:
        mes = f'{int(linha["ano"]):04d}-{int(linha["mes"]):02d}'
        if mes in por_mes:
            raise ErroPainel(f'Mês duplicado na capital: {mes}')
        por_mes[mes] = linha
    meses = sorted(por_mes)
    esperado = [deslocar(meses[0], i) for i in range(len(meses))]
    if meses != esperado:
        raise ErroPainel('Série da capital com meses faltantes.')
    fases = []
    for mes in meses:
        fase = _inteiro(por_mes[mes]['fase'], 'fase', mes)
        if fase not in (2, 3):
            raise ErroPainel(f'Fase desconhecida em {mes}: {fase}')
        fases.append(fase)
    series = {c: [_inteiro(por_mes[m][c], c, m) for m in meses] for c, *_ in INDICADORES}
    for i, mes in enumerate(meses):
        partes = [series[c][i] for c in ('roubo_transeunte', 'roubo_celular', 'roubo_em_coletivo')]
        if None not in partes and series['roubo_rua'][i] is not None and sum(partes) != series['roubo_rua'][i]:
            raise ErroPainel(f'Roubo de rua difere da soma das parcelas em {mes}.')
    return dict(meses=meses, fases=fases, series=series)


def _soma(valores: list[int | None]) -> int | None:
    return None if any(v is None for v in valores) else sum(valores)


def _pct(atual: int | None, anterior: int | None) -> float | None:
    if atual is None or anterior is None or anterior == 0:
        return None
    return round(100*(atual/anterior - 1), 1)


def classificar(pct: float | None) -> str | None:
    if pct is None:
        return None
    if pct >= LIMIAR_ESTAVEL_PCT:
        return 'aumento'
    if pct <= -LIMIAR_ESTAVEL_PCT:
        return 'reducao'
    return 'estavel'


def comparar_janelas(coluna: str, meses: list[str], valores: list[int | None], fases: list[int],
                     tamanho: int = 12) -> dict:
    """Últimos `tamanho` meses contra os `tamanho` anteriores, sem atravessar marcos."""
    fim = len(meses)
    if fim < 2*tamanho:
        return dict(estado='bloqueada', motivo='histórico insuficiente.')
    atual_idx = range(fim-tamanho, fim)
    anterior_idx = range(fim-2*tamanho, fim-tamanho)
    janela = dict(atual=[meses[atual_idx[0]], meses[atual_idx[-1]]],
                  anterior=[meses[anterior_idx[0]], meses[anterior_idx[-1]]],
                  meses_provisorios=sum(fases[i] == 2 for i in atual_idx))
    atual = _soma([valores[i] for i in atual_idx])
    anterior = _soma([valores[i] for i in anterior_idx])
    if atual is None or anterior is None:
        return dict(janela, estado='bloqueada', total_atual=atual, total_anterior=anterior,
                    motivo='série sem cobertura completa nas duas janelas.')
    if regime(coluna, meses[anterior_idx[0]]) != regime(coluna, meses[atual_idx[-1]]):
        marco = next(m for m in MARCOS[coluna] if meses[anterior_idx[0]] < m <= meses[atual_idx[-1]])
        return dict(janela, estado='bloqueada', total_atual=atual, total_anterior=anterior, marco=marco,
                    motivo=f'mudança de definição em {rotulo_mes(marco)}.')
    pct = _pct(atual, anterior)
    return dict(janela, estado='comparavel', total_atual=atual, total_anterior=anterior,
                variacao_absoluta=atual-anterior, variacao_pct=pct, classe=classificar(pct),
                contagem_baixa=min(atual, anterior) < CONTAGEM_BAIXA)


def comparar_mes(coluna: str, meses: list[str], valores: list[int | None]) -> dict:
    """Mês mais recente contra o mesmo mês do ano anterior."""
    mes, anterior = meses[-1], deslocar(meses[-1], -12)
    if anterior not in meses:
        return dict(estado='bloqueada', mes=mes, motivo='histórico insuficiente.')
    atual_v, anterior_v = valores[-1], valores[meses.index(anterior)]
    base = dict(mes=mes, mes_anterior=anterior, valor=atual_v, valor_anterior=anterior_v)
    if atual_v is None or anterior_v is None:
        return dict(base, estado='bloqueada', motivo='valor ausente.')
    if regime(coluna, anterior) != regime(coluna, mes):
        return dict(base, estado='bloqueada', motivo='mudança de definição entre os dois meses.')
    return dict(base, estado='comparavel', variacao_pct=_pct(atual_v, anterior_v))


def totais_anuais(coluna: str, meses: list[str], valores: list[int | None]) -> list[dict]:
    anos: dict[int, list[int | None]] = {}
    regimes: dict[int, set[int]] = {}
    for mes, valor in zip(meses, valores):
        ano = int(mes[:4])
        anos.setdefault(ano, []).append(valor)
        if valor is not None:
            regimes.setdefault(ano, set()).add(regime(coluna, mes))
    saida = []
    for ano, vals in sorted(anos.items()):
        observados = [v for v in vals if v is not None]
        if not observados:
            continue
        saida.append(dict(ano=ano, total=sum(observados), meses=len(observados),
                          completo=len(vals) == 12 and len(observados) == 12,
                          mistura_definicoes=len(regimes.get(ano, ())) > 1))
    return saida


def comparar_acumulado_ano(coluna: str, meses: list[str], valores: list[int | None]) -> dict:
    """Janeiro até o último mês do ano corrente contra o mesmo recorte do ano anterior."""
    ultimo = meses[-1]
    ano, mes = int(ultimo[:4]), int(ultimo[5:])
    atual_m = [f'{ano:04d}-{m:02d}' for m in range(1, mes+1)]
    anterior_m = [f'{ano-1:04d}-{m:02d}' for m in range(1, mes+1)]
    if anterior_m[0] not in meses:
        return dict(estado='bloqueada', motivo='histórico insuficiente.')
    atual = _soma([valores[meses.index(m)] for m in atual_m])
    anterior = _soma([valores[meses.index(m)] for m in anterior_m])
    base = dict(recorte=[atual_m[0], atual_m[-1]], recorte_anterior=[anterior_m[0], anterior_m[-1]],
                total_atual=atual, total_anterior=anterior)
    if atual is None or anterior is None:
        return dict(base, estado='bloqueada', motivo='série sem cobertura completa nos dois recortes.')
    if regime(coluna, anterior_m[0]) != regime(coluna, atual_m[-1]):
        return dict(base, estado='bloqueada', motivo='mudança de definição entre os recortes.')
    return dict(base, estado='comparavel', variacao_pct=_pct(atual, anterior))


def secao_previsao(resultados: dict, meses: list[str], fases: list[int], valores: list[int | None]) -> dict:
    """Junta resultados congelados (sem recálculo) ao estado atual dos dados."""
    def observado(mes):
        if mes not in meses:
            return None
        i = meses.index(mes)
        return dict(mes=mes, valor=valores[i], fase=fases[i])

    emissoes = []
    for e in resultados.get('emissoes_reais', []):
        rotulo = observado(e['mes_alvo'])
        emissoes.append(dict(e, origem_no_snapshot_atual=observado(e['origem']), rotulo=rotulo,
                             estado='pontuavel' if rotulo else 'aguardando_rotulo'))
    ultimo = meses[-1]
    return dict(
        configuracao=resultados['configuracao'], horizonte=resultados['horizonte'],
        origens=resultados['origens'], metricas=resultados['metricas'], emissoes=emissoes,
        proxima_emissao=dict(origem=deslocar(ultimo, 1), mes_alvo=deslocar(ultimo, 3),
                             competencia=deslocar(ultimo, 2)))


def localizar_coleta_recente(dados: Path) -> dict:
    """Escolhe a coleta real íntegra mais recente registrada em data/local/execucoes."""
    candidatas = []
    for arquivo in (dados/'local/execucoes').glob('coleta_*/coleta.json'):
        coleta = json.loads(arquivo.read_text(encoding='utf-8'))
        if coleta.get('ambiente') == 'real' and coleta.get('corpo_completo') and coleta.get('hash_conferido'):
            candidatas.append(coleta)
    if not candidatas:
        raise ErroPainel('Nenhuma coleta real íntegra encontrada; informe --csv.')
    coleta = max(candidatas, key=lambda c: c['corpo_concluido_utc'])
    snapshot = dados/'raw/snapshots'/coleta['corpo_sha256']/'BaseMunicipioMensal.csv'
    return dict(csv=snapshot, sha256=coleta['corpo_sha256'], coletado_em=coleta['corpo_concluido_utc'],
                coleta_id=coleta['coleta_id'])


def gerar_painel(csv_path: Path, resultados: dict, *, sha256_esperado: str | None = None,
                 coletado_em: str | None = None, gerado_em: datetime | None = None) -> dict:
    digest = sha256(csv_path)
    if sha256_esperado and digest != sha256_esperado:
        raise ErroPainel('Hash do snapshot não confere com o registro da coleta.')
    _, linhas = ler_capital(csv_path)
    base = montar_series(linhas)
    meses, fases, series = base['meses'], base['fases'], base['series']
    indicadores = []
    for coluna, nome, unidade, grupo, nota in INDICADORES:
        valores = series[coluna]
        inicio = next(i for i, v in enumerate(valores) if v is not None)
        indicadores.append(dict(
            id=coluna, nome=nome, unidade=unidade, grupo=grupo, nota=nota,
            inicio=meses[inicio], destaque=coluna in DESTAQUES,
            marcos=[dict(mes=m, descricao=DESCRICAO_MARCOS[m]) for m in MARCOS.get(coluna, ())],
            doze_meses=comparar_janelas(coluna, meses, valores, fases),
            ultimo_mes=comparar_mes(coluna, meses, valores),
            acumulado_ano=comparar_acumulado_ano(coluna, meses, valores),
            anuais=totais_anuais(coluna, meses, valores)))
    meses_provisorios = [m for m, f in zip(meses, fases) if f == 2]
    return dict(
        schema_version='1.0',
        gerado_em=(gerado_em or datetime.now(timezone.utc)).isoformat(timespec='seconds'),
        fonte=dict(nome='Instituto de Segurança Pública do Rio de Janeiro (ISP)', url=URL_FONTE,
                   pagina=PAGINA_FONTE, snapshot_sha256=digest, coletado_em=coletado_em),
        recorte=dict(municipio=MUNICIPIO, nome='Rio de Janeiro (capital)',
                     inicio=meses[0], fim=meses[-1], meses_provisorios=meses_provisorios),
        regras=dict(limiar_estavel_pct=LIMIAR_ESTAVEL_PCT, contagem_baixa=CONTAGEM_BAIXA),
        grupos=[dict(id=g, nome=n) for g, n in GRUPOS],
        meses=meses, fases=fases, series=series, indicadores=indicadores,
        previsao=secao_previsao(resultados, meses, fases, series['roubo_rua']))


def versionar_arquivos(pasta: Path, nomes: tuple[str, ...] = ('estilo.css', 'app.js')) -> str:
    """Grava no index.html um ?v=<hash> do CSS e do JS, para o navegador não usar cópias antigas do cache."""
    resumo = hashlib.sha256(b''.join((pasta/n).read_bytes() for n in nomes)).hexdigest()[:10]
    index = pasta/'index.html'
    html = index.read_text(encoding='utf-8')
    novo = html
    for nome in nomes:
        novo, n = re.subn(rf'(["\']){re.escape(nome)}(\?v=[^"\'\s]*)?(["\'])', rf'\g<1>{nome}?v={resumo}\g<3>', novo)
        if n != 1:
            raise ErroPainel(f'{nome} deve aparecer exatamente uma vez em index.html.')
    if novo != html:
        index.write_text(novo, encoding='utf-8')
    return resumo


def main() -> int:
    parser = argparse.ArgumentParser(description='Gera o JSON do painel a partir de um snapshot do ISP.')
    parser.add_argument('--csv', type=Path, help='Snapshot do CSV municipal; padrão: coleta real mais recente.')
    parser.add_argument('--dados', type=Path, default=RAIZ/'data')
    parser.add_argument('--resultados', type=Path, default=RAIZ/'resultados/avaliacao_t2_v1.json')
    parser.add_argument('--saida', type=Path, default=RAIZ/'painel/dados/painel.json')
    args = parser.parse_args()
    try:
        if args.csv:
            origem = dict(csv=args.csv, sha256=None, coletado_em=None)
        else:
            origem = localizar_coleta_recente(args.dados)
        resultados = json.loads(args.resultados.read_text(encoding='utf-8'))
        painel = gerar_painel(origem['csv'], resultados, sha256_esperado=origem['sha256'],
                              coletado_em=origem['coletado_em'])
    except (OSError, ValueError) as exc:
        print(f'Painel não gerado: {exc}')
        return 2
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    temporario = args.saida.with_suffix('.tmp')
    temporario.write_text(json.dumps(painel, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
    temporario.replace(args.saida)
    versao = versionar_arquivos(args.saida.parent.parent)
    r = painel['recorte']
    print(f'Painel gerado: {len(painel["indicadores"])} indicadores, {r["inicio"]} a {r["fim"]}, '
          f'{len(r["meses_provisorios"])} meses provisórios → {args.saida} (versão dos arquivos {versao})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
