"""Mapa da capital por área policial (CISP): coleta, validação e geração do JSON do painel.

O ISP publica os registros mensais por Circunscrição Integrada de Segurança Pública
(CISP, a área de uma delegacia), a população estimada de cada área e os limites
geográficos. Este módulo:

1. coleta esses arquivos por HTTPS e os preserva com SHA-256 em data/raw/areas/<instante>/;
2. confere que a soma das 41 áreas da capital reproduz exatamente os totais municipais;
3. calcula, por área, os últimos 12 meses, a variação contra os 12 anteriores e a taxa
   por 100 mil habitantes, com as mesmas regras do painel (marcos, ausência não vira zero);
4. projeta e simplifica os limites para SVG, sem bibliotecas externas.

Uso, na raiz do projeto:

    uv run --no-sync python -B -m src.predicao_seguranca_rio.mapa --coletar
    uv run --no-sync python -B -m src.predicao_seguranca_rio.mapa
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import ctypes.util
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import shutil
import ssl
import struct
import subprocess
import urllib.request

from . import painel as p

BASE_URL = 'https://www.ispdados.rj.gov.br/Arquivos/'
ARQUIVOS = {
    'registros': 'BaseDPEvolucaoMensalCisp.csv',
    'populacao': 'PopulacaoEvolucaoMensalCisp.csv',
    'areas': 'Relacao_RISPxAISPxCISP.csv',
    'limites': 'CISPshp.rar',
}
LIMITE_BYTES = 64 * 1024 * 1024
# Abaixo disso a população residente não representa quem circula na área (ex.: Centro).
POPULACAO_MINIMA_TAXA = 20_000
LARGURA_SVG = 1000.0
TOLERANCIA_SVG = 0.6
AREA_MINIMA_SVG = 2.0


# ---------------------------------------------------------------------------
# Coleta

def _baixar(url: str, destino: Path) -> None:
    contexto = ssl.create_default_context()
    pedido = urllib.request.Request(url, headers={'User-Agent': 'predicao-seguranca-rio/1.0'})
    with urllib.request.urlopen(pedido, timeout=120, context=contexto) as resp, destino.open('wb') as saida:
        if resp.geturl() != url:
            raise p.ErroPainel(f'Redirecionamento inesperado em {url}.')
        total = 0
        while bloco := resp.read(1 << 16):
            total += len(bloco)
            if total > LIMITE_BYTES:
                raise p.ErroPainel(f'Arquivo acima do limite: {url}.')
            saida.write(bloco)


def _extrair_com_libarchive(arquivo: Path, destino: Path, nomes: set[str]) -> bool:
    caminho = ctypes.util.find_library('archive') or 'libarchive.so.13'
    try:
        la = ctypes.CDLL(caminho)
    except OSError:
        return False
    vp, cp = ctypes.c_void_p, ctypes.c_char_p
    la.archive_read_new.restype = vp
    for nome in ('archive_read_support_format_all', 'archive_read_support_filter_all', 'archive_read_free'):
        getattr(la, nome).argtypes = [vp]
    la.archive_read_open_filename.argtypes = [vp, cp, ctypes.c_size_t]
    la.archive_read_next_header.argtypes = [vp, ctypes.POINTER(vp)]
    la.archive_entry_pathname.argtypes = [vp]
    la.archive_entry_pathname.restype = cp
    la.archive_read_data.argtypes = [vp, vp, ctypes.c_size_t]
    la.archive_read_data.restype = ctypes.c_ssize_t
    leitor = la.archive_read_new()
    la.archive_read_support_format_all(leitor)
    la.archive_read_support_filter_all(leitor)
    try:
        if la.archive_read_open_filename(leitor, str(arquivo).encode(), 10240) != 0:
            raise p.ErroPainel('Não foi possível abrir o arquivo de limites.')
        entrada, buffer = vp(), ctypes.create_string_buffer(1 << 16)
        while la.archive_read_next_header(leitor, ctypes.byref(entrada)) == 0:
            nome = Path(la.archive_entry_pathname(entrada).decode('utf-8', 'replace').replace('\\', '/')).name
            if nome not in nomes:
                continue
            with (destino/nome).open('wb') as saida:
                while (n := la.archive_read_data(leitor, buffer, len(buffer))) > 0:
                    saida.write(buffer.raw[:n])
            if n < 0:
                raise p.ErroPainel(f'Falha ao extrair {nome}.')
    finally:
        la.archive_read_free(leitor)
    return True


def extrair_limites(arquivo: Path, destino: Path) -> None:
    """Extrai CISP.shp e CISP.dbf do .rar oficial (libarchive do sistema ou bsdtar/tar)."""
    nomes = {'CISP.shp', 'CISP.dbf', 'CISP.prj'}
    destino.mkdir(parents=True, exist_ok=True)
    if not _extrair_com_libarchive(arquivo, destino, nomes):
        programa = shutil.which('bsdtar') or shutil.which('tar')
        if not programa:
            raise p.ErroPainel('Instale libarchive (bsdtar) para extrair os limites das áreas.')
        subprocess.run([programa, '-xf', str(arquivo), '-C', str(destino), *sorted(nomes)], check=True)
    faltantes = [n for n in nomes if not (destino/n).is_file()]
    if faltantes:
        raise p.ErroPainel(f'Arquivos ausentes após extrair os limites: {faltantes}')


def coletar(dados: Path, agora: datetime | None = None) -> Path:
    """Baixa os quatro arquivos oficiais para uma pasta nova e registra os hashes."""
    agora = agora or datetime.now(timezone.utc)
    raiz = dados/'raw/areas'
    final = raiz/agora.strftime('%Y%m%dT%H%M%SZ')
    if final.exists():
        raise p.ErroPainel(f'Coleta já existe: {final}')
    temporaria = raiz/(final.name + '.parcial')
    shutil.rmtree(temporaria, ignore_errors=True)
    temporaria.mkdir(parents=True)
    manifesto = dict(coletado_em=agora.isoformat(timespec='seconds'), arquivos={})
    for chave, nome in ARQUIVOS.items():
        _baixar(BASE_URL + nome, temporaria/nome)
        manifesto['arquivos'][chave] = dict(nome=nome, url=BASE_URL + nome,
                                           sha256=p.sha256(temporaria/nome),
                                           bytes=(temporaria/nome).stat().st_size)
    extrair_limites(temporaria/ARQUIVOS['limites'], temporaria/'limites')
    for nome in ('CISP.shp', 'CISP.dbf'):
        manifesto['arquivos'][nome] = dict(nome=f'limites/{nome}', sha256=p.sha256(temporaria/'limites'/nome))
    (temporaria/'manifesto.json').write_text(json.dumps(manifesto, ensure_ascii=False, indent=2), encoding='utf-8')
    temporaria.rename(final)
    return final


def localizar_coleta_areas(dados: Path) -> Path:
    """Última coleta de áreas completa, com todos os hashes conferidos."""
    pastas = sorted(d for d in (dados/'raw/areas').glob('*') if (d/'manifesto.json').is_file())
    if not pastas:
        raise p.ErroPainel('Nenhuma coleta de áreas; rode com --coletar.')
    pasta = pastas[-1]
    manifesto = json.loads((pasta/'manifesto.json').read_text(encoding='utf-8'))
    for item in manifesto['arquivos'].values():
        if p.sha256(pasta/item['nome']) != item['sha256']:
            raise p.ErroPainel(f'Hash divergente em {pasta.name}/{item["nome"]}.')
    return pasta


# ---------------------------------------------------------------------------
# Leitura e validação

def ler_registros(path: Path, municipio: str = p.MUNICIPIO) -> dict:
    """Linhas da capital por área e mês, validadas como no painel municipal."""
    colunas_ind = [c for c, *_ in p.INDICADORES]
    with path.open(encoding='latin-1', newline='') as stream:
        leitor = csv.DictReader(stream, delimiter=';', strict=True)
        faltantes = {'cisp', 'ano', 'mes', 'mcirc', 'fase', *colunas_ind} - set(leitor.fieldnames or [])
        if faltantes:
            raise p.ErroPainel(f'Colunas ausentes nos registros por área: {sorted(faltantes)}')
        por_area: dict[int, dict[str, dict]] = {}
        for linha in leitor:
            if linha['mcirc'] != municipio:
                continue
            mes = f'{int(linha["ano"]):04d}-{int(linha["mes"]):02d}'
            area = int(linha['cisp'])
            if mes in por_area.setdefault(area, {}):
                raise p.ErroPainel(f'Área {area} duplicada em {mes}.')
            fase = p._inteiro(linha['fase'], 'fase', mes)
            if fase not in (2, 3):
                raise p.ErroPainel(f'Fase desconhecida em {mes}: {fase}')
            por_area[area][mes] = dict(fase=fase, **{c: p._inteiro(linha[c], c, mes) for c in colunas_ind})
    if not por_area:
        raise p.ErroPainel('Capital ausente nos registros por área.')
    return por_area


def ler_populacao(path: Path) -> tuple[dict[int, float], str]:
    """População estimada mais recente de cada área e o mês de referência."""
    with path.open(encoding='latin-1', newline='') as stream:
        linhas = list(csv.DictReader(stream, delimiter=';', strict=True))
    ultimo = max((int(l['ano']), int(l['mes'])) for l in linhas)
    pop = {int(l['circ']): float(l['pop_circ'].replace(',', '.'))
           for l in linhas if (int(l['ano']), int(l['mes'])) == ultimo}
    return pop, f'{ultimo[0]:04d}-{ultimo[1]:02d}'


def ler_nomes(path: Path) -> dict[int, dict]:
    with path.open(encoding='utf-8-sig', newline='') as stream:
        nomes = {}
        for l in csv.DictReader(stream, delimiter=';', strict=True):
            if l['Município'].strip() == 'Rio de Janeiro':
                nomes[int(l['CISP'])] = dict(bairros=' '.join(l['Unidade Territorial'].split()),
                                             aisp=int(l['AISP']))
    return nomes


def ler_dbf(path: Path) -> list[dict]:
    dados = path.read_bytes()
    total, cabecalho, tamanho = struct.unpack('<4xIHH', dados[:12])
    campos, pos = [], 32
    while dados[pos] != 0x0D:
        campos.append((dados[pos:pos+11].split(b'\0')[0].decode(), dados[pos+16]))
        pos += 32
    linhas = []
    for i in range(total):
        reg, j, linha = dados[cabecalho + i*tamanho + 1: cabecalho + (i+1)*tamanho], 0, {}
        for nome, largura in campos:
            linha[nome] = reg[j:j+largura].decode('utf-8', 'replace').strip()
            j += largura
        linhas.append(linha)
    return linhas


def ler_shp(path: Path) -> list[list[list[tuple[float, float]]]]:
    """Polígonos (tipo 5) como listas de anéis em lon/lat, na ordem dos registros."""
    dados = path.read_bytes()
    if struct.unpack('<i', dados[32:36])[0] != 5:
        raise p.ErroPainel('Limites não são polígonos simples.')
    pos, formas = 100, []
    while pos < len(dados):
        _, palavras = struct.unpack('>ii', dados[pos:pos+8])
        conteudo = dados[pos+8: pos+8+2*palavras]
        pos += 8 + 2*palavras
        tipo = struct.unpack('<i', conteudo[:4])[0]
        if tipo == 0:
            formas.append([])
            continue
        n_partes, n_pontos = struct.unpack('<ii', conteudo[36:44])
        partes = list(struct.unpack(f'<{n_partes}i', conteudo[44:44+4*n_partes])) + [n_pontos]
        base = 44 + 4*n_partes
        pontos = [struct.unpack('<2d', conteudo[base+16*k: base+16*k+16]) for k in range(n_pontos)]
        formas.append([pontos[partes[k]:partes[k+1]] for k in range(n_partes)])
    return formas


# ---------------------------------------------------------------------------
# Geometria

def _simplificar(pontos: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Douglas-Peucker iterativo."""
    if len(pontos) < 4:
        return pontos
    manter = [False]*len(pontos)
    manter[0] = manter[-1] = True
    pilha = [(0, len(pontos)-1)]
    while pilha:
        a, b = pilha.pop()
        (ax, ay), (bx, by) = pontos[a], pontos[b]
        dx, dy = bx-ax, by-ay
        norma = math.hypot(dx, dy)
        maior, idx = 0.0, -1
        for i in range(a+1, b):
            px, py = pontos[i]
            d = abs(dy*(px-ax) - dx*(py-ay))/norma if norma else math.hypot(px-ax, py-ay)
            if d > maior:
                maior, idx = d, i
        if maior > tol:
            manter[idx] = True
            pilha += [(a, idx), (idx, b)]
    return [pt for pt, k in zip(pontos, manter) if k]


