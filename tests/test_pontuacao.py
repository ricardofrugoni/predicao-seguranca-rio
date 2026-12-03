"""Pontuação exclusivamente sintética: raízes temporárias, relógio fictício e rede bloqueada."""
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from src.predicao_seguranca_rio import persistencia as p, previsao as r, __main__ as cli
import test_rotulos as fixtures
from fixtures_recepcao import linhas_csv


class PontuacaoTests(unittest.TestCase):
    setUp=fixtures.RotulosTests.setUp
    _coletar=fixtures.RotulosTests._coletar
    coleta=fixtures.RotulosTests.coleta
    observar=fixtures.RotulosTests.observar
    eventos=fixtures.RotulosTests.eventos
    rehash=fixtures.RotulosTests.rehash

    def pontuar(self,corte=None):
        return p.pontuar_novembro(self.dados,self.emissao['emissao_id'],
            corte=corte if corte is not None else self.clock.agora,relogio=self.now,raiz_sintetica=self.dados)

    def preparar(self,valor=300,fase=3,dia=20):
        self.coleta(valor,fase,dia=dia)
        self.observar()

    def alterar(self,path,mutate):
        data=json.loads(path.read_text(encoding='utf-8'));mutate(data)
        path.write_text(json.dumps(data,allow_nan=False),encoding='utf-8')

    def oficiais(self,tipo):
        return [e['conteudo'] for folder in (self.dados/'local/execucoes').iterdir()
            for e in json.loads((folder/'eventos.json').read_text(encoding='utf-8'))['eventos'] if e['tipo']==tipo]

    def test_tres_conjuntos_fase3_congelada_ultima_revisao(self):
        self.preparar(300,2);provisoria=self.pontuar()['relatorios']['provisoria']
        self.preparar(310,2,dia=21)
        self.preparar(320,3,dia=22);principal=self.pontuar()['relatorios']['principal']
        self.preparar(330,3,dia=23);result=self.pontuar()
        reports=result['relatorios']
        self.assertEqual(reports['provisoria']['observacao_id'],provisoria['observacao_id'])
        self.assertEqual(reports['principal']['observacao_id'],principal['observacao_id'])
        self.assertNotEqual(reports['revisada']['observacao_id'],principal['observacao_id'])
        for conjunto,y in [('provisoria',300),('principal',320),('revisada',330)]:
            report=reports[conjunto];self.assertEqual(report['denominadores']['n_pontuado'],1)
            self.assertEqual(report['metricas']['ultimo_valor']['vies'],self.emissao['previsao_bruta']-y)
        self.assertEqual(self.frozen,{f.name:f.read_bytes() for f in self.emission_folder.iterdir()})
        self.assertEqual(len(self.oficiais('contribuicao_pontuacao')),3)
        self.assertFalse(result['metricas_reais_calculadas'])

    def test_sem_rotulo_nao_inventa_zero(self):
        result=self.pontuar()
        self.assertEqual(result['novas_contribuicoes'],0)
        for report in result['relatorios'].values():
            self.assertEqual(report['denominadores']['n_pendente'],1)
            self.assertEqual(report['denominadores']['n_emissoes_validas'],1)
            self.assertEqual(report['denominadores']['n_referencias_elegiveis'],0)
            self.assertIsNone(report['metricas']['ultimo_valor']['mae'])
        self.assertEqual(result['relatorios']['revisada']['motivo'],'sem_revisao_posterior')

    def test_fase3_direto_sem_provisoria_e_sem_revisada(self):
        self.preparar();result=self.pontuar()['relatorios']
        self.assertEqual(result['provisoria']['motivo'],'referencia_provisoria_ausente')
        self.assertEqual(result['revisada']['motivo'],'sem_revisao_posterior')
        self.assertEqual(result['revisada']['denominadores']['n_sem_revisao_posterior'],1)
        self.assertIsNone(result['revisada']['observacao_id'])
        self.assertEqual(result['principal']['denominadores']['n_pontuado'],1)

    def test_corte_confirma_local_depois_da_fonte(self):
        self.coleta(300,3,dia=20);corte=self.clock.agora
        self.clock.avancar(86400);self.observar()
        historic=self.pontuar(corte)['relatorios']['principal']
        self.assertEqual(historic['denominadores']['n_pontuado'],0)
        self.assertEqual(self.pontuar()['relatorios']['principal']['denominadores']['n_pontuado'],1)

    def test_confirma_terminal_e_nao_inicio_do_lote(self):
        self.coleta(300,3);corte=self.clock.agora
        save=p._salvar_json
        def atrasar(path,data):
            save(path,data)
            if path.name=='manifesto.json':self.clock.avancar(1)
        with patch.object(p,'_salvar_json',side_effect=atrasar):self.observar()
        self.assertIsNone(self.pontuar(corte)['relatorios']['principal']['observacao_id'])
        self.assertIsNotNone(self.pontuar()['relatorios']['principal']['observacao_id'])

    def test_corte_antes_confirmacao_emissao_sem_cobertura(self):
        corte=datetime(2026,10,18,14,tzinfo=timezone.utc)
        report=self.pontuar(corte)['relatorios']['principal']
        self.assertEqual(report['denominadores']['n_emissoes_validas'],0)
        self.assertEqual(report['denominadores']['cobertura_emissao'],0)
        self.assertEqual(report['motivo'],'emissao_nao_disponivel_no_corte')

    def test_corte_passado_nao_muda_com_futuro_e_hashes_nao_incluem_futuro(self):
        self.preparar();corte=self.clock.agora;first=self.pontuar(corte)
        original=Path(first['execucao_caminho']);frozen={f.name:f.read_bytes() for f in original.iterdir()}
        self.preparar(320,3,dia=21);new_batch=next(f for f in (self.dados/'local/execucoes').iterdir()
            if f.name.startswith('rotulos_') and json.loads((f/'eventos.json').read_text())['eventos'][0]['ordem_lote']==2)
        same=self.pontuar(corte)
        self.assertEqual(first['relatorios'],same['relatorios']);self.assertEqual(same['novos_relatorios'],0)
        manifest=json.loads((Path(same['execucao_caminho'])/'manifesto.json').read_text())
        self.assertFalse(any(new_batch.name in key for key in manifest['referencias_sha256']))
        self.assertEqual(frozen,{f.name:f.read_bytes() for f in original.iterdir()})

    def test_repeticao_fusos_equivalentes_e_novo_corte(self):
        self.preparar();first=self.pontuar()
        offset=self.clock.agora.astimezone(timezone(timedelta(hours=-3))).isoformat()
        second=self.pontuar(offset);third=self.pontuar()
        self.assertEqual(second['novas_contribuicoes'],0);self.assertEqual(third['novos_relatorios'],0)
        self.assertEqual(first['relatorios'],second['relatorios'])
        self.clock.avancar(1);later=self.pontuar()
        self.assertEqual(later['novas_contribuicoes'],0);self.assertEqual(later['novos_relatorios'],3)
        self.assertEqual(later['relatorios']['principal']['observacao_id'],first['relatorios']['principal']['observacao_id'])
        self.assertEqual(len(self.oficiais('contribuicao_pontuacao')),1)

    def test_A_B_A_e_uma_revisao_por_relatorio(self):
        self.preparar(300);principal=self.pontuar()['relatorios']['principal']
        self.preparar(310,dia=21);middle=self.pontuar()['relatorios']['revisada']
        self.preparar(300,dia=22);last=self.pontuar()['relatorios']
        self.assertNotEqual(last['revisada']['observacao_id'],middle['observacao_id'])
        self.assertNotEqual(last['revisada']['observacao_id'],principal['observacao_id'])
        self.assertEqual(last['principal']['observacao_id'],principal['observacao_id'])
        self.assertEqual(last['revisada']['denominadores']['n_pontuado'],1)
        self.assertEqual(last['principal']['metricas'],last['revisada']['metricas'])
        self.assertEqual(len(self.oficiais('contribuicao_pontuacao')),3)

    def test_reobservacao_e_mudanca_fora_alvo_nao_duplicam(self):
        self.preparar();first=self.pontuar()['relatorios']['principal']
        self.preparar(dia=21)
        rows=linhas_csv('2026-11');rows[-1].update(roubo_rua='300',fase='3');rows[1]['roubo_rua']='999'
        self.coleta(dia=22,rows=rows);self.observar();result=self.pontuar()
        self.assertEqual(result['novas_contribuicoes'],0)
        self.assertEqual(result['relatorios']['principal']['observacao_id'],first['observacao_id'])
        self.assertIsNone(result['relatorios']['revisada']['observacao_id'])

    def test_regressao_ausente_invalido_nao_substituem_revisao(self):
        self.preparar();self.preparar(310,dia=21);selected=self.pontuar()['relatorios']['revisada']
        self.preparar(0,2,dia=22)
        self.coleta(dia=23,rows=linhas_csv('2026-10'));self.observar()
        self.coleta('NaN',3,dia=24);self.observar();result=self.pontuar()['relatorios']['revisada']
        self.assertEqual(result['observacao_id'],selected['observacao_id'])
        self.assertGreater(len(result['ocorrencias_ids']),len(selected['ocorrencias_ids']))
        self.assertEqual(result['denominadores']['n_pontuado'],1)

    def test_historico_tardio_ressalva_sem_trocar_referencia(self):
        old=self.coleta(1,3,dia=19);folder=Path(old['execucao_caminho']);hidden=self.root/'guardado'
        folder.rename(hidden)
        self.preparar();first=self.pontuar()['relatorios']['principal']
        hidden.rename(folder);self.clock.avancar(1);self.observar();reports=self.pontuar()['relatorios']
        self.assertEqual(reports['principal']['observacao_id'],first['observacao_id'])
        self.assertGreater(len(reports['principal']['ocorrencias_ids']),len(first['ocorrencias_ids']))
        self.assertIsNone(reports['revisada']['observacao_id'])

    def test_zero_e_referencia_sazonal_zero(self):
        self.preparar(0);report=self.pontuar()['relatorios']['principal']
        self.assertEqual(report['metricas']['ultimo_valor']['mae'],self.emissao['previsao_bruta'])
        self.assertEqual(report['metricas']['ultimo_valor']['rmse'],self.emissao['previsao_bruta'])

    def test_sem_rede_observacao_emissao_ou_recalculo(self):
        self.preparar()
        with (patch.object(p,'_abrir_https',side_effect=AssertionError('REDE')),
              patch.object(p,'observar_rotulos',side_effect=AssertionError('ROTULO')),
              patch.object(p,'emitir_previsao',side_effect=AssertionError('EMISSAO')),
              patch.object(p,'calcular_emissao',side_effect=AssertionError('PREVISAO'))):
            result=self.pontuar()
        self.assertFalse(result['emissao_realizada']);self.assertFalse(result['observacao_realizada'])
        self.assertEqual(result['ambiente'],'sintetico')

    def test_sem_fuso_corte_futuro_e_simulacao_sem_raiz(self):
        for corte in (self.clock.agora.replace(tzinfo=None),self.clock.agora+timedelta(seconds=1)):
            with self.subTest(corte=corte),self.assertRaises(ValueError):self.pontuar(corte)
        with self.assertRaises(ValueError):
            p.pontuar_novembro(self.dados,self.emissao['emissao_id'],corte=self.clock.agora,relogio=self.now)
        with self.assertRaises(p.ErroIntegridade):self.pontuar('2026-10-18T15:00:00')

    def test_trava_concorrente_nao_expira_e_sessao_unica(self):
        lock=self.dados/'local/recepcao.lock';lock.write_text('ALHEIA')
        with self.assertRaises(FileExistsError):self.pontuar()
        self.assertEqual(lock.read_text(),'ALHEIA');lock.unlink()
        save=p._salvar_json
        def disputar(path,data):
            if path.name=='eventos.json':
                with self.assertRaises(FileExistsError):self.pontuar()
            return save(path,data)
        with patch.object(p,'_salvar_json',side_effect=disputar),patch.object(p,'_sessao',wraps=p._sessao) as sessao:
            self.pontuar();self.assertEqual(sessao.call_count,2)  # chamada externa e disputa bloqueada

    def test_queda_antes_publicacao_deixa_diagnostico_sem_oficial(self):
        self.preparar()
        with patch.object(p,'_confirmar',side_effect=OSError('QUEDA FICTICIA')),self.assertRaises(OSError):self.pontuar()
        self.assertEqual(self.oficiais('contribuicao_pontuacao'),[])
        failure=next((self.dados/'local/.pendentes').glob('pontuacao_*/falha.json'))
        self.assertEqual(json.loads(failure.read_text())['n_bloqueado'],1)
        self.assertEqual(self.pontuar()['novas_contribuicoes'],1)

    def test_resposta_perdida_recupera_identidades(self):
        self.preparar();publish=p._publicar_registro_emissao
        def perder(*args,**kwargs):publish(*args,**kwargs);raise OSError('RESPOSTA PERDIDA')
        with patch.object(p,'_publicar_registro_emissao',side_effect=perder),self.assertRaises(OSError):self.pontuar()
        recovered=self.pontuar()
        self.assertEqual(recovered['novas_contribuicoes'],0);self.assertEqual(recovered['novos_relatorios'],0)

    def test_sem_confirmacao_bloqueia_e_nao_repara(self):
        self.preparar();save=p._salvar_json
        def falhar(path,data):
            if path.name=='confirmacao.json':raise OSError('QUEDA NA CONFIRMACAO')
            return save(path,data)
        with patch.object(p,'_salvar_json',side_effect=falhar),self.assertRaises(OSError):self.pontuar()
        with self.assertRaises(p.ErroIntegridade):self.pontuar()
        self.assertEqual(len(self.oficiais('contribuicao_pontuacao')),1)  # bytes publicados; não confirmados

    def test_corrupcao_invalidacao_esquema_desconhecido(self):
        self.preparar();result=self.pontuar();folder=Path(result['execucao_caminho'])
        path=folder/'manifesto.json';saved=path.read_bytes();path.write_bytes(b'CORRUPCAO')
        with self.assertRaises(p.ErroIntegridade):self.pontuar()
        path.write_bytes(saved);self.alterar(path,lambda d:d.update(schema_version='99'))
        with self.assertRaises(p.ErroIntegridade):self.pontuar()
        path.write_bytes(saved);(folder/'invalidacao.json').write_text('{}')
        with self.assertRaises(p.ErroIntegridade):self.pontuar()

    def test_contribuicao_corrompida_com_rehash_bloqueia(self):
        self.preparar();result=self.pontuar();folder=Path(result['execucao_caminho'])
        def adulterar(data):
            e=next(e for e in data['eventos'] if e['tipo']=='contribuicao_pontuacao')
            e['conteudo']['parcelas']['ultimo_valor']['erro']=0
        self.alterar(folder/'eventos.json',adulterar);self.rehash(folder)
        with self.assertRaises(p.ErroIntegridade):self.pontuar()

    def test_mesmo_corte_relatorio_contraditorio_bloqueia(self):
        self.preparar();result=self.pontuar();folder=Path(result['execucao_caminho'])
        def adulterar(data):
            e=next(e for e in data['eventos'] if e['tipo']=='relatorio_pontuacao')
            e['conteudo']['denominadores']['n_pontuado']=99
        self.alterar(folder/'eventos.json',adulterar);self.rehash(folder)
        with self.assertRaises(p.ErroIntegridade):self.pontuar()

    def test_principal_contraditoria_ou_snapshot_corrompido_bloqueiam(self):
        self.preparar();batch=next(f for f in (self.dados/'local/execucoes').iterdir() if f.name.startswith('rotulos_'))
        self.alterar(batch/'eventos.json',lambda d:d['eventos'][0]['estado_final']['principal'].update(valor=999))
        self.rehash(batch)
        with self.assertRaises(p.ErroIntegridade):self.pontuar()

    def test_confirmacao_de_lotes_regressiva_bloqueia(self):
        self.preparar();self.preparar(310,dia=21)
        batch=next(f for f in (self.dados/'local/execucoes').iterdir() if f.name.startswith('rotulos_')
            and json.loads((f/'eventos.json').read_text())['eventos'][0]['ordem_lote']==2)
        self.alterar(batch/'confirmacao.json',lambda d:d.update(verificado_utc='2026-12-19T15:00:00+00:00'))
        with self.assertRaises(p.ErroIntegridade):self.pontuar()

    def test_revisao_futura_nao_preenche_corte_anterior(self):
        self.preparar();corte=self.clock.agora
        self.preparar(310,dia=21)
        past=self.pontuar(corte)['relatorios'];current=self.pontuar()['relatorios']
        self.assertIsNone(past['revisada']['observacao_id'])
        self.assertEqual(current['principal']['observacao_id'],past['principal']['observacao_id'])
        self.assertIsNotNone(current['revisada']['observacao_id'])

    def test_snapshot_de_rotulo_corrompido_nao_escolhe_outro(self):
        self.coleta(300,3);self.observar()
        selected=self.coleta(310,3,dia=21);self.observar()
        Path(selected['snapshot_caminho']).write_bytes(b'CORRUPCAO FICTICIA')
        with self.assertRaises(p.ErroIntegridade):self.pontuar()
        self.assertEqual(self.oficiais('relatorio_pontuacao'),[])

    def test_duplicacao_de_principal_no_lote_bloqueia(self):
        self.preparar();batch=next(f for f in (self.dados/'local/execucoes').iterdir() if f.name.startswith('rotulos_'))
        def duplicar(data):
            event=next(e for e in data['eventos'] if e['tipo']=='observacao_rotulo' and e['decisao']['classificacao']=='referencia_principal')
            data['eventos'].append(event)
        self.alterar(batch/'eventos.json',duplicar);self.rehash(batch)
        with self.assertRaises(p.ErroIntegridade):self.pontuar()

    def test_duplicacao_de_contribuicao_oficial_bloqueia(self):
        self.preparar();result=self.pontuar();folder=Path(result['execucao_caminho'])
        def duplicar(data):
            event=next(e for e in data['eventos'] if e['tipo']=='contribuicao_pontuacao')
            data['eventos'].append(event)
        self.alterar(folder/'eventos.json',duplicar);self.rehash(folder)
        with self.assertRaises(p.ErroIntegridade):self.pontuar()

    def test_escala_zero_integrada_mantem_outros_erros(self):
        # Registro fictício de escala zero, preparado antes de criar rótulos.
        path=self.emission_folder/'eventos.json'
        self.alterar(path,lambda d:d['eventos'][0].update(escala_mase_na_emissao=None,motivo_escala='escala_zero'))
        self.rehash(self.emission_folder)
        self.preparar();report=self.pontuar()['relatorios']['principal']
        self.assertIsNone(report['metricas']['ultimo_valor']['mase'])
        self.assertIsNotNone(report['metricas']['ultimo_valor']['mae'])
        self.assertEqual(report['denominadores']['n_escala_ausente'],1)

    def test_falha_numerica_integrada_bloqueia_todos_conjuntos(self):
        path=self.emission_folder/'eventos.json'
        self.alterar(path,lambda d:d['eventos'][0].update(previsao_bruta=1e308))
        self.rehash(self.emission_folder)
        self.preparar()
        with self.assertRaises(ValueError):self.pontuar()
        self.assertEqual(self.oficiais('relatorio_pontuacao'),[])

    def test_entrada_numerica_invalida_nao_vira_ausencia(self):
        path=self.emission_folder/'eventos.json'
        self.alterar(path,lambda d:d['eventos'][0].update(escala_mase_na_emissao=-1))
        self.rehash(self.emission_folder)
        with self.assertRaises(ValueError):self.pontuar()
        self.assertEqual(self.oficiais('relatorio_pontuacao'),[])

    def test_relogio_regressivo_impede_publicacao(self):
        save=p._salvar_json
        def regredir(path,data):
            save(path,data)
            if path.name=='manifesto.json':self.clock.avancar(-1)
        with patch.object(p,'_salvar_json',side_effect=regredir),self.assertRaises(ValueError):self.pontuar()
        self.assertEqual(self.oficiais('relatorio_pontuacao'),[])

    def test_leitores_anteriores_aceitam_1_5_e_prosseguem_rotulos(self):
        self.preparar();self.pontuar()
        self.assertEqual(p.consultar_emissao(self.dados,self.emissao['emissao_id'])['previsao_bruta'],self.emissao['previsao_bruta'])
        self.clock.avancar(1);self.observar();self.pontuar()
        self.assertEqual(self.frozen,{f.name:f.read_bytes() for f in self.emission_folder.iterdir()})

    def test_cli_encaminha_sem_operacao_real_e_rejeita_combinacoes(self):
        args=['cmd','--pontuar-novembro','ficticia','--corte','2027-01-01T15:00:00Z','--dados',str(self.dados)]
        with patch.object(cli,'pontuar_novembro',return_value={'estado':'FICTICIO'}) as call:
            with patch('sys.argv',args),patch('sys.stdout',new_callable=io.StringIO):self.assertEqual(cli.main(),0)
            call.assert_called_once_with(self.dados,'ficticia',corte='2027-01-01T15:00:00Z')
        for args in [['--pontuar-novembro','X'],['--pontuar-novembro','X','--corte','Y','--coletar-fonte'],
                     ['--pontuar-novembro','X','--corte','Y','--observar-rotulos','X']]:
            with patch('sys.argv',['cmd']+args),patch('sys.stderr',new_callable=io.StringIO),self.assertRaises(SystemExit):cli.main()


