"""Coleta inteiramente simulada: rede bloqueada, dados e relógios fictícios."""
from datetime import datetime, timedelta, timezone
from email.message import Message
import hashlib
from http.client import IncompleteRead
import io
import json
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import patch

from src.predicao_seguranca_rio import persistencia as p
from src.predicao_seguranca_rio import previsao as regras
from src.predicao_seguranca_rio import __main__ as cli
from fixtures_recepcao import escrever_csv, linhas_csv, escrever_evidencia


class Relogio:
    def __init__(self):
        self.agora = datetime(2026, 12, 10, 15, tzinfo=timezone.utc)
        self.ns = 0

    def avancar(self, segundos):
        self.agora += timedelta(seconds=segundos)
        self.ns += int(segundos * 1e9)


class Resposta:
    def __init__(self, body, status=200, headers=None, url=p.URL_FONTE_CSV, tls=True, leitura=None):
        self.status, self.url, self._tls_verificado = status, url, tls
        self.headers = Message()
        for name, value in (headers if headers is not None else [('Content-Type', 'text/csv'), ('Content-Length', str(len(body)))]):
            self.headers[name] = value
        self.body = io.BytesIO(body)
        self.leitura, self.leituras, self.fechada = leitura, 0, False

    def geturl(self):return self.url

    def read(self, n):
        self.leituras += 1
        if self.leitura:self.leitura(self.leituras)
        return self.body.read(n)

    def close(self):self.fechada = True


class ColetaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.dados = self.root/'dados'
        self.csv = self.root/'ficticio.csv'; escrever_csv(self.csv)
        self.body = self.csv.read_bytes(); self.clock = Relogio()
        self.calls = []
        blocked = patch('socket.create_connection', side_effect=AssertionError('REDE PROIBIDA NOS TESTES'))
        blocked.start(); self.addCleanup(blocked.stop)

    def coletar(self, response=None, error=None):
        response = response or Resposta(self.body)
        def transporte(*, timeout):
            self.calls.append(timeout)
            if error:raise error
            return response
        return p.coletar_csv_fonte(self.dados, _transporte=transporte,
            relogio=lambda:self.clock.agora, monotono=lambda:self.clock.ns)

    def documentos(self, result):
        folder = Path(result['execucao_caminho'])
        return [json.loads((folder/name).read_text(encoding='utf-8'))
                for name in ('coleta.json', 'eventos.json', 'manifesto.json')]

    def assert_sem_emissao(self, result):
        self.assertFalse(result['emissao_realizada'])
        self.assertFalse(result['emissao_autorizada'])
        self.assertFalse(result['disponibilidade_prospectiva_comprovada'])
        self.assertFalse(result['origem_verificada_externamente'])
        self.assertEqual(result['ambiente'], 'sintetico')

    def test_fluxo_integrado_hashes_versoes_e_simulacao_explicita(self):
        result = self.coletar(); proof, events, manifest = self.documentos(result)
        self.assertEqual(result['estado'], 'coleta_validada')
        self.assertTrue(result['criterios_disponibilidade_atendidos'])
        self.assert_sem_emissao(result)
        self.assertEqual(Path(result['snapshot_caminho']).read_bytes(), self.body)
        self.assertEqual(proof['corpo_sha256'], hashlib.sha256(self.body).hexdigest())
        self.assertEqual(proof['schema_version'], '1.0')
        self.assertEqual(events['schema_version'], '1.2')
        self.assertEqual(manifest['schema_version'], '1.2')
        folder = Path(result['execucao_caminho'])
        for name, digest in manifest['arquivos_sha256'].items():
            self.assertEqual(p.sha256(folder/name), digest)
        self.assertEqual(events['eventos'][0]['evidencia_coleta_id'], p.sha256(folder/'coleta.json'))
        self.assertEqual(manifest['snapshot_sha256'], proof['corpo_sha256'])
        self.assertEqual(self.calls, [15.0])
        self.assertFalse((self.dados/'local/recepcao.lock').exists())
        self.assertEqual(self.csv.read_bytes(), self.body)

    def test_repeticao_nova_observacao_e_revisao_sem_sobrescrita(self):
        first = self.coletar(); folder = Path(first['execucao_caminho'])
        before = {x.name:x.read_bytes() for x in folder.iterdir()}
        self.clock.avancar(10); second = self.coletar()
        self.assertTrue(second['snapshot_reutilizado'])
        self.assertNotEqual(first['fonte_observada_em'], second['fonte_observada_em'])
        self.assertNotEqual(first['coleta_id'], second['coleta_id'])
        revised = self.body.replace(b'100;3', b'999;3', 1)
        third = self.coletar(Resposta(revised))
        self.assertNotEqual(first['snapshot_sha256'], third['snapshot_sha256'])
        self.assertEqual(len(list((self.dados/'raw/snapshots').iterdir())), 2)
        self.assertEqual(before, {x.name:x.read_bytes() for x in folder.iterdir()})

    def test_regra_pura_exige_rede_conteudo_e_tempo_sem_persistir_prova_real(self):
        result = self.coletar(); proof, _, _ = self.documentos(result)
        contexto = regras.contexto_temporal(self.clock.agora)
        # Exercita somente a decisão pura. Não grava nem realiza coleta real.
        hipotese = dict(proof, ambiente='real')
        approved = regras.avaliar_coleta_direta(hipotese,proof['validacao_csv'],contexto)
        self.assertTrue(approved['disponibilidade_prospectiva_comprovada'])
        self.assertFalse(approved['emissao_autorizada'])
        for alteracao in ({'tls_verificado':False}, {'corpo_completo':False},
                          {'hash_conferido':False}, {'confirmado_utc':'2027-01-02T12:00:00Z'},
                          {'duracao_ns':60_000_000_001}):
            evaluated = regras.avaliar_coleta_direta(dict(hipotese,**alteracao),proof['validacao_csv'],contexto)
            self.assertFalse(evaluated['disponibilidade_prospectiva_comprovada'])
        wrong = dict(proof['validacao_csv'],origem_esperada='2026-10')
        self.assertFalse(regras.avaliar_coleta_direta(hipotese,wrong,contexto)['disponibilidade_prospectiva_comprovada'])
        self.assertEqual(self.documentos(result)[0]['ambiente'],'sintetico')

    def test_status_recusados_sem_leitura_redirect_ou_retry(self):
        for status in (204, 206, 301, 302, 303, 307, 308, 304, 403, 404, 429, 503):
            with self.subTest(status=status):
                response = Resposta(self.body, status=status, headers=[('Location','https://example.invalid'), ('Retry-After','60')])
                before = len(self.calls); result = self.coletar(response)
                proof, _, _ = self.documentos(result)
                self.assertEqual(result['codigo'], 'status_http_recusado')
                self.assertEqual(response.leituras, 0); self.assertTrue(response.fechada)
                self.assertEqual(len(self.calls)-before, 1)
                self.assertEqual(proof['cabecalhos_resposta']['retry-after'], ['60'])
                self.assertIsNone(result['snapshot_caminho']); self.assert_sem_emissao(result)

    def test_url_e_tls_recusados(self):
        for url, tls in [('http://www.ispdados.rj.gov.br/Arquivos/BaseMunicipioMensal.csv', True),
                         ('https://example.invalid/arquivo.csv', True),
                         (p.URL_FONTE_CSV+'?x=1', True), (p.URL_FONTE_CSV, False)]:
            with self.subTest(url=url,tls=tls):
                result = self.coletar(Resposta(self.body,url=url,tls=tls))
                self.assertEqual(result['estado'], 'falha_coleta')
                self.assertIsNone(result['snapshot_caminho']); self.assert_sem_emissao(result)

    def test_falha_conexao_certificado_e_timeout_sem_retry(self):
        for error in (ConnectionError('FICTICIO'), ssl.SSLCertVerificationError('FICTICIO'), TimeoutError('FICTICIO')):
            with self.subTest(error=error):
                before = len(self.calls); result = self.coletar(error=error)
                self.assertEqual(result['codigo'], 'erro_transporte')
                self.assertEqual(len(self.calls)-before, 1)
                self.assertIsNone(result['fonte_observada_em']); self.assert_sem_emissao(result)

    def test_headers_recusados_antes_do_corpo(self):
        cases = [[('Content-Type', 'text/html')], [('Content-Type', 'application/json')],
                 [('Content-Encoding', 'gzip')], [('Content-Length', '-1')],
                 [('Content-Length', '1, 1')], [('Content-Length','1'), ('Content-Length','1')],
                 [('Content-Length',str(50*1024*1024+1))]]
        for headers in cases:
            with self.subTest(headers=headers):
                response = Resposta(self.body,headers=headers); result = self.coletar(response)
                self.assertEqual(result['estado'], 'falha_coleta')
                self.assertEqual(response.leituras, 0); self.assertIsNone(result['snapshot_caminho'])

    def test_ausencia_headers_aceita_somente_csv_valido(self):
        result = self.coletar(Resposta(self.body,headers=[]))
        self.assertEqual(result['estado'], 'coleta_validada')
        proof, _, _ = self.documentos(result)
        self.assertIsNone(proof['bytes_declarados'])
        self.assertEqual(proof['cabecalhos_resposta']['date'], [])
        for body in (b'<html>FICTICIO</html>', b'{"ficticio":true}'):
            result = self.coletar(Resposta(body, headers=[]))
            self.assertEqual(result['estado'], 'falha_validacao')
            self.assertEqual(Path(result['snapshot_caminho']).read_bytes(), body)
            self.assert_sem_emissao(result)

    def test_vazio_tamanho_divergente_e_limite_stream_sem_snapshot(self):
        for response in (Resposta(b''), Resposta(self.body, headers=[('Content-Length','1')])):
            result = self.coletar(response)
            self.assertEqual(result['estado'], 'falha_coleta'); self.assertIsNone(result['snapshot_caminho'])
            proof, _, _ = self.documentos(result)
            self.assertIn('diagnostico_parcial', proof)
        with patch.object(p, 'LIMITE_COLETA_BYTES', 10):
            result = self.coletar(Resposta(self.body, headers=[]))
        self.assertEqual(result['codigo'], 'limite_bytes_excedido')
        self.assertIsNone(result['snapshot_caminho'])

    def test_interrupcao_e_timeout_leitura_isolam_parcial(self):
        body = b'X'*(p.BLOCO_COLETA+20)
        for error in (IncompleteRead(b'PARCIAL'), TimeoutError('FICTICIO')):
            def interromper(n):
                if n==2:raise error
            result = self.coletar(Resposta(body,leitura=interromper))
            proof, _, _ = self.documentos(result)
            self.assertEqual(result['codigo'], 'leitura_interrompida')
            self.assertFalse(proof['corpo_completo']); self.assertIsNone(result['snapshot_caminho'])
            diagnostic = self.dados/proof['diagnostico_parcial']['caminho']
            self.assertIn('.pendentes', diagnostic.parts)
            self.assertEqual(diagnostic.read_bytes(), body[:p.BLOCO_COLETA])

    def test_orcamento_apos_io_e_regressao_dos_relogios(self):
        def exceder(n):self.clock.avancar(61)
        result = self.coletar(Resposta(self.body,leitura=exceder))
        self.assertEqual(result['codigo'], 'orcamento_excedido'); self.assert_sem_emissao(result)
        def regredir(n):self.clock.agora -= timedelta(seconds=1)
        result = self.coletar(Resposta(self.body,leitura=regredir))
        self.assertEqual(result['codigo'], 'relogio_regrediu')
        def regredir_ns(n):self.clock.ns -= 1
        result = self.coletar(Resposta(self.body,leitura=regredir_ns))
        self.assertEqual(result['codigo'], 'relogio_regrediu')

    def test_observacao_e_conclusao_corpo_nao_date_servidor(self):
        def avancar(n):self.clock.avancar(1)
        result = self.coletar(Resposta(self.body,headers=[('Date','Fri, 01 Jan 1999 00:00:00 GMT'),
            ('Last-Modified','Fri, 01 Jan 1999 00:00:00 GMT'), ('ETag','"FICTICIO"'),
            ('Set-Cookie','SEGREDO_NAO_PERSISTIR')],leitura=avancar))
        proof, _, _ = self.documentos(result)
        self.assertEqual(result['fonte_observada_em'], '2026-12-10T15:00:02+00:00')
        self.assertEqual(proof['cabecalhos_resposta']['etag'], ['"FICTICIO"'])
        self.assertNotIn('set-cookie', proof['cabecalhos_resposta'])
        self.assertEqual(result['estado'], 'coleta_validada')

    def test_virada_local_na_conclusao_nao_desloca_horizonte(self):
        self.clock.agora = datetime(2027,1,1,2,59,50,tzinfo=timezone.utc)
        def avancar(n):
            if n==1:self.clock.avancar(20)
        result = self.coletar(Resposta(self.body,leitura=avancar))
        proof, _, _ = self.documentos(result)
        self.assertEqual(proof['competencia_emissao'], '2026-12')
        self.assertEqual(proof['mes_alvo_planejado'], '2027-01')
        self.assertFalse(result['criterios_disponibilidade_atendidos']); self.assert_sem_emissao(result)

    def test_virada_durante_persistencia_rejeita_antes_de_publicar(self):
        self.clock.agora = datetime(2027,1,1,2,59,50,tzinfo=timezone.utc)
        save = p._salvar_json
        def gravar(path,data):
            save(path,data)
            if path.name=='manifesto.json':self.clock.avancar(20)
        with patch.object(p,'_salvar_json',side_effect=gravar):result = self.coletar()
        proof, events, _ = self.documentos(result)
        self.assertEqual(result['codigo'], 'janela_expirada_na_confirmacao')
        self.assertFalse(proof['resultado']['criterios_disponibilidade_atendidos'])
        self.assertFalse(events['eventos'][0]['criterios_disponibilidade_atendidos'])

    def test_csv_antigo_futuro_lacuna_contagem_e_fase_invalidas(self):
        cases = [(linhas_csv('2026-10'),'aguardando_dados'), (linhas_csv('2026-12'),'falha_validacao')]
        rows = linhas_csv(); rows.pop(40); cases.append((rows,'falha_validacao'))
        for campo, valor in [('roubo_rua','-1'), ('fase','9')]:
            rows = linhas_csv(); rows[-1][campo]=valor; cases.append((rows,'falha_validacao'))
        for rows, estado in cases:
            escrever_csv(self.csv,rows); result = self.coletar(Resposta(self.csv.read_bytes()))
            self.assertEqual(result['estado'], estado); self.assert_sem_emissao(result)

    def test_falha_disco_ou_corrupcao_prova_nao_confirmam(self):
        save = p._salvar_json
        def falhar(path,data):
            if path.name=='manifesto.json':raise OSError('DISCO FICTICIO')
            save(path,data)
        with patch.object(p,'_salvar_json',side_effect=falhar), self.assertRaises(OSError):self.coletar()
        self.assertEqual(list((self.dados/'local/execucoes').iterdir()), [])
        self.assertFalse((self.dados/'local/recepcao.lock').exists())
        def adulterar(path,data):
            save(path,data)
            if path.name=='manifesto.json':(path.parent/'coleta.json').write_bytes(b'ADULTERACAO FICTICIA')
        with patch.object(p,'_salvar_json',side_effect=adulterar), self.assertRaises(p.ErroIntegridade):self.coletar()
        self.assertEqual(list((self.dados/'local/execucoes').iterdir()), [])

    def test_hash_snapshot_corrompido_e_hash_recebido_divergente(self):
        first = self.coletar(); snapshot = Path(first['snapshot_caminho'])
        snapshot.write_bytes(b'CORRUPCAO FICTICIA')
        with self.assertRaises(p.ErroIntegridade):self.coletar()
        self.assertEqual(snapshot.read_bytes(), b'CORRUPCAO FICTICIA')
        self.dados = self.root/'outros_dados'
        copy = p._copiar
        def divergente(source,dest):copy(source,dest); return '0'*64
        with patch.object(p,'_copiar',side_effect=divergente), self.assertRaises(p.ErroIntegridade):self.coletar()
        self.assertEqual(list((self.dados/'raw/snapshots').iterdir()), [])

    def test_trava_unica_e_trava_alheia_preservada(self):
        local = self.dados/'local'; local.mkdir(parents=True)
        lock = local/'recepcao.lock'; lock.write_text('ALHEIA')
        with self.assertRaises(FileExistsError):self.coletar()
        self.assertEqual(lock.read_text(), 'ALHEIA'); self.assertEqual(self.calls, [])
        lock.unlink()
        with patch.object(p,'_sessao',wraps=p._sessao) as session:
            self.coletar(); self.assertEqual(session.call_count, 1)

    def test_rota_manual_recusa_json_autodeclarado_direto(self):
        evidence = self.root/'ficticio.json'
        escrever_evidencia(evidence,self.csv,tipo='coleta_https_direta')
        result = p.receber_csv(self.csv,self.dados,recebido_em=self.clock.agora,evidencia=evidence)
        self.assertEqual(result['evidencia_validacao']['estado'],'rejeitada')
        self.assertFalse(result['disponibilidade_prospectiva_comprovada'])

    def test_adapter_configura_tls_get_sem_proxy_redirect_cookies_ou_rede(self):
        response = Resposta(self.body)
        with patch.object(p,'build_opener') as builder:
            builder.return_value.open.return_value = response
            self.assertIs(p._abrir_https(timeout=15), response)
            request = builder.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,p.URL_FONTE_CSV); self.assertEqual(request.get_method(),'GET')
            self.assertEqual(request.get_header('Accept-encoding'),'identity')
            self.assertIsNone(request.get_header('Authorization')); self.assertIsNone(request.get_header('Cookie'))
            proxy, https, redirect = builder.call_args.args
            self.assertEqual(proxy.proxies,{})
            self.assertTrue(https._context.check_hostname)
            self.assertEqual(https._context.verify_mode,ssl.CERT_REQUIRED)
            self.assertIsNone(redirect.redirect_request(None,None,302,'',{},'https://example.invalid'))
        with patch.object(p,'ssl') as mocked:
            mocked.CERT_REQUIRED = ssl.CERT_REQUIRED
            mocked.create_default_context.return_value.check_hostname = False
            with self.assertRaises(p.ErroValidacao):p._abrir_https(timeout=15)

    def test_cli_encaminha_coleta_e_recusa_opcoes_incompativeis_sem_rede(self):
        with patch.object(cli,'coletar_csv_fonte',return_value={'estado':'coleta_validada'}) as collect:
            with patch('sys.argv',['comando','--coletar-fonte','--dados',str(self.dados)]), patch('sys.stdout',new_callable=io.StringIO):
                self.assertEqual(cli.main(),0)
            collect.assert_called_once_with(self.dados)
        for args in [[], ['arquivo.csv','--coletar-fonte'], ['--coletar-fonte','--evidencia','arquivo.json'],
                     ['--coletar-fonte','--origem-declarada','X'], ['--coletar-fonte','--url','https://example.invalid'],
                     ['--coletar-fonte','--observado-em','2020-01-01']]:
            with self.subTest(args=args), patch('sys.argv',['comando']+args), patch('sys.stderr',new_callable=io.StringIO):
                with self.assertRaises(SystemExit) as caught:cli.main()
                self.assertEqual(caught.exception.code,2)


if __name__=='__main__':unittest.main()
