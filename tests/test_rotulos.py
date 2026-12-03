"""Rótulos totalmente fictícios; rede proibida e armazenamento temporário."""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.predicao_seguranca_rio import persistencia as p, __main__ as cli
from fixtures_recepcao import escrever_csv, linhas_csv
from test_coleta import Resposta, Relogio


class RotulosTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.dados=self.root/'dados';self.source=self.root/'ficticio.csv'
        self.clock=Relogio();self.clock.agora=datetime(2026,10,18,15,tzinfo=timezone.utc)
        self.now=lambda:self.clock.agora
        network=patch('socket.create_connection',side_effect=AssertionError('REDE PROIBIDA'))
        network.start();self.addCleanup(network.stop)
        self._coletar(linhas_csv('2026-09'))
        coleta=next((self.dados/'local/execucoes').iterdir()).name
        self.clock.avancar(1)  # Emissão estritamente posterior à coleta sintética de entrada.
        self.emissao=p.emitir_previsao(self.dados,coleta,relogio=self.now,raiz_sintetica=self.dados)
        self.emission_folder=Path(self.emissao['execucao_caminho'])
        self.frozen={f.name:f.read_bytes() for f in self.emission_folder.iterdir()}

    def _coletar(self,rows):
        escrever_csv(self.source,rows)
        response=Resposta(self.source.read_bytes())
        return p.coletar_csv_fonte(self.dados,_transporte=lambda **kw:response,
            relogio=self.now,monotono=lambda:self.clock.ns)

    def coleta(self,valor='2400',fase='2',dia=20,mes=12,ano=2026,rows=None):
        self.clock.agora=datetime(ano,mes,dia,15,tzinfo=timezone.utc)
        if rows is None:
            rows=linhas_csv('2026-11');rows[-1].update(roubo_rua=str(valor),fase=str(fase))
        return self._coletar(rows)

    def observar(self,corte=None):
        return p.observar_rotulos(self.dados,self.emissao['emissao_id'],
            corte=corte or self.clock.agora,relogio=self.now,raiz_sintetica=self.dados)

    def eventos(self,result):
        return json.loads((Path(result['execucao_caminho'])/'eventos.json').read_text(encoding='utf-8'))['eventos']

    def decisoes(self,result):return [e['decisao'] for e in self.eventos(result)[1:]]

    def rehash(self,folder):
        path=folder/'manifesto.json';data=json.loads(path.read_text(encoding='utf-8'))
        data['arquivos_sha256']={name:p.sha256(folder/name) for name in data['arquivos_sha256']}
        path.write_text(json.dumps(data),encoding='utf-8')
        path=folder/'confirmacao.json'
        if path.exists():
            data=json.loads(path.read_text(encoding='utf-8'));data['manifesto_sha256']=p.sha256(folder/'manifesto.json')
            path.write_text(json.dumps(data),encoding='utf-8')

    def test_fase3_congelada_e_revisoes_sem_metricas_ou_mudar_emissao(self):
        self.coleta();first=self.observar()
        self.assertEqual(first['provisoria']['valor'],2400);self.assertIsNone(first['principal'])
        self.coleta(2420,3,dia=20,mes=1,ano=2027);second=self.observar()
        principal=second['principal']
        self.coleta(2430,3,dia=21,mes=1,ano=2027);third=self.observar()
        self.assertEqual(third['principal'],principal)
        revision=self.decisoes(third)[0]
        self.assertEqual(revision['classificacao'],'revisao_posterior')
        self.assertEqual(revision['delta_principal'],10)
        self.assertFalse(third['metricas_calculadas']);self.assertFalse(third['observacao_realizada'])
        self.assertFalse(third['emissao_realizada'])
        self.assertEqual(self.frozen,{f.name:f.read_bytes() for f in self.emission_folder.iterdir()})

    def test_mesma_coleta_e_nova_coleta_identica_nao_duplicam(self):
        self.coleta();first=self.observar();again=self.observar()
        self.assertEqual(again['novas_classificacoes'],0)
        self.coleta(dia=21);third=self.observar()
        self.assertEqual(self.decisoes(third)[0]['classificacao'],'reobservacao')
        self.assertEqual(third['provisoria'],first['provisoria'])
        self.assertEqual(self.observar()['novas_classificacoes'],0)

    def test_mudanca_fora_do_alvo_nao_e_revisao(self):
        self.coleta();first=self.observar()
        rows=linhas_csv('2026-11');rows[-1].update(roubo_rua='2400',fase='2');rows[10]['roubo_rua']='999'
        self.coleta(dia=21,rows=rows);second=self.observar()
        self.assertEqual(self.decisoes(second)[0]['classificacao'],'reobservacao')
        self.assertEqual(second['provisoria'],first['provisoria'])

    def test_fase3_direto_e_regressao_nao_criam_provisoria(self):
        self.coleta(fase=3);first=self.observar()
        self.assertIsNone(first['provisoria']);self.assertIsNotNone(first['principal'])
        self.coleta(fase=2,dia=21);second=self.observar()
        self.assertEqual(self.decisoes(second)[0]['codigo'],'fase_regressiva')
        self.assertIsNone(second['provisoria']);self.assertEqual(second['principal'],first['principal'])

    def test_mudanca_de_fase_com_valor_igual_cria_principal(self):
        self.coleta();first=self.observar();self.coleta(fase=3,dia=21);second=self.observar()
        self.assertNotEqual(first['provisoria']['observacao_id'],second['principal']['observacao_id'])
        self.assertEqual(second['principal']['valor'],2400)

    def test_revisao_provisoria_preserva_primeira_referencia(self):
        self.coleta();first=self.observar();self.coleta(2410,dia=21);second=self.observar()
        self.assertEqual(second['provisoria'],first['provisoria'])
        self.assertEqual(self.decisoes(second)[0]['classificacao'],'revisao_provisoria')

    def test_retorno_ao_valor_antigo_cria_observacao_distinta(self):
        self.coleta(fase=3);first=self.observar()
        self.coleta(2410,3,dia=21);second=self.observar()
        self.coleta(2400,3,dia=22);third=self.observar()
        decision=self.decisoes(third)[0]
        self.assertEqual(decision['classificacao'],'revisao_posterior');self.assertEqual(decision['delta_principal'],0)
        self.assertNotEqual(decision['observacao_id'],first['principal']['observacao_id'])
        self.assertEqual(third['principal'],first['principal'])

    def test_zero_explicito_e_ausencia_nao_confundidos(self):
        self.coleta(rows=linhas_csv('2026-10'));first=self.observar()
        self.assertIsNone(first['principal']);self.assertIsNone(first['provisoria'])
        self.assertTrue(any(d['codigo']=='alvo_ausente' for d in self.decisoes(first)))
        self.coleta(0,3,dia=21);second=self.observar();self.assertEqual(second['principal']['valor'],0)

    def test_contagens_fases_e_estrutura_invalidas_geram_ocorrencias(self):
        cases=[('roubo_rua','NaN'),('roubo_rua','-1'),('fase','9')]
        for day,(field,value) in enumerate(cases,20):
            rows=linhas_csv('2026-11');rows[-1][field]=value
            self.coleta(dia=day,rows=rows)
        rows=linhas_csv('2026-11');rows.append(rows[-1].copy());self.coleta(dia=24,rows=rows)
        result=self.observar()
        self.assertIsNone(result['principal']);self.assertIsNone(result['provisoria'])
        self.assertTrue(any(d['codigo']=='chave_duplicada' for d in self.decisoes(result)))

    def test_csv_posterior_e_historico_curto_servem_para_rotulo(self):
        rows=linhas_csv('2027-01');rows[154].update(roubo_rua='2400',fase='3')
        # Jan/2014..Nov/2026 tem 155 linhas; o alvo não é o último mês.
        self.coleta(dia=20,mes=1,ano=2027,rows=rows)
        result=self.observar();self.assertEqual(result['principal']['valor'],2400)
        self.assertEqual(result['principal']['fase'],3)
        rows=[dict(fmun_cod='3304557',ano='2026',mes='11',roubo_rua='2400',fase='3')]
        self.coleta(dia=21,mes=1,ano=2027,rows=rows)
        second=self.observar();self.assertEqual(self.decisoes(second)[0]['classificacao'],'reobservacao')

    def test_mes_encerrado_no_fuso_local(self):
        self.clock.agora=datetime(2026,12,1,2,59,59,tzinfo=timezone.utc)
        rows=linhas_csv('2026-11');rows[-1]['fase']='3';self._coletar(rows)
        first=self.observar();self.assertIsNone(first['principal'])
        self.assertTrue(any(d['codigo']=='mes_nao_encerrado' for d in self.decisoes(first)))
        self.clock.avancar(2);self._coletar(rows)
        second=self.observar();self.assertIsNotNone(second['principal'])

    def test_lote_ordenado_por_observacao_e_corte_rastreavel(self):
        late=self.coleta(2420,3,dia=22);early=self.coleta(2410,3,dia=20)
        self.clock.agora=datetime(2026,12,23,15,tzinfo=timezone.utc)
        result=self.observar();self.assertEqual(result['principal']['valor'],2410)
        header=self.eventos(result)[0]
        self.assertIn(late['run_id'],header['coletas_incluidas']);self.assertIn(early['run_id'],header['coletas_incluidas'])
        decisions=[d for d in self.decisoes(result) if d['codigo']=='rotulo_elegivel']
        self.assertEqual([d['coleta_id'] for d in decisions],[early['run_id'],late['run_id']])

    def test_empate_de_horario_usa_identidade_lexical(self):
        first=self.coleta(2410,3);second=self.coleta(2420,3)
        result=self.observar()
        expected=2410 if first['run_id']<second['run_id'] else 2420
        self.assertEqual(result['principal']['valor'],expected)

    def test_corte_adianta_coletas_posteriores_sem_renovar_instante(self):
        first=self.coleta(2410,3,dia=20);second=self.coleta(2420,3,dia=22)
        result=self.observar(corte=datetime(2026,12,21,15,tzinfo=timezone.utc))
        self.assertEqual(result['principal']['coleta_id'],first['run_id'])
        self.assertIn(second['run_id'],self.eventos(result)[0]['coletas_apos_corte'])
        self.assertEqual(result['principal']['observado_em_fonte'],'2026-12-20T15:00:00+00:00')

    def test_historico_descoberto_depois_nao_troca_principal(self):
        old=self.coleta(2300,3,dia=19);folder=Path(old['execucao_caminho'])
        hidden=self.root/'guardada';assert hidden.resolve().is_relative_to(self.root.resolve())
        folder.rename(hidden)
        self.coleta(2400,3,dia=20);first=self.observar()
        assert folder.resolve().is_relative_to(self.root.resolve());hidden.rename(folder)
        second=self.observar()
        self.assertEqual(second['principal'],first['principal'])
        self.assertEqual(self.decisoes(second)[0]['classificacao'],'observacao_historica_tardia')

    def test_desaparecimento_e_regressao_preservam_estado_aceito(self):
        self.coleta(fase=3);first=self.observar()
        self.coleta(dia=21,rows=linhas_csv('2026-10'));second=self.observar()
        self.coleta(2200,2,dia=22);third=self.observar()
        self.coleta(2400,3,dia=23);fourth=self.observar()
        self.assertEqual(fourth['principal'],first['principal'])
        self.assertEqual(self.decisoes(fourth)[0]['classificacao'],'reobservacao')
        self.assertEqual(second['estado'],'principal_congelada');self.assertEqual(third['estado'],'principal_congelada')

    def test_queda_antes_publicacao_e_retentativa(self):
        self.coleta(fase=3)
        with patch.object(p,'_confirmar',side_effect=OSError('FALHA FICTICIA')),self.assertRaises(OSError):self.observar()
        result=self.observar();self.assertEqual(result['principal']['valor'],2400)
        self.assertEqual(self.observar()['novas_classificacoes'],0)

    def test_resposta_perdida_apos_confirmacao_nao_duplica(self):
        self.coleta(fase=3);publish=p._publicar_registro_emissao
        def perder(*args,**kwargs):publish(*args,**kwargs);raise OSError('RESPOSTA PERDIDA')
        with patch.object(p,'_publicar_registro_emissao',side_effect=perder),self.assertRaises(OSError):self.observar()
        result=self.observar();self.assertEqual(result['novas_classificacoes'],0)
        self.assertEqual(result['principal']['valor'],2400)

    def test_falta_confirmacao_ou_corrupcao_bloqueia_processamento(self):
        self.coleta(fase=3);result=self.observar();folder=Path(result['execucao_caminho'])
        marker=folder/'confirmacao.json';saved=marker.read_bytes();marker.unlink()
        with self.assertRaises(p.ErroIntegridade):self.observar()
        marker.write_bytes(saved);(folder/'eventos.json').write_bytes(b'CORRUPCAO')
        with self.assertRaises(p.ErroIntegridade):self.observar()

    def test_principal_contraditoria_mesmo_com_hashes_atualizados_bloqueia(self):
        self.coleta(fase=3);result=self.observar();folder=Path(result['execucao_caminho'])
        path=folder/'eventos.json';data=json.loads(path.read_text(encoding='utf-8'))
        data['eventos'][0]['estado_final']['principal']['valor']=999
        path.write_text(json.dumps(data),encoding='utf-8');self.rehash(folder)
        with self.assertRaises(p.ErroIntegridade):self.observar()

    def test_trava_alheia_e_compartilhamento_com_emissao(self):
        self.coleta();lock=self.dados/'local/recepcao.lock';lock.write_text('ALHEIA')
        with self.assertRaises(FileExistsError):self.observar()
        self.assertEqual(lock.read_text(),'ALHEIA');lock.unlink()
        self.observar()
        queried=p.consultar_emissao(self.dados,self.emissao['emissao_id'])
        self.assertEqual(queried['previsao_bruta'],self.emissao['previsao_bruta'])

    def test_relogios_corte_futuro_e_isolamento(self):
        self.coleta()
        for corte in (self.clock.agora+timedelta(days=1),self.clock.agora.replace(tzinfo=None)):
            with self.assertRaises(ValueError):self.observar(corte=corte)
        with self.assertRaises(ValueError):
            p.observar_rotulos(self.dados,self.emissao['emissao_id'],corte=self.clock.agora,relogio=self.now)
        self.clock.agora=self.clock.agora.replace(tzinfo=None)
        with self.assertRaises(ValueError):self.observar()

    def test_csv_corrompido_e_referencia_de_emissao_impedem_observacao(self):
        selected=self.coleta(fase=3);Path(selected['snapshot_caminho']).write_bytes(b'CORRUPCAO')
        with self.assertRaises(p.ErroIntegridade):self.observar()

    def test_transporte_falho_nao_fornece_rotulo(self):
        self.clock.agora=datetime(2026,12,20,15,tzinfo=timezone.utc)
        p.coletar_csv_fonte(self.dados,_transporte=lambda **kw:Resposta(b'',status=503),
            relogio=self.now,monotono=lambda:self.clock.ns)
        result=self.observar();self.assertIsNone(result['principal'])
        self.assertTrue(any(d['codigo']=='transporte_nao_elegivel' for d in self.decisoes(result)))

    def test_cli_encaminha_sem_executar_observacao_real(self):
        args=['cmd','--observar-rotulos','emissao_ficticia','--corte','2027-01-01T12:00:00Z','--dados',str(self.dados)]
        with patch.object(cli,'observar_rotulos',return_value={'estado':'FICTICIO'}) as observe:
            with patch('sys.argv',args),patch('sys.stdout',new_callable=io.StringIO):self.assertEqual(cli.main(),0)
            observe.assert_called_once_with(self.dados,'emissao_ficticia',corte='2027-01-01T12:00:00Z')
        for args in [['--observar-rotulos','X'],['--corte','2027-01-01'],
                     ['--observar-rotulos','X','--corte','Y','--coletar-fonte']]:
            with patch('sys.argv',['cmd']+args),patch('sys.stderr',new_callable=io.StringIO),self.assertRaises(SystemExit):cli.main()

    def test_fluxo_nao_recalcula_previsao_nem_metricas(self):
        self.coleta(fase=3)
        with (patch.object(p,'calcular_emissao',side_effect=AssertionError('NAO CALCULAR')),
              patch.object(p,'emitir_previsao',side_effect=AssertionError('NAO EMITIR'))):
            result=self.observar()
        text=json.dumps(self.eventos(result))
        for name in ('previsao_bruta','escala_mase_na_emissao','MAE','RMSE','viés'):
            self.assertNotIn(name,text)
        self.assertFalse(result['metricas_calculadas'])

    def test_escritor_concorrente_e_regressao_de_relogio(self):
        self.coleta(fase=3);save=p._salvar_json
        def competir(path,data):
            if path.name=='eventos.json':
                with self.assertRaises(FileExistsError):self.observar()
            return save(path,data)
        with patch.object(p,'_salvar_json',side_effect=competir):self.observar()
        def regredir(path,data):
            save(path,data)
            if path.name=='manifesto.json':self.clock.avancar(-1)
        with patch.object(p,'_salvar_json',side_effect=regredir),self.assertRaises(ValueError):self.observar()

    def test_coleta_sintetica_nao_promovida_e_anterior_a_emissao_identificada(self):
        selected=self.coleta(fase=3)
        with self.assertRaises(ValueError):
            p._coleta_integra(self.dados,selected['run_id'],self.clock.agora,'real')
        result=self.observar()
        self.assertTrue(any(d['codigo']=='anterior_a_emissao' for d in self.decisoes(result)))


if __name__=='__main__':unittest.main()
