"""Tratamento do painel com CSV sintético em diretório temporário, sem dados reais."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from src.predicao_seguranca_rio import painel as p

COLUNAS = ['fmun_cod', 'fmun', 'ano', 'mes', 'mes_ano', 'regiao', *[c for c, *_ in p.INDICADORES], 'fase']
RESULTADOS = dict(
    configuracao='ultimo_valor_h2_congelado_v1', horizonte=2,
    origens=[dict(bloco='avaliacao_final', origem='2023-11', mes_alvo='2024-01', observado=110,
                  ultimo_valor=100.0, sazonal_ingenuo=90.0)],
    metricas=[], emissoes_reais=[dict(origem='2026-08', mes_alvo='2026-10', previsao=150.0),
                                 dict(origem='2026-09', mes_alvo='2026-11', previsao=160.0)])


def meses(inicio='2022-01', fim='2026-10'):
    saida, m = [], inicio
    while m <= fim:
        saida.append(m)
        m = p.deslocar(m, 1)
    return saida


def linhas(valor=lambda coluna, mes, i: 100 + i, fim='2026-10', provisorios=2):
    todos = meses(fim=fim)
    saida = []
    for i, mes in enumerate(todos):
        linha = dict(fmun_cod=p.MUNICIPIO, fmun='Rio de Janeiro', ano=mes[:4], mes=str(int(mes[5:])),
                     mes_ano=f'{mes[:4]}m{mes[5:]}', regiao='Capital',
                     fase='2' if i >= len(todos)-provisorios else '3')
        for coluna, *_ in p.INDICADORES:
            v = valor(coluna, mes, i)
            linha[coluna] = '' if v is None else str(v)
        partes = [linha[c] for c in ('roubo_transeunte', 'roubo_celular', 'roubo_em_coletivo')]
        linha['roubo_rua'] = '' if '' in partes else str(sum(map(int, partes)))
        saida.append(linha)
    outra = dict(saida[0], fmun_cod='3300100', fmun='Angra dos Reis')
    return saida + [outra]


def gravar(pasta, rows):
    caminho = Path(pasta)/'BaseMunicipioMensal.csv'
    with caminho.open('w', encoding='latin-1', newline='') as stream:
        stream.write(';'.join(COLUNAS)+'\r\n')
        for r in rows:
            stream.write(';'.join(str(r.get(c, '')) for c in COLUNAS)+'\r\n')
    return caminho


class PainelTests(unittest.TestCase):
    def gerar(self, rows, **kw):
        with tempfile.TemporaryDirectory() as pasta:
            return p.gerar_painel(gravar(pasta, rows), RESULTADOS,
                                  gerado_em=datetime(2026, 12, 3, tzinfo=timezone.utc), **kw)

    def ind(self, painel, coluna):
        return next(i for i in painel['indicadores'] if i['id'] == coluna)

    def test_series_alinhadas_somente_da_capital_com_provisorios(self):
        painel = self.gerar(linhas())
        self.assertEqual(painel['recorte']['inicio'], '2022-01')
        self.assertEqual(painel['recorte']['fim'], '2026-10')
        self.assertEqual(painel['recorte']['meses_provisorios'], ['2026-09', '2026-10'])
        self.assertEqual(len(painel['meses']), len(painel['series']['estupro']))
        self.assertEqual(len(painel['indicadores']), len(p.INDICADORES))
        json.dumps(painel, ensure_ascii=False)

    def test_comparacao_de_doze_meses(self):
        painel = self.gerar(linhas(lambda c, m, i: 100 if m < '2025-11' else 120))
        z = self.ind(painel, 'estupro')['doze_meses']
        self.assertEqual(z['estado'], 'comparavel')
        self.assertEqual((z['total_anterior'], z['total_atual']), (1200, 1440))
        self.assertEqual(z['variacao_pct'], 20.0)
        self.assertEqual(z['classe'], 'aumento')
        self.assertEqual(z['meses_provisorios'], 2)
        self.assertFalse(z['contagem_baixa'])
        self.assertEqual(z['atual'], ['2025-11', '2026-10'])

    def test_limiar_de_estabilidade_e_contagem_baixa(self):
        self.assertEqual(p.classificar(4.9), 'estavel')
        self.assertEqual(p.classificar(-5.0), 'reducao')
        self.assertEqual(p.classificar(5.0), 'aumento')
        self.assertIsNone(p.classificar(None))
        painel = self.gerar(linhas(lambda c, m, i: 1 if m < '2025-11' else 2))
        self.assertTrue(self.ind(painel, 'latrocinio')['doze_meses']['contagem_baixa'])

    def test_marco_de_definicao_bloqueia_comparacoes_que_o_atravessam(self):
        painel = self.gerar(linhas())
        for coluna in ('letalidade_violenta', 'hom_doloso'):
            z = self.ind(painel, coluna)['doze_meses']
            self.assertEqual(z['estado'], 'bloqueada')
            self.assertEqual(z['marco'], '2025-11')
            self.assertNotIn('variacao_pct', z)
            self.assertEqual(self.ind(painel, coluna)['acumulado_ano']['estado'], 'bloqueada')
        self.assertEqual(self.ind(painel, 'hom_por_interv_policial')['doze_meses']['estado'], 'comparavel')

    def test_ausencia_nao_vira_zero(self):
        rows = linhas(lambda c, m, i: None if c == 'feminicidio' and m < '2024-10' else 5)
        painel = self.gerar(rows)
        fem = self.ind(painel, 'feminicidio')
        self.assertEqual(fem['inicio'], '2024-10')
        self.assertIsNone(painel['series']['feminicidio'][0])
        self.assertEqual(fem['doze_meses']['estado'], 'comparavel')
        anos = {a['ano']: a for a in fem['anuais']}
        self.assertNotIn(2023, anos)
        self.assertEqual(anos[2024]['meses'], 3)
        self.assertFalse(anos[2024]['completo'])

    def test_lacuna_recente_bloqueia_e_ano_misto_e_marcado(self):
        rows = linhas(lambda c, m, i: None if c == 'ameaca' and m == '2025-03' else 10)
        painel = self.gerar(rows)
        self.assertEqual(self.ind(painel, 'ameaca')['doze_meses']['estado'], 'bloqueada')
        anos = {a['ano']: a for a in self.ind(painel, 'hom_doloso')['anuais']}
        self.assertTrue(anos[2025]['mistura_definicoes'])
        self.assertFalse(anos[2023]['mistura_definicoes'])

    def test_comparacoes_de_mes_e_ano(self):
        painel = self.gerar(linhas(lambda c, m, i: 200 if m.startswith('2026') else 100))
        ind = self.ind(painel, 'estelionato')
        self.assertEqual(ind['ultimo_mes']['mes_anterior'], '2025-10')
        self.assertEqual(ind['ultimo_mes']['variacao_pct'], 100.0)
        self.assertEqual(ind['acumulado_ano']['recorte'], ['2026-01', '2026-10'])
        self.assertEqual(ind['acumulado_ano']['total_atual'], 2000)

    def test_previsao_liga_emissoes_ao_snapshot_sem_recalcular(self):
        painel = self.gerar(linhas())
        prev = painel['previsao']
        self.assertEqual(prev['origens'], RESULTADOS['origens'])
        pontuavel, pendente = prev['emissoes']
        self.assertEqual(pontuavel['estado'], 'pontuavel')
        self.assertEqual(pontuavel['rotulo']['fase'], 2)
        self.assertEqual(pontuavel['previsao'], 150.0)
        self.assertEqual(pendente['estado'], 'aguardando_rotulo')
        self.assertIsNone(pendente['rotulo'])
        self.assertEqual(prev['proxima_emissao'], dict(origem='2026-11', mes_alvo='2027-01', competencia='2026-12'))

    def test_entradas_invalidas_sao_recusadas(self):
        casos = {
            'mes_faltante': lambda r: r.pop(10),
            'duplicado': lambda r: r.insert(5, dict(r[5])),
            'negativo': lambda r: r[3].update(estupro='-1'),
            'fracionario': lambda r: r[3].update(estupro='1.5'),
            'fase': lambda r: r[3].update(fase='4'),
            'roubo_rua': lambda r: r[3].update(roubo_rua='1'),
        }
        for nome, alterar in casos.items():
            rows = linhas()
            alterar(rows)
            with self.subTest(nome), self.assertRaises(p.ErroPainel):
                self.gerar(rows)
        with self.assertRaises(p.ErroPainel):
            self.gerar([dict(r, fmun_cod='3300100') for r in linhas()])

    def test_hash_divergente_da_coleta_e_recusado(self):
        with self.assertRaises(p.ErroPainel):
            self.gerar(linhas(), sha256_esperado='0'*64)

    def test_coleta_real_mais_recente_e_integra(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            for nome, quando, ambiente in (('a', '2026-10-18T12:00:00+00:00', 'real'),
                                           ('b', '2026-12-03T20:00:00+00:00', 'real'),
                                           ('c', '2026-12-04T20:00:00+00:00', 'sintetico')):
                d = raiz/'local/execucoes'/f'coleta_{nome}'
                d.mkdir(parents=True)
                (d/'coleta.json').write_text(json.dumps(dict(
                    ambiente=ambiente, corpo_completo=True, hash_conferido=True, corpo_sha256=nome*64,
                    corpo_concluido_utc=quando, coleta_id=f'coleta_{nome}')), encoding='utf-8')
            escolhida = p.localizar_coleta_recente(raiz)
            self.assertEqual(escolhida['coleta_id'], 'coleta_b')
            self.assertEqual(escolhida['csv'], raiz/'raw/snapshots'/('b'*64)/'BaseMunicipioMensal.csv')
            with self.assertRaises(p.ErroPainel):
                p.localizar_coleta_recente(raiz/'vazio')

    def test_versao_dos_arquivos_estaticos_acompanha_o_conteudo(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            (raiz/'estilo.css').write_text('a{}', encoding='utf-8')
            (raiz/'app.js').write_text('1;', encoding='utf-8')
            (raiz/'index.html').write_text('<link href="estilo.css"><script src="app.js?v=velho"></script>', encoding='utf-8')
            v1 = p.versionar_arquivos(raiz)
            html = (raiz/'index.html').read_text(encoding='utf-8')
            self.assertIn(f'href="estilo.css?v={v1}"', html)
            self.assertIn(f'src="app.js?v={v1}"', html)
            self.assertEqual(p.versionar_arquivos(raiz), v1)
            (raiz/'app.js').write_text('2;', encoding='utf-8')
            v2 = p.versionar_arquivos(raiz)
            self.assertNotEqual(v1, v2)
            self.assertIn(f'app.js?v={v2}', (raiz/'index.html').read_text(encoding='utf-8'))
            (raiz/'index.html').write_text('<script src="outro.js"></script>', encoding='utf-8')
            with self.assertRaises(p.ErroPainel):
                p.versionar_arquivos(raiz)


if __name__ == '__main__':
    unittest.main()
