"""Mapa por área com arquivos sintéticos (CSV, shapefile e dbf mínimos) em diretório temporário."""
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
import tempfile
import unittest

from src.predicao_seguranca_rio import mapa as m
from src.predicao_seguranca_rio import painel as p

COLUNAS_IND = [c for c, *_ in p.INDICADORES]
MESES = []
_mes = '2024-01'
while _mes <= '2026-10':
    MESES.append(_mes)
    _mes = p.deslocar(_mes, 1)
# Duas áreas da capital e uma de outro município, que deve ser ignorada.
QUADRADOS = {1: (-43.20, -22.90), 2: (-43.18, -22.90), 99: (-43.00, -22.80)}
POPULACAO = {1: 5_000.0, 2: 150_000.0, 99: 10_000.0}


def valor_padrao(area, coluna, mes):
    if coluna == 'feminicidio' and mes < '2024-10':
        return None
    base = 10 if area == 1 else 200
    return base * (2 if mes >= '2025-11' else 1)


def escrever_registros(pasta, valor):
    cab = ['cisp', 'mes', 'ano', 'mes_ano', 'aisp', 'risp', 'munic', 'mcirc', 'regiao', *COLUNAS_IND, 'fase']
    linhas = [';'.join(f'"{c}"' for c in cab)]
    for area in QUADRADOS:
        municipio = '3300100' if area == 99 else p.MUNICIPIO
        for i, mes in enumerate(MESES):
            vals = []
            for c in COLUNAS_IND:
                v = valor(area, c, mes)
                vals.append('' if v is None else str(v))
            d = dict(zip(COLUNAS_IND, vals))
            partes = [d[c] for c in ('roubo_transeunte', 'roubo_celular', 'roubo_em_coletivo')]
            d['roubo_rua'] = '' if '' in partes else str(sum(map(int, partes)))
            fase = '2' if i >= len(MESES) - 2 else '3'
            linhas.append(';'.join([str(area), str(int(mes[5:])), mes[:4], f'"{mes[:4]}m{mes[5:]}"', '5', '1',
                                    '"X"', municipio, '"Capital"', *[d[c] for c in COLUNAS_IND], fase]))
    (pasta/m.ARQUIVOS['registros']).write_text('\r\n'.join(linhas) + '\r\n', encoding='latin-1')


def escrever_auxiliares(pasta):
    pop = ['circ;mes;ano;pop_circ'] + [f'{a};7;2022;{str(v).replace(".", ",")}' for a, v in POPULACAO.items()]
    (pasta/m.ARQUIVOS['populacao']).write_text('\r\n'.join(pop) + '\r\n', encoding='latin-1')
    rel = ['RISP;AISP;CISP;Unidade Territorial;Município;Região de Governo',
           '1;5;1;Centro (parte);Rio de Janeiro;Metropolitana',
           '1;5;1;Centro (parte);Rio de Janeiro;Metropolitana',
           '1;19;2;Copacabana  e Leme;Rio de Janeiro;Metropolitana',
           '3;9;99;Outra cidade;Niterói;Metropolitana']
    (pasta/m.ARQUIVOS['areas']).write_text('﻿' + '\r\n'.join(rel) + '\r\n', encoding='utf-8')