def _area(anel: list[tuple[float, float]]) -> float:
    return abs(sum(x0*y1 - x1*y0 for (x0, y0), (x1, y1) in zip(anel, anel[1:] + anel[:1])))/2


def projetar(formas: dict[int, list]) -> tuple[dict[int, dict], float, float]:
    """Equiretangular centrada na cidade (escala de município), em unidades de SVG."""
    todos = [pt for aneis in formas.values() for anel in aneis for pt in anel]
    lon0, lon1 = min(x for x, _ in todos), max(x for x, _ in todos)
    lat0, lat1 = min(y for _, y in todos), max(y for _, y in todos)
    kx = math.cos(math.radians((lat0 + lat1)/2))
    escala = LARGURA_SVG/((lon1 - lon0)*kx)
    altura = (lat1 - lat0)*escala
    saida = {}
    for area, aneis in formas.items():
        projetados = []
        for anel in aneis:
            xy = [((x - lon0)*kx*escala, (lat1 - y)*escala) for x, y in anel]
            xy = _simplificar(xy, TOLERANCIA_SVG)
            if len(xy) >= 4:
                projetados.append(xy)
        maior = max(projetados, key=_area)
        aneis_ok = [a for a in projetados if a is maior or _area(a) >= AREA_MINIMA_SVG]
        caminho = ''.join('M' + 'L'.join(f'{x:.1f},{y:.1f}' for x, y in a[:-1]) + 'Z' for a in aneis_ok)
        # Rótulo no centróide do maior anel (área ponderada).
        a2, cx, cy = 0.0, 0.0, 0.0
        for (x0, y0), (x1, y1) in zip(maior, maior[1:] + maior[:1]):
            c = x0*y1 - x1*y0
            a2, cx, cy = a2 + c, cx + (x0 + x1)*c, cy + (y0 + y1)*c
        saida[area] = dict(caminho=caminho, centro=[round(cx/(3*a2), 1), round(cy/(3*a2), 1)])
    return saida, LARGURA_SVG, round(altura, 1)


