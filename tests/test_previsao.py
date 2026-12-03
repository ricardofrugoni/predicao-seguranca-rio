"""Validação pura com fixtures locais, sem leitura de dados reais."""
from datetime import datetime,timezone
import unittest
from src.predicao_seguranca_rio import previsao as p
from fixtures_recepcao import linhas_csv, evidencia_manual

COLUNAS=['fmun_cod','ano','mes','roubo_rua','fase']


class PrevisaoValidacaoTests(unittest.TestCase):
    def validar(self,rows):return p.validar_csv(COLUNAS,rows,'2026-12')

    def test_contexto_usa_mes_local_inclusive_na_virada_do_ano(self):
        context=p.contexto_temporal(datetime(2027,1,1,1,tzinfo=timezone.utc))
        self.assertEqual(context['competencia_emissao'],'2026-12')
        self.assertEqual(context['origem_esperada'],'2026-11')
        self.assertEqual(context['mes_alvo_planejado'],'2027-01')
        with self.assertRaises(p.ErroValidacao):p.contexto_temporal(datetime(2026,12,1))
        with self.assertRaises(p.ErroValidacao):p.deslocar_mes('2026-13',0)

    def test_csv_completo_sem_calcular_previsao(self):
        rows=linhas_csv();rows[-1]['fase']='2'
        result=self.validar(rows)
        self.assertEqual(result['estado'],'validado')
        self.assertEqual(result['n_meses_historico'],155)
        self.assertEqual(result['fase_ultimo_mes'],2)
        self.assertNotIn('previsao',result)
        self.assertNotIn('ultimo_valor',result)

    def test_csv_antigo_aguarda_sem_recuar_origem(self):
        result=self.validar(linhas_csv('2026-10'))
        self.assertEqual(result['estado'],'aguardando_dados')
        self.assertEqual(result['origem_esperada'],'2026-11')
        self.assertEqual(result['ultimo_mes_disponivel'],'2026-10')

    def test_cabecalhos_e_estruturas_invalidos(self):
        for columns in ([],COLUNAS[:-1],COLUNAS+['ano']):
            with self.subTest(columns=columns),self.assertRaises(p.ErroValidacao):p.validar_csv(columns,linhas_csv(),'2026-12')
        for change in ({None:['extra']},{'fase':None}):
            rows=linhas_csv();rows[-1].update(change)
            with self.subTest(change=change),self.assertRaises(p.ErroValidacao):self.validar(rows)

    def test_chaves_duplicadas_inclusive_fora_da_capital(self):
        rows=linhas_csv()
        with self.assertRaises(p.ErroValidacao):self.validar(rows+[rows[0].copy()])
        foreign=dict(rows[0],fmun_cod='3303302')
        with self.assertRaises(p.ErroValidacao):self.validar(rows+[foreign,foreign.copy()])

    def test_municipio_mes_e_historico_obrigatorios(self):
        for change in ({'fmun_cod':'invalido'},{'mes':'0'},{'mes':'13'},{'ano':'0000'}):
            rows=linhas_csv();rows[0].update(change)
            with self.subTest(change=change),self.assertRaises(p.ErroValidacao):self.validar(rows)
        for rows in ([],linhas_csv('2015-01'),linhas_csv()[1:],linhas_csv()[:10]+linhas_csv()[11:]):
            with self.subTest(n=len(rows)),self.assertRaises(p.ErroValidacao):self.validar(rows)

    def test_contagens_invalidas_nao_sao_corrigidas(self):
        for value in ('-1','NaN','Infinity','1.5','','erro','1e1000'):
            rows=linhas_csv();rows[-1]['roubo_rua']=value
            with self.subTest(value=value),self.assertRaises(p.ErroValidacao):self.validar(rows)
        rows=linhas_csv();rows[-1]['roubo_rua']='0'
        self.assertEqual(self.validar(rows)['estado'],'validado')

    def test_fase_invalida_mais_recente_nao_e_ignorada(self):
        for index in (0,-1):
            rows=linhas_csv();rows[index]['fase']='1'
            with self.subTest(index=index),self.assertRaises(p.ErroValidacao) as error:self.validar(rows)
            self.assertEqual(error.exception.codigo,'fase_invalida')

    def test_snapshot_futuro_bloqueado_antes_de_interpretar_contagem(self):
        rows=linhas_csv('2027-01');rows[-1]['roubo_rua']='NAO_INTERPRETAR'
        with self.assertRaises(p.ErroValidacao) as error:self.validar(rows)
        self.assertEqual(error.exception.codigo,'mes_posterior_origem')

    def test_outras_contagens_ficam_fora_do_escopo(self):
        foreign=dict(linhas_csv()[0],fmun_cod='3303302',roubo_rua='NAO_INTERPRETAR',fase='NAO_INTERPRETAR')
        self.assertEqual(self.validar(linhas_csv()+[foreign])['estado'],'validado')




