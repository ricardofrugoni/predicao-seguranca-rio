"""Fixtures temporárias; nenhuma coleta ou emissão real e nenhuma dependência do SDD."""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from src.predicao_seguranca_rio import persistencia as p, previsao as regras, __main__ as cli
from fixtures_recepcao import escrever_csv, linhas_csv
from test_coleta import Resposta, Relogio


class EmissaoTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.dados=self.root/'dados'
        self.clock=Relogio();self.source=self.root/'ficticio.csv';escrever_csv(self.source)
        self.now=lambda:self.clock.agora
        self.network=patch('socket.create_connection',side_effect=AssertionError('REDE PROIBIDA'))
        self.network.start();self.addCleanup(self.network.stop)
        self.coleta=self.coletar()

    def coletar(self,rows=None):
        if rows is not None:escrever_csv(self.source,rows)
        response=Resposta(self.source.read_bytes())
        return p.coletar_csv_fonte(self.dados,_transporte=lambda **kwargs:response,
            relogio=self.now,monotono=lambda:self.clock.ns)

    def emitir(self,coleta=None):
        return p.emitir_previsao(self.dados,(coleta or self.coleta)['run_id'],
            relogio=self.now,raiz_sintetica=self.dados)

    def eventos(self,result):
        return json.loads((Path(result['execucao_caminho'])/'eventos.json').read_text(encoding='utf-8'))['eventos']

    def alterar_json(self,path,mutate):
        data=json.loads(path.read_text(encoding='utf-8'));mutate(data)
        path.write_text(json.dumps(data,allow_nan=False),encoding='utf-8')

    def rehash(self,folder):
        manifest=folder/'manifesto.json'
        def modify(data):
            for name in data['arquivos_sha256']:data['arquivos_sha256'][name]=p.sha256(folder/name)
        self.alterar_json(manifest,modify)
        if (folder/'confirmacao.json').exists():
            self.alterar_json(folder/'confirmacao.json',lambda d:d.update(manifesto_sha256=p.sha256(manifest)))

    def test_receita_escala_referencia_vinculos_e_ambiente(self):
        result=self.emitir()
        self.assertEqual(result['previsao_bruta'],254.0)
        self.assertEqual(result['referencia_sazonal_bruta'],244.0)
        self.assertEqual(result['escala_mase_na_emissao'],12.0)
        self.assertEqual(result['ambiente'],'sintetico')
        self.assertEqual(result['estado'],'emissao_sintetica')
        self.assertFalse(result['emissao_realizada']);self.assertFalse(result['emissao_realizada_nesta_tentativa'])
        folder=Path(result['execucao_caminho'])
        manifest=json.loads((folder/'manifesto.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['schema_version'],'1.3')
        self.assertGreaterEqual(len(manifest['referencias_sha256']),4)
        self.assertTrue((folder/'confirmacao.json').exists())
        self.assertEqual(p.consultar_emissao(self.dados,result['emissao_id'])['previsao_bruta'],254.0)
        self.assertFalse((self.dados/'local/recepcao.lock').exists())

    def test_identidade_canonica_e_chave_estrita(self):
        key=regras.chave_emissao('2026-12')
        self.assertEqual(regras.identificar_emissao(key),regras.identificar_emissao(dict(reversed(list(key.items())))))
        self.assertNotEqual(regras.identificar_emissao(key),regras.identificar_emissao(regras.chave_emissao('2027-01')))
        for extra in ({'snapshot':'x'},{'horizonte':2.0},{'configuracao_id':'outra'}, {'mes_alvo':'2027-02'}):
            with self.subTest(extra=extra),self.assertRaises(regras.ErroValidacao):
                regras.identificar_emissao(dict(key,**extra))

    def test_repeticao_mesma_coleta_e_nova_observacao_sem_recalculo(self):
        first=self.emitir();folder=Path(first['execucao_caminho'])
        frozen={f.name:f.read_bytes() for f in folder.iterdir()}
        second_coleta=self.coletar()
        with patch.object(p,'calcular_emissao',side_effect=AssertionError('NAO RECALCULAR')):
            for selected in (self.coleta,second_coleta):
                result=self.emitir(selected)
                self.assertEqual(result['estado'],'duplicada_sem_nova_emissao')
                self.assertEqual(result['emissao_id'],first['emissao_id'])
                self.assertFalse(result['emissao_realizada_nesta_tentativa'])
        self.assertEqual(frozen,{f.name:f.read_bytes() for f in folder.iterdir()})

    def test_revisao_origem_e_prefixo_preserva_e_nao_duplica_ocorrencia(self):
        first=self.emitir();rows=linhas_csv();rows[-1]['roubo_rua']='999';rows[-1]['fase']='2'
        revised=self.coletar(rows)
        second=self.emitir(revised);third=self.emitir(revised)
        changes=[e for e in self.eventos(second) if e['tipo']=='entrada_divergente_da_emissao']
        self.assertEqual(len(changes),1)
        self.assertEqual(changes[0]['snapshot_original_sha256'],first['snapshot_entrada_sha256'])
        self.assertFalse(any(e['tipo']=='entrada_divergente_da_emissao' for e in self.eventos(third)))
        self.assertEqual(second['previsao_bruta'],254.0)
        rows=linhas_csv();rows[30]['roubo_rua']='999'
        prefix=self.coletar(rows);fourth=self.emitir(prefix)
        self.assertTrue(any(e['tipo']=='entrada_divergente_da_emissao' for e in self.eventos(fourth)))
        original=self.eventos(first)[0]
        self.assertEqual(original['escala_mase_na_emissao'],12.0)

    def test_revisao_antes_primeira_emissao_e_selecao_explicita(self):
        rows=linhas_csv();rows[-1]['roubo_rua']='999'
        revised=self.coletar(rows);result=self.emitir(revised)
        self.assertEqual(result['previsao_bruta'],999.0)
        self.assertEqual(result['coleta_run_id'],revised['run_id'])

    def test_mesma_revisao_reobservada_e_retorno_ao_valor_original(self):
        first=self.emitir();self.clock.avancar(1)
        rows=linhas_csv();rows[-1]['roubo_rua']='999'
        revised=self.coletar(rows);second=self.emitir(revised)
        self.clock.avancar(1)
        same=self.emitir(self.coletar(rows))
        self.assertFalse(any(e['tipo']=='entrada_divergente_da_emissao' for e in self.eventos(same)))
        self.clock.avancar(1)
        returned=self.emitir(self.coletar(linhas_csv()))
        changes=[e for e in self.eventos(returned) if e['tipo']=='entrada_divergente_da_emissao']
        self.assertEqual(len(changes),1)
        self.assertEqual(changes[0]['snapshot_novo_sha256'],first['snapshot_entrada_sha256'])
        self.assertEqual(changes[0]['ordem_revisao'],2)
        self.assertNotEqual(changes[0]['snapshot_anterior_sha256'],changes[0]['snapshot_novo_sha256'])

    def test_nova_entrada_invalida_nao_altera_emissao_confirmada(self):
        first=self.emitir()
        rows=linhas_csv();rows[-1]['fase']='9'
        result=self.emitir(self.coletar(rows))
        self.assertEqual(result['estado'],'duplicada_sem_nova_emissao')
        self.assertIn('entrada_nova_nao_elegivel',self.eventos(result)[0])
        self.assertEqual(result['previsao_bruta'],first['previsao_bruta'])

    def test_escritor_concorrente_encontra_trava_e_nao_emite(self):
        calculate=p.calcular_emissao
        def disputar(*args):
            with self.assertRaises(FileExistsError):self.emitir()
            return calculate(*args)
        with patch.object(p,'calcular_emissao',side_effect=disputar):first=self.emitir()
        self.assertEqual(self.emitir()['emissao_id'],first['emissao_id'])

    def test_regressao_apos_avanco_ainda_dentro_da_janela(self):
        calls=0
        def relogio():
            nonlocal calls
            calls+=1
            return self.clock.agora+timedelta(seconds={1:0,2:10,3:5}.get(calls,5))
        with self.assertRaises(regras.ErroValidacao):
            p.emitir_previsao(self.dados,self.coleta['run_id'],relogio=relogio,raiz_sintetica=self.dados)

    def test_escala_zero_sem_epsilon(self):
        rows=linhas_csv()
        for row in rows:row['roubo_rua']='100'
        result=self.emitir(self.coletar(rows))
        self.assertIsNone(result['escala_mase_na_emissao'])
        self.assertEqual(result['motivo_escala'],'escala_zero')

    def test_sem_raiz_temporaria_explicitamente_isolada_nao_grava(self):
        with self.assertRaises(regras.ErroValidacao):
            p.emitir_previsao(self.dados,self.coleta['run_id'],relogio=self.now)
        with self.assertRaises(regras.ErroValidacao):
            p.emitir_previsao(self.dados,self.coleta['run_id'],raiz_sintetica=self.dados)
        with patch.object(p,'_sessao',side_effect=AssertionError('NAO ABRIR SESSAO')):
            with self.assertRaises(regras.ErroValidacao):
                p.emitir_previsao(Path(tempfile.gettempdir()),self.coleta['run_id'],relogio=self.now,
                    raiz_sintetica=Path(tempfile.gettempdir()))

    def test_coleta_sintetica_nao_qualifica_ambiente_real(self):
        # Apenas verificador, sem chamar a entrada de emissão real.
        with self.assertRaises(regras.ErroValidacao):
            p._validar_coleta_emissao(self.dados,self.coleta['run_id'],self.clock.agora,'real')

    def test_falha_antes_rename_deixa_pendente_e_retentativa_unica(self):
        confirm=p._confirmar
        def fail(*args,**kwargs):raise OSError('QUEDA SINTETICA ANTES DO RENAME')
        with patch.object(p,'_confirmar',side_effect=fail),self.assertRaises(OSError):self.emitir()
        pending=list((self.dados/'local/.pendentes').iterdir())
        self.assertEqual(len(pending),1);self.assertTrue((pending[0]/'falha.json').exists())
        self.assertFalse((self.dados/'local/recepcao.lock').exists())
        result=self.emitir();repeated=self.emitir()
        self.assertEqual(result['emissao_id'],repeated['emissao_id'])

    def test_queda_apos_publicacao_confirmada_recupera_sem_calcular(self):
        publish=p._publicar_registro_emissao
        def lost(*args,**kwargs):
            publish(*args,**kwargs)
            raise OSError('RESPOSTA PERDIDA DEPOIS DA CONFIRMACAO')
        with patch.object(p,'_publicar_registro_emissao',side_effect=lost),self.assertRaises(OSError):self.emitir()
        with patch.object(p,'calcular_emissao',side_effect=AssertionError('NAO RECALCULAR')):
            result=self.emitir()
        self.assertEqual(result['estado'],'duplicada_sem_nova_emissao')

    def test_queda_entre_rename_e_confirmacao_bloqueia_chave(self):
        save=p._salvar_json
        def fail(path,data):
            if path.name=='confirmacao.json':raise OSError('QUEDA NA CONFIRMACAO')
            return save(path,data)
        with patch.object(p,'_salvar_json',side_effect=fail),self.assertRaises(OSError):self.emitir()
        with self.assertRaises(p.ErroIntegridade):self.emitir()

    def test_manifesto_corrompido_esquema_desconhecido_e_duas_emissoes(self):
        result=self.emitir();folder=Path(result['execucao_caminho'])
        manifest=folder/'manifesto.json';saved=manifest.read_bytes()
        manifest.write_bytes(b'CORRUPCAO')
        with self.assertRaises(p.ErroIntegridade):self.emitir()
        manifest.write_bytes(saved)
        self.alterar_json(manifest,lambda d:d.update(schema_version='99'))
        with self.assertRaises(p.ErroIntegridade):self.emitir()
        manifest.write_bytes(saved)
        copied=folder.parent/'emissao_copia';shutil.copytree(folder,copied)
        self.alterar_json(copied/'manifesto.json',lambda d:d.update(run_id=copied.name))
        self.alterar_json(copied/'eventos.json',lambda d:d.update(run_id=copied.name))
        self.alterar_json(copied/'confirmacao.json',lambda d:d.update(run_id=copied.name))
        self.rehash(copied)
        with self.assertRaises(p.ErroIntegridade):self.emitir()

    def test_corpo_e_referencia_corrompidos_nao_reconstroem_emissao(self):
        result=self.emitir();snapshot=Path(self.coleta['snapshot_caminho'])
        snapshot.write_bytes(b'CORROMPIDO')
        with self.assertRaises(p.ErroIntegridade):p.consultar_emissao(self.dados,result['emissao_id'])
        with self.assertRaises(p.ErroIntegridade):self.emitir()

    def test_invalida_nao_libera_chave_e_confirmacao_adulterada_bloqueia(self):
        result=self.emitir();confirmation=Path(result['execucao_caminho'])/'confirmacao.json'
        self.alterar_json(confirmation,lambda d:d.update(estado='invalidada'))
        with self.assertRaises(p.ErroIntegridade):self.emitir()
        self.alterar_json(confirmation,lambda d:d.update(estado='confirmada',verificado_utc='2027-01-02T12:00:00Z'))
        with self.assertRaises(p.ErroIntegridade):self.emitir()

    def test_sem_backfill_mas_consulta_e_repeticao_historicas_permitidas(self):
        result=self.emitir();self.clock.avancar(35*86400)
        with patch.object(p,'calcular_emissao',side_effect=AssertionError('NAO RECALCULAR')):
            repeated=self.emitir()
            queried=p.consultar_emissao(self.dados,result['emissao_id'])
        self.assertEqual(repeated['emissao_id'],queried['emissao_id'])
        other=self.root/'sem_emissao';shutil.copytree(self.dados,other)
        for folder in (other/'local/execucoes').iterdir():
            if folder.name.startswith('emissao_'):shutil.rmtree(folder)
        with self.assertRaises(regras.ErroValidacao):
            p.emitir_previsao(other,self.coleta['run_id'],relogio=self.now,raiz_sintetica=other)

    def test_origem_antiga_futura_lacuna_fase_e_contagem_nao_emitem(self):
        cases=[linhas_csv('2026-10'),linhas_csv('2026-12')]
        rows=linhas_csv();rows.pop(30);cases.append(rows)
        for field,value in [('fase','9'),('roubo_rua','NaN')]:
            rows=linhas_csv();rows[-1][field]=value;cases.append(rows)
        for rows in cases:
            selected=self.coletar(rows)
            with self.subTest(estado=selected['estado']),self.assertRaises(regras.ErroValidacao):self.emitir(selected)

    def test_coleta_futura_manual_e_travessia_recusadas(self):
        self.clock.agora-=timedelta(seconds=1)
        with self.assertRaises(regras.ErroValidacao):self.emitir()
        self.clock.agora+=timedelta(seconds=1)
        with self.assertRaises(regras.ErroValidacao):self.emitir({'run_id':'../fora'})
        manual=p.receber_csv(self.source,self.dados,recebido_em=self.clock.agora)
        with self.assertRaises(regras.ErroValidacao):self.emitir(manual)
        folder=Path(self.coleta['execucao_caminho'])
        self.alterar_json(folder/'manifesto.json',lambda d:d.update(snapshot_caminho='../fora.csv'))
        with self.assertRaises(p.ErroIntegridade):self.emitir()

    def test_trava_alheia_e_uma_sessao_por_comando(self):
        lock=self.dados/'local/recepcao.lock';lock.write_text('ALHEIA')
        with self.assertRaises(FileExistsError):self.emitir()
        self.assertEqual(lock.read_text(),'ALHEIA');lock.unlink()
        with patch.object(p,'_sessao',wraps=p._sessao) as session:
            self.emitir();self.assertEqual(session.call_count,1)

    def test_sem_fuso_regressao_e_virada_durante_gravacao(self):
        self.clock.agora=self.clock.agora.replace(tzinfo=None)
        with self.assertRaises(regras.ErroValidacao):self.emitir()
        self.clock.agora=datetime(2026,12,31,23,tzinfo=timezone.utc)
        save=p._salvar_json
        def regredir(path,data):
            save(path,data)
            if path.name=='manifesto.json':self.clock.avancar(-10)
        with patch.object(p,'_salvar_json',side_effect=regredir),self.assertRaises(regras.ErroValidacao):self.emitir()
        self.clock.agora=datetime(2027,1,1,2,59,59,tzinfo=timezone.utc)
        def virar(path,data):
            save(path,data)
            if path.name=='manifesto.json':self.clock.avancar(2)
        with patch.object(p,'_salvar_json',side_effect=virar),self.assertRaises(regras.ErroValidacao):self.emitir()

    def test_virada_apos_rename_preserva_invalida_e_bloqueia_reposicao(self):
        self.clock.agora=datetime(2027,1,1,2,59,59,tzinfo=timezone.utc)
        confirm=p._confirmar
        def virar(*args,**kwargs):
            result=confirm(*args,**kwargs);self.clock.avancar(2);return result
        with patch.object(p,'_confirmar',side_effect=virar),self.assertRaises(p.ErroIntegridade):self.emitir()
        with self.assertRaises(p.ErroIntegridade):self.emitir()

    def test_virada_durante_escrita_confirmacao_tambem_invalida(self):
        self.clock.agora=datetime(2027,1,1,2,59,59,tzinfo=timezone.utc)
        save=p._salvar_json
        def virar(path,data):
            save(path,data)
            if path.name=='confirmacao.json':self.clock.avancar(2)
        with patch.object(p,'_salvar_json',side_effect=virar),self.assertRaises(regras.ErroValidacao):self.emitir()
        with self.assertRaises(p.ErroIntegridade):self.emitir()

    def test_cli_apenas_encaminha_e_recusa_combinacoes(self):
        for flag,name,value in [('--emitir-coleta','emitir_previsao','coleta_ficticia'),
                                ('--consultar-emissao','consultar_emissao','emissao_ficticia')]:
            with patch.object(cli,name,return_value={'estado':'FICTICIO'}) as call:
                with patch('sys.argv',['cmd',flag,value,'--dados',str(self.dados)]),patch('sys.stdout',new_callable=io.StringIO):
                    self.assertEqual(cli.main(),0)
                call.assert_called_once_with(self.dados,value)
        for args in [['--emitir-coleta','X','--coletar-fonte'],
                     ['--emitir-coleta','X','--consultar-emissao','Y'],
                     ['--emitir-coleta','X','--evidencia','x.json']]:
            with patch('sys.argv',['cmd']+args),patch('sys.stderr',new_callable=io.StringIO),self.assertRaises(SystemExit):cli.main()

    def como_windows(self,folder,transformar=lambda nome:nome.replace('/','\\')):
        """Reescreve os caminhos do manifesto como um registro gravado no Windows."""
        def modify(data):
            if data.get('snapshot_caminho'):data['snapshot_caminho']=transformar(data['snapshot_caminho'])
            # Hashes coerentes com os bytes atuais, como num registro gravado de fato no Windows.
            data['referencias_sha256']={transformar(k):p.sha256(self.dados/k)
                                        for k in data.get('referencias_sha256',{})}
        self.alterar_json(folder/'manifesto.json',modify)
        self.rehash(folder)

    def test_registros_gravados_no_windows_continuam_legiveis(self):
        result=self.emitir()
        emissao=Path(result['execucao_caminho']);coleta=self.dados/'local/execucoes'/self.coleta['run_id']
        for folder in (coleta,emissao):self.como_windows(folder)
        manifest=json.loads((emissao/'manifesto.json').read_text(encoding='utf-8'))
        self.assertIn('\\',manifest['snapshot_caminho'])
        self.assertTrue(all('\\' in k for k in manifest['referencias_sha256']))
        frozen={f.name:f.read_bytes() for f in emissao.iterdir()}
        self.assertEqual(p.consultar_emissao(self.dados,result['emissao_id'])['previsao_bruta'],254.0)
        with patch.object(p,'calcular_emissao',side_effect=AssertionError('NAO RECALCULAR')):
            repeated=self.emitir()
        self.assertEqual(repeated['emissao_id'],result['emissao_id'])
        self.assertEqual({f.name:f.read_bytes() for f in emissao.iterdir()},frozen)

    def test_caminho_registrado_absoluto_ou_duplicado_e_recusado(self):
        result=self.emitir();emissao=Path(result['execucao_caminho'])
        self.como_windows(emissao,lambda nome:'C:\\dados\\'+nome.replace('/','\\'))
        with self.assertRaises(p.ErroIntegridade):p.consultar_emissao(self.dados,result['emissao_id'])
        for nome in ('C:\\x','\\x','D:x\\y'):
            with self.subTest(nome=nome),self.assertRaises(p.ErroIntegridade):p._caminho_portavel(nome)
        self.assertEqual(p._caminho_portavel('local\\execucoes\\a.json'),'local/execucoes/a.json')
        self.assertEqual(p._caminho_portavel('local/execucoes/a.json'),'local/execucoes/a.json')
        with self.assertRaises(p.ErroIntegridade):
            p._referencias_portaveis({'raw\\a.csv':'1','raw/a.csv':'1'})


if __name__=='__main__':unittest.main()