def escrever_limites(pasta, areas=QUADRADOS):
    lim = pasta/'limites'
    lim.mkdir()
    registros = []
    for n, (area, (x, y)) in enumerate(areas.items(), start=1):
        anel = [(x, y), (x, y+0.02), (x+0.02, y+0.02), (x+0.02, y), (x, y)]
        conteudo = struct.pack('<i4d2i', 5, x, y, x+0.02, y+0.02, 1, len(anel)) + struct.pack('<i', 0)
        conteudo += b''.join(struct.pack('<2d', *pt) for pt in anel)
        registros.append(struct.pack('>2i', n, len(conteudo)//2) + conteudo)
    corpo = b''.join(registros)
    cab = struct.pack('>7i', 9994, 0, 0, 0, 0, 0, (100 + len(corpo))//2) + struct.pack('<2i', 1000, 5)
    cab += struct.pack('<8d', -44, -23, -42, -22, 0, 0, 0, 0)
    (lim/'CISP.shp').write_bytes(cab + corpo)
    campos = [('CISP', b'N', 10), ('areakm2', b'N', 6)]
    tam_reg = 1 + sum(c[2] for c in campos)
    dbf = struct.pack('<4BIHH20x', 3, 126, 1, 1, len(areas), 32 + 32*len(campos) + 1, tam_reg)
    for nome, tipo, largura in campos:
        dbf += nome.encode().ljust(11, b'\0') + tipo + b'\0'*4 + bytes([largura, 0]) + b'\0'*14
    dbf += b'\r'
    for area in areas:
        dbf += b' ' + str(area).rjust(10).encode() + b'   4.7'
    (lim/'CISP.dbf').write_bytes(dbf + b'\x1a')


def manifesto(pasta):
    arquivos = {k: dict(nome=n, url=m.BASE_URL + n, sha256=p.sha256(pasta/n)) for k, n in m.ARQUIVOS.items()
                if (pasta/n).exists()}
    for nome in ('CISP.shp', 'CISP.dbf'):
        arquivos[nome] = dict(nome=f'limites/{nome}', sha256=p.sha256(pasta/'limites'/nome))
    (pasta/'manifesto.json').write_text(json.dumps(dict(coletado_em='2026-12-04T09:00:00+00:00', arquivos=arquivos)),
                                        encoding='utf-8')


def municipal(valor=valor_padrao):
    series = {}
    for c in COLUNAS_IND:
        serie = []
        for mes in MESES:
            vals = [valor(a, c, mes) for a in (1, 2)]
            serie.append(None if None in vals else sum(vals))
        series[c] = serie
    partes = ('roubo_transeunte', 'roubo_celular', 'roubo_em_coletivo')
    series['roubo_rua'] = [sum(series[c][i] for c in partes) for i in range(len(MESES))]
    return dict(meses=MESES, fases=[3]*len(MESES), series=series)


class MapaTests(unittest.TestCase):
    def preparar(self, pasta, valor=valor_padrao):
        pasta = Path(pasta)
        escrever_registros(pasta, valor)
        escrever_auxiliares(pasta)
        escrever_limites(pasta)
        (pasta/m.ARQUIVOS['limites']).write_bytes(b'rar')
        manifesto(pasta)
        return pasta

    def gerar(self, pasta, mun=None):
        return m.gerar_mapa(pasta, mun or municipal(), gerado_em=datetime(2026, 12, 4, tzinfo=timezone.utc))

    def test_areas_da_capital_com_janela_taxa_e_geometria(self):
        with tempfile.TemporaryDirectory() as d:
            mapa = self.gerar(self.preparar(d))
        self.assertEqual([a['id'] for a in mapa['areas']], [1, 2])
        self.assertEqual(mapa['janela']['atual'], ['2025-11', '2026-10'])
        self.assertEqual(mapa['janela']['meses_provisorios'], ['2026-09', '2026-10'])
        centro, copa = mapa['areas']
        self.assertEqual(copa['bairros'], 'Copacabana e Leme')
        est = copa['indicadores']['estupro']
        self.assertEqual((est['total'], est['anterior'], est['variacao_pct']), (4800, 2400, 100.0))
        self.assertEqual(est['taxa'], round(4800/150_000*100_000, 1))
        self.assertEqual(est['parcela_pct'], round(100*4800/(4800+240), 1))
        self.assertTrue(centro['indicadores']['estupro']['contagem_baixa'] is False)
        # Centro tem poucos moradores: sem taxa.
        self.assertFalse(centro['taxa_disponivel'])
        self.assertNotIn('taxa', centro['indicadores']['estupro'])
        self.assertTrue(copa['caminho'].startswith('M') and copa['caminho'].endswith('Z'))
        self.assertEqual(mapa['populacao_referencia'], '2022-07')
        json.dumps(mapa, ensure_ascii=False)

    def test_marco_bloqueia_e_ausencia_nao_vira_zero(self):
        with tempfile.TemporaryDirectory() as d:
            mapa = self.gerar(self.preparar(d))
        copa = mapa['areas'][1]['indicadores']
        self.assertEqual(copa['letalidade_violenta']['estado'], 'bloqueada')
        self.assertNotIn('variacao_pct', copa['letalidade_violenta'])
        self.assertEqual(copa['feminicidio']['estado'], 'comparavel')

    def test_soma_das_areas_precisa_bater_com_a_capital(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = self.preparar(d)
            mun = municipal()
            mun['series']['estelionato'][-1] += 1
            with self.assertRaisesRegex(p.ErroPainel, 'estelionato em 2026-10'):
                self.gerar(pasta, mun)

    def test_area_sem_limite_ou_com_mes_faltante_e_recusada(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = self.preparar(d)
            for arq in (pasta/'limites').iterdir():
                arq.unlink()
            (pasta/'limites').rmdir()
            escrever_limites(pasta, {1: QUADRADOS[1], 99: QUADRADOS[99]})
            with self.assertRaisesRegex(p.ErroPainel, 'sem limite'):
                self.gerar(pasta)
        with tempfile.TemporaryDirectory() as d:
            sem_mes = lambda a, c, mes: None if (a == 2 and c == 'ameaca' and mes == '2025-03') else valor_padrao(a, c, mes)
            pasta = self.preparar(d, sem_mes)
            mapa = self.gerar(pasta, municipal(sem_mes))
            self.assertEqual(mapa['areas'][1]['indicadores']['ameaca']['estado'], 'bloqueada')

    def test_valores_invalidos_sao_recusados(self):
        with tempfile.TemporaryDirectory() as d:
            negativo = lambda a, c, mes: -1 if (c == 'estupro' and mes == '2025-01') else valor_padrao(a, c, mes)
            with self.assertRaises(p.ErroPainel):
                m.ler_registros(self.preparar(d, negativo)/m.ARQUIVOS['registros'])

    def test_coleta_com_hash_divergente_e_recusada(self):
        with tempfile.TemporaryDirectory() as d:
            raiz = Path(d)
            pasta = raiz/'raw/areas/20261204T090000Z'
            pasta.mkdir(parents=True)
            self.preparar(pasta)
            self.assertEqual(m.localizar_coleta_areas(raiz), pasta)
            with (pasta/m.ARQUIVOS['populacao']).open('a', encoding='latin-1') as f:
                f.write('3;7;2022;1\r\n')
            with self.assertRaisesRegex(p.ErroPainel, 'Hash divergente'):
                m.localizar_coleta_areas(raiz)

    def test_simplificacao_preserva_extremos(self):
        pontos = [(0, 0), (1, 0.01), (2, 0), (2, 2), (0, 2), (0, 0)]
        simples = m._simplificar(pontos, 0.5)
        self.assertEqual(simples[0], (0, 0))
        self.assertEqual(simples[-1], (0, 0))
        self.assertNotIn((1, 0.01), simples)
        self.assertIn((2, 2), simples)


if __name__ == '__main__':
    unittest.main()