class EvidenciaValidacaoTests(unittest.TestCase):
    AGORA=datetime(2026,12,10,15,tzinfo=timezone.utc)
    HASH='a'*64

    def validar(self,data=None,agora=None,csv=None):
        return p.validar_evidencia(evidencia_manual(self.HASH) if data is None else data,
            csv_sha256=self.HASH,recebido_em=agora or self.AGORA,
            validacao_csv=self.csv_validado() if csv is None else csv)

    def csv_validado(self):return p.validar_csv(COLUNAS,linhas_csv(),'2026-12')

    def test_registro_manual_consistente_nao_e_verificacao_externa(self):
        result=self.validar()
        self.assertEqual(result['estado'],'validada_localmente')
        self.assertTrue(result['disponibilidade_registrada_no_prazo'])
        self.assertFalse(result['origem_verificada_externamente'])
        self.assertFalse(result['disponibilidade_prospectiva_comprovada'])
        self.assertNotIn('publicado_em',result)
        self.assertEqual(result['observado_em'],'2026-12-10T14:59:00+00:00')

    def test_hash_do_csv_vincula_o_registro_aos_bytes(self):
        for value in ('b'*64,'errado','A'*64,123):
            with self.subTest(value=value),self.assertRaises(p.ErroValidacao) as exc:
                self.validar(evidencia_manual(self.HASH,csv_sha256=value))
            self.assertEqual(exc.exception.codigo,'hash_evidencia_divergente')

    def test_url_nao_aceita_outra_fonte_credenciais_ou_componentes(self):
        canonical=p.URL_FONTE_CSV
        values=[canonical.replace('https:','http:'),canonical.replace('.gov.br','.gov.br.evil.test'),
            canonical.replace('www.ispdados.rj.gov.br','www.ispdados.rj.gov.br@evil.test'),
            canonical+'?arquivo=outro',canonical+'#outro',canonical.replace('Mensal','Anual'),
            'file:///ficticio.csv',canonical+'\n',None]
        for value in values:
            with self.subTest(value=value),self.assertRaises(p.ErroValidacao):
                self.validar(evidencia_manual(self.HASH,fonte_url=value))

    def test_instante_invalido_sem_fuso_ou_futuro_e_rejeitado(self):
        for value in ('','NAO_DATA',None,True,'2026-12-10T14:59:00','2026-12-11T00:00:00Z'):
            with self.subTest(value=value),self.assertRaises(p.ErroValidacao):
                self.validar(evidencia_manual(self.HASH,observado_em=value))
        same_instant=self.validar(evidencia_manual(self.HASH,observado_em='2026-12-10T18:00:00+03:00'))
        self.assertEqual(same_instant['observado_em'],'2026-12-10T15:00:00+00:00')

    def test_janela_usa_fuso_local_na_virada(self):
        result=self.validar(evidencia_manual(self.HASH,observado_em='2027-01-01T00:30:00Z'),
                            agora=datetime(2027,1,1,1,tzinfo=timezone.utc))
        self.assertTrue(result['disponibilidade_registrada_no_prazo'])
        self.assertEqual(result['competencia_observada'],'2026-12')
        result=self.validar(evidencia_manual(self.HASH,observado_em='2026-12-01T01:00:00Z'))
        self.assertFalse(result['disponibilidade_registrada_no_prazo'])
        self.assertEqual(result['competencia_observada'],'2026-11')
        self.assertEqual(result['codigo'],'observacao_fora_da_janela')

    def test_csv_invalido_ou_contexto_divergente_nao_fica_elegivel(self):
        for change in ({'estado':'falha_validacao'},{'estado':'aguardando_dados'},
                       {'origem_esperada':'2026-10'},{'ultimo_mes_disponivel':'2026-10'},
                       {'competencia_emissao':'2026-11'}):
            csv=dict(self.csv_validado(),**change)
            result=self.validar(csv=csv)
            self.assertEqual(result['estado'],'validada_localmente')
            self.assertFalse(result['disponibilidade_registrada_no_prazo'])
            self.assertEqual(result['codigo'],'csv_nao_elegivel')

    def test_esquema_rejeita_metadados_incompletos_ou_alegacoes_extras(self):
        for changes in ({'schema_version':'2.0'},{'tipo':'coleta_automatica'},
                        {'registrado_por':''},{'descricao':None},{'origem_verificada_externamente':True}):
            with self.subTest(changes=changes),self.assertRaises(p.ErroValidacao):
                self.validar(evidencia_manual(self.HASH,**changes))
        incomplete=evidencia_manual(self.HASH);del incomplete['observado_em']
        with self.assertRaises(p.ErroValidacao):self.validar(incomplete)
        with self.assertRaises(p.ErroValidacao):self.validar([])


if __name__=='__main__':unittest.main()