# ---------------------------------------------------------------------------
# Geração

def _janelas(meses: list[str]) -> tuple[list[str], list[str]]:
    return meses[-12:], meses[-24:-12]


def gerar_mapa(pasta: Path, municipal: dict, *, gerado_em: datetime | None = None) -> dict:
    """Monta o JSON do mapa a partir de uma coleta de áreas e das séries municipais validadas."""
    registros = ler_registros(pasta/ARQUIVOS['registros'])
    populacao, ref_pop = ler_populacao(pasta/ARQUIVOS['populacao'])
    nomes = ler_nomes(pasta/ARQUIVOS['areas'])
    meses_mun, series_mun = municipal['meses'], municipal['series']
    fim = meses_mun[-1]
    meses = [m for m in meses_mun if m <= fim][-24:]
    if len(meses) < 24:
        raise p.ErroPainel('Histórico municipal insuficiente para o mapa.')
    areas = sorted(a for a, por_mes in registros.items() if fim in por_mes)
    for area in areas:
        faltam = [m for m in meses if m not in registros[area]]
        if faltam:
            raise p.ErroPainel(f'Área {area} sem dados em {faltam[0]}.')
    # A soma das áreas precisa reproduzir o total municipal, indicador a indicador e mês a mês.
    for coluna, *_ in p.INDICADORES:
        for i, mes in enumerate(meses):
            valores = [registros[a][mes][coluna] for a in areas]
            municipal_v = series_mun[coluna][meses_mun.index(mes)]
            soma = None if None in valores else sum(valores)
            if soma != municipal_v:
                raise p.ErroPainel(f'{coluna} em {mes}: soma das áreas ({soma}) difere da capital ({municipal_v}).')
    faltam_nome = [a for a in areas if a not in nomes or a not in populacao]
    if faltam_nome:
        raise p.ErroPainel(f'Áreas sem nome ou população: {faltam_nome}')

    tabela = ler_dbf(pasta/'limites/CISP.dbf')
    formas_todas = ler_shp(pasta/'limites/CISP.shp')
    if len(tabela) != len(formas_todas):
        raise p.ErroPainel('Tabela e geometria dos limites com tamanhos diferentes.')
    formas, area_km2 = {}, {}
    for linha, forma in zip(tabela, formas_todas):
        codigo = int(float(linha['CISP']))
        if codigo in areas:
            if codigo in formas or not forma:
                raise p.ErroPainel(f'Limite duplicado ou vazio para a área {codigo}.')
            formas[codigo], area_km2[codigo] = forma, float(linha['areakm2'] or 'nan')
    if sorted(formas) != areas:
        raise p.ErroPainel(f'Áreas sem limite geográfico: {sorted(set(areas) - set(formas))}')
    geometria, largura, altura = projetar(formas)

    atual, anterior = _janelas(meses)
    fases = [max(registros[a][m]['fase'] for a in areas) for m in meses]
    saida_areas = []
    for area in areas:
        pop = populacao[area]
        indicadores = {}
        for coluna, *_ in p.INDICADORES:
            valores = [registros[area][m][coluna] for m in meses]
            comp = p.comparar_janelas(coluna, meses, valores, fases)
            total = comp.get('total_atual')
            cidade = series_mun[coluna][meses_mun.index(atual[0]): meses_mun.index(atual[-1]) + 1]
            total_cidade = None if None in cidade else sum(cidade)
            item = dict(total=total, estado=comp['estado'])
            if comp['estado'] == 'comparavel':
                item.update(anterior=comp['total_anterior'], variacao_pct=comp['variacao_pct'],
                            classe=comp['classe'], contagem_baixa=comp['contagem_baixa'])
            else:
                item['motivo'] = comp['motivo']
            if total is not None and pop >= POPULACAO_MINIMA_TAXA:
                item['taxa'] = round(total/pop*100_000, 1)
            if total is not None and total_cidade:
                item['parcela_pct'] = round(100*total/total_cidade, 1)
            indicadores[coluna] = item
        saida_areas.append(dict(
            id=area, nome=f'{area}ª DP', bairros=nomes[area]['bairros'], aisp=nomes[area]['aisp'],
            populacao=round(pop), area_km2=area_km2[area],
            taxa_disponivel=pop >= POPULACAO_MINIMA_TAXA, indicadores=indicadores, **geometria[area]))
    manifesto = json.loads((pasta/'manifesto.json').read_text(encoding='utf-8'))
    return dict(
        schema_version='1.0',
        gerado_em=(gerado_em or datetime.now(timezone.utc)).isoformat(timespec='seconds'),
        fonte=dict(nome='Instituto de Segurança Pública do Rio de Janeiro (ISP)', coletado_em=manifesto['coletado_em'],
                   arquivos={k: dict(url=v.get('url'), sha256=v['sha256'])
                             for k, v in manifesto['arquivos'].items() if v.get('url')}),
        janela=dict(atual=[atual[0], atual[-1]], anterior=[anterior[0], anterior[-1]],
                    meses_provisorios=[m for m, f in zip(atual, fases[-12:]) if f == 2]),
        populacao_referencia=ref_pop, populacao_minima_taxa=POPULACAO_MINIMA_TAXA,
        svg=dict(largura=largura, altura=altura), areas=saida_areas)