class RegrasPontuacaoTests(unittest.TestCase):
    def emissao(self,**mudancas):
        return dict(r.chave_emissao('2026-10'),emissao_id='emissao_FICTICIA',bloco='prospectivo',
            previsao_bruta=1000.0,referencia_sazonal_bruta=900.0,escala_mase_na_emissao=200.0,motivo_escala=None,**mudancas)

    def contribution(self,y=1100,conjunto='principal',emissao=None):
        return r.calcular_contribuicao(emissao or self.emissao(),conjunto,
            dict(observacao_id='rotulo_FICTICIO',valor=y,fase=2 if conjunto=='provisoria' else 3))

    def report(self,contribution):
        return r.construir_relatorio_pontuacao(r.escopo_pontuacao(self.emissao()),'emissao_FICTICIA','principal',
            datetime(2027,1,1,tzinfo=timezone.utc),contribution,[],True)

    def test_formulas_sinal_escala_e_ganho(self):
        contribution=self.contribution();report=self.report(contribution)
        self.assertEqual(contribution['parcelas']['ultimo_valor'],dict(erro=-100.0,erro_absoluto=100.0,
            erro_quadratico=10000.0,erro_absoluto_escalado=0.5))
        self.assertEqual(report['metricas']['ultimo_valor']['rmse'],100)
        self.assertEqual(report['ganho_relativo_mae'],0.5)
        self.assertEqual(self.contribution(900)['parcelas']['ultimo_valor']['erro'],100)

    def test_escala_zero_e_sazonal_zero_sem_epsilon(self):
        emissao=self.emissao();emissao.update(escala_mase_na_emissao=None,motivo_escala='escala_zero')
        report=self.report(self.contribution(900,emissao=emissao))
        self.assertIsNone(report['metricas']['ultimo_valor']['mase'])
        self.assertIsNone(report['ganho_relativo_mae']);self.assertEqual(report['motivo_ganho'],'referencia_mae_zero')
        self.assertEqual(report['denominadores']['n_mase'],0);self.assertEqual(report['denominadores']['n_escala_ausente'],1)
        self.assertEqual(report['denominadores']['n_comparacao_sazonal'],1)
        self.assertEqual(report['metricas']['ultimo_valor']['mae'],100)

    def test_escala_e_entradas_invalidas_e_overflow(self):
        for field,value in [('escala_mase_na_emissao',-1),('escala_mase_na_emissao',0),
            ('escala_mase_na_emissao',None),('escala_mase_na_emissao',float('nan')),
            ('previsao_bruta',float('inf')),('referencia_sazonal_bruta',None),('previsao_bruta',True)]:
            emissao=self.emissao();emissao[field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):self.contribution(emissao=emissao)
        emissao=self.emissao();emissao['previsao_bruta']=1e308
        with self.assertRaisesRegex(ValueError,'finita'):self.contribution(emissao=emissao)
        with self.assertRaises(ValueError):self.contribution(-1)

    def test_identidades_canonicas_exatas_sem_horarios(self):
        identity=dict(emissao_id='emissao_FICTICIA',conjunto='principal',observacao_id='rotulo_FICTICIO',
            protocolo_pontuacao='pontuacao_novembro_2026_v1')
        canonical=lambda obj:hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('utf-8')).hexdigest()
        contribution=self.contribution();self.assertEqual(contribution['pontuacao_id'],'pontuacao_'+canonical(identity))
        report=self.report(contribution)
        keys=('escopo','conjunto','corte_utc','protocolo_pontuacao','selecoes','ocorrencias_ids')
        self.assertEqual(report['relatorio_id'],'relatorio_'+canonical({k:report[k] for k in keys}))
        self.assertEqual(report['corte_utc'],'2027-01-01T00:00:00.000000+00:00')
        with self.assertRaises(ValueError):r.identificar_pontuacao('a','outro','b')

    def test_n_zero_metricas_nulas_denominadores_explicitos(self):
        report=self.report(None)
        self.assertEqual(report['denominadores']['n_pontuado'],0)
        self.assertEqual(report['denominadores']['n_pendente'],1)
        self.assertIsNone(report['ganho_relativo_mae'])
        for metricas in report['metricas'].values():
            for key in ('mae','rmse','vies','mase'):self.assertIsNone(metricas[key])


if __name__=='__main__':unittest.main()