def main() -> int:
    parser = argparse.ArgumentParser(description='Mapa da capital por área policial (CISP).')
    parser.add_argument('--dados', type=Path, default=p.RAIZ/'data')
    parser.add_argument('--coletar', action='store_true', help='baixa uma nova coleta de áreas e sai')
    parser.add_argument('--areas', type=Path, help='pasta de uma coleta de áreas (padrão: a mais recente)')
    parser.add_argument('--csv', type=Path, help='CSV municipal (padrão: a coleta real mais recente)')
    parser.add_argument('--saida', type=Path, default=p.RAIZ/'painel/dados/mapa.json')
    args = parser.parse_args()
    try:
        if args.coletar:
            print(f'Coleta de áreas gravada em {coletar(args.dados)}')
            return 0
        pasta = args.areas or localizar_coleta_areas(args.dados)
        if args.csv:
            csv_path, esperado = args.csv, None
        else:
            coleta = p.localizar_coleta_recente(args.dados)
            csv_path, esperado = coleta['csv'], coleta['sha256']
        if esperado and p.sha256(csv_path) != esperado:
            raise p.ErroPainel('Hash do snapshot municipal não confere com a coleta.')
        _, linhas = p.ler_capital(csv_path)
        mapa = gerar_mapa(pasta, p.montar_series(linhas))
    except p.ErroPainel as erro:
        print(f'Erro: {erro}')
        return 1
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    temporario = args.saida.with_suffix('.tmp')
    temporario.write_text(json.dumps(mapa, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    temporario.replace(args.saida)
    print(f'{args.saida}: {len(mapa["areas"])} áreas, {mapa["janela"]["atual"][0]} a {mapa["janela"]["atual"][1]}, '
          f'{args.saida.stat().st_size/1024:.0f} KB')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
