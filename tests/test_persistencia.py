"""Recepção com arquivos fictícios temporários, sem tocar data/raw do projeto."""
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from src.predicao_seguranca_rio import persistencia as p
from fixtures_recepcao import escrever_csv,linhas_csv,escrever_evidencia

AGORA=datetime(2026,12,10,15,tzinfo=timezone.utc)
ROOT=Path(__file__).resolve().parents[1]


class PersistenciaTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.source=self.root/'ficticio.csv';escrever_csv(self.source)
        self.dados=self.root/'dados'
        self.original=self.source.read_bytes()

    def receber(self):return p.receber_csv(self.source,self.dados,recebido_em=AGORA,origem_declarada='EXEMPLO FICTÍCIO')
    def eventos(self,result):return json.loads((Path(result['execucao_caminho'])/'eventos.json').read_text(encoding='utf-8'))

    def test_bytes_hash_manifesto_e_ausencia_de_previsao(self):
        result=self.receber()
        self.assertEqual(result['estado'],'validado')
        snapshot=Path(result['snapshot_caminho'])
        self.assertEqual(snapshot.read_bytes(),self.original)
        self.assertEqual(result['snapshot_sha256'],p.sha256(self.source))
        self.assertEqual(snapshot.parent.name,result['snapshot_sha256'])
        self.assertEqual(self.source.read_bytes(),self.original)
        event=self.eventos(result)['eventos'][0]
        self.assertIsNone(event['fonte_observada_em'])
        self.assertIsNone(event['evidencia_coleta_id'])
        self.assertFalse(event['emissao_autorizada'])
        self.assertFalse(event['emissao_realizada'])
        self.assertFalse(event['disponibilidade_prospectiva_comprovada'])
        self.assertNotIn('previsao_bruta',event)
        self.assertEqual(event['recebido_em'],'2026-12-10T15:00:00+00:00')
        folder=Path(result['execucao_caminho'])
        manifest=json.loads((folder/'manifesto.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['arquivos_sha256']['eventos.json'],p.sha256(folder/'eventos.json'))
        self.assertEqual(len(manifest['codigo_sha256']),3)
        self.assertFalse((self.dados/'local/recepcao.lock').exists())

    def test_fonte_e_outros_brutos_dentro_da_raiz_permanecem_intactos(self):
        raw=self.dados/'raw';raw.mkdir(parents=True)
        fonte=raw/'BaseMunicipioMensal.csv';fonte.write_bytes(self.original)
        outro=raw/'outro_ficticio.csv';outro.write_bytes(b'OUTROS BYTES FICTICIOS')
        result=p.receber_csv(fonte,self.dados,recebido_em=AGORA)
        self.assertEqual(result['estado'],'validado')
        self.assertEqual(fonte.read_bytes(),self.original)
        self.assertEqual(outro.read_bytes(),b'OUTROS BYTES FICTICIOS')
        self.assertNotEqual(Path(result['snapshot_caminho']),fonte)

    def test_repeticao_reutiliza_bytes_e_registra_nova_tentativa(self):
        first=self.receber();second=self.receber()
        self.assertFalse(first['snapshot_reutilizado']);self.assertTrue(second['snapshot_reutilizado'])
        self.assertNotEqual(first['run_id'],second['run_id'])
        self.assertEqual(first['snapshot_caminho'],second['snapshot_caminho'])
        self.assertEqual(len(list((self.dados/'raw/snapshots').iterdir())),1)
        self.assertEqual(len(list((self.dados/'local/execucoes').iterdir())),2)

    def test_revisao_preserva_ambos_snapshots(self):
        first=self.receber()
        revised=self.root/'revisado_ficticio.csv'
        rows=linhas_csv();rows[-1]['roubo_rua']='999';escrever_csv(revised,rows)
        second=p.receber_csv(revised,self.dados,recebido_em=AGORA)
        self.assertNotEqual(first['snapshot_sha256'],second['snapshot_sha256'])
        self.assertEqual(Path(first['snapshot_caminho']).read_bytes(),self.original)
        self.assertEqual(Path(second['snapshot_caminho']).read_bytes(),revised.read_bytes())
        self.assertEqual(self.source.read_bytes(),self.original)

    def test_csv_invalido_preservado_com_falha_registrada(self):
        self.source.write_bytes(b'cabecalho;invalido\n1;2\n')
        original=self.source.read_bytes()
        result=self.receber()
        self.assertEqual(result['estado'],'falha_validacao')
        self.assertEqual(result['validacao']['codigo'],'cabecalho_invalido')
        self.assertEqual(Path(result['snapshot_caminho']).read_bytes(),original)
        self.assertEqual(self.source.read_bytes(),original)
        self.assertFalse(self.eventos(result)['eventos'][0]['emissao_realizada'])

    def test_csv_malformado_fica_identificado(self):
        self.source.write_bytes(b'fmun_cod;ano;mes;roubo_rua;fase\n"3304557;2014;1;100;3\n')
        result=self.receber()
        self.assertEqual(result['validacao']['codigo'],'estrutura_invalida')

    def test_csv_antigo_e_aguardo_nao_erro_de_persistencia(self):
        escrever_csv(self.source,linhas_csv('2026-10'))
        self.assertEqual(self.receber()['estado'],'aguardando_dados')

    def test_snapshot_corrompido_nunca_e_sobrescrito(self):
        first=self.receber();snapshot=Path(first['snapshot_caminho'])
        snapshot.write_bytes(b'CORRUPCAO SINTETICA')
        with self.assertRaises(p.ErroIntegridade):self.receber()
        self.assertEqual(snapshot.read_bytes(),b'CORRUPCAO SINTETICA')
        self.assertEqual(len(list((self.dados/'local/execucoes').iterdir())),1)
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertFalse((self.dados/'local/recepcao.lock').exists())

    def test_trava_existente_nao_e_removida(self):
        local=self.dados/'local';local.mkdir(parents=True)
        lock=local/'recepcao.lock';lock.write_text('OUTRA EXECUCAO')
        with self.assertRaises(FileExistsError):self.receber()
        self.assertEqual(lock.read_text(),'OUTRA EXECUCAO')
        self.assertFalse((local/'execucoes').exists())
        self.assertEqual(self.source.read_bytes(),self.original)

    def test_falha_gravacao_nao_confirma_parcial_e_permite_retentativa(self):
        save=p._salvar_json
        def failure(path,data):
            if path.name=='manifesto.json':raise OSError('FALHA SINTETICA DE DISCO')
            return save(path,data)
        with patch.object(p,'_salvar_json',side_effect=failure),self.assertRaises(OSError):self.receber()
        self.assertEqual(list((self.dados/'local/execucoes').iterdir()),[])
        pending=list((self.dados/'local/.pendentes').iterdir())
        self.assertEqual(len(pending),1)
        self.assertTrue((pending[0]/'eventos.json').exists())
        self.assertFalse((pending[0]/'manifesto.json').exists())
        self.assertFalse((self.dados/'local/recepcao.lock').exists())
        retry=self.receber()
        self.assertTrue(retry['snapshot_reutilizado'])
        self.assertTrue(pending[0].exists())

    def test_mutacao_da_fonte_impede_publicacao_da_copia(self):
        original_hash=p.sha256
        with patch.object(p,'sha256',side_effect=lambda path:'0'*64 if path==self.source else original_hash(path)):
            with self.assertRaises(p.ErroIntegridade):self.receber()
        self.assertEqual(list((self.dados/'raw/snapshots').iterdir()),[])
        self.assertEqual(list((self.dados/'local/execucoes').iterdir()),[])
        self.assertEqual(self.source.read_bytes(),self.original)

    def test_sem_fuso_ou_fonte_inexistente_nao_cria_registros(self):
        with self.assertRaises(ValueError):p.receber_csv(self.source,self.dados,recebido_em=datetime(2026,12,1))
        self.assertFalse(self.dados.exists())
        with self.assertRaises(FileNotFoundError):p.receber_csv(self.root/'ausente.csv',self.dados,recebido_em=AGORA)
        self.assertFalse(self.dados.exists())

    def test_cli_real_somente_com_csv_sintetico(self):
        escrever_csv(self.source,linhas_csv('2017-11'))
        proc=subprocess.run([sys.executable,'-B','-m','src.predicao_seguranca_rio',str(self.source),'--dados',str(self.dados)],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        result=json.loads(proc.stdout)
        self.assertEqual(result['estado'],'aguardando_dados')
        self.assertFalse(result['emissao_realizada'])
        self.assertEqual(Path(result['snapshot_caminho']).read_bytes(),self.source.read_bytes())
        self.assertFalse(any('previsao' in name.name for name in Path(result['execucao_caminho']).iterdir()))

    def test_cli_invalido_retorna_erro_sem_emissao(self):
        self.source.write_bytes(b'INVALIDO\n')
        proc=subprocess.run([sys.executable,'-B','-m','src.predicao_seguranca_rio',str(self.source),'--dados',str(self.dados)],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(proc.returncode,2,proc.stderr)
        self.assertEqual(json.loads(proc.stdout)['estado'],'falha_validacao')




class EvidenciaPersistenciaTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.source=self.root/'ficticio.csv';escrever_csv(self.source)
        self.evidence=self.root/'evidencia_ficticia.json';escrever_evidencia(self.evidence,self.source)
        self.dados=self.root/'dados'

    def receber(self):return p.receber_csv(self.source,self.dados,recebido_em=AGORA,evidencia=self.evidence)
    def evento(self,result):return json.loads((Path(result['execucao_caminho'])/'eventos.json').read_text(encoding='utf-8'))['eventos'][0]

    def test_preserva_evidencia_exata_e_hash_no_manifesto(self):
        before=self.evidence.read_bytes();source_before=self.source.read_bytes()
        result=self.receber();folder=Path(result['execucao_caminho']);event=self.evento(result)
        self.assertEqual((folder/'evidencia.json').read_bytes(),before)
        self.assertEqual(self.evidence.read_bytes(),before)
        self.assertEqual(self.source.read_bytes(),source_before)
        self.assertEqual(event['evidencia_coleta_id'],p.sha256(self.evidence))
        self.assertEqual(event['fonte_observada_em'],'2026-12-10T14:59:00+00:00')
        self.assertTrue(result['disponibilidade_registrada_no_prazo'])
        self.assertFalse(result['emissao_realizada']);self.assertFalse(result['emissao_autorizada'])
        self.assertFalse(result['disponibilidade_prospectiva_comprovada'])
        manifest=json.loads((folder/'manifesto.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['schema_version'],'1.1')
        self.assertEqual(manifest['arquivos_sha256']['evidencia.json'],p.sha256(self.evidence))

    def test_hash_divergente_rejeitado_sem_perder_o_documento(self):
        escrever_evidencia(self.evidence,self.source,csv_sha256='0'*64)
        result=self.receber()
        self.assertEqual(result['estado'],'validado')
        self.assertEqual(result['evidencia_validacao']['estado'],'rejeitada')
        self.assertFalse(result['disponibilidade_registrada_no_prazo'])
        self.assertEqual((Path(result['execucao_caminho'])/'evidencia.json').read_bytes(),self.evidence.read_bytes())
        self.assertIsNone(self.evento(result)['fonte_observada_em'])

    def test_json_malformado_duplicado_nao_finito_e_utf8_invalido(self):
        contents=[b'NAO_JSON',b'{"x":1,"x":2}',b'{"valor":NaN}',b'\xff']
        for content in contents:
            with self.subTest(content=content):
                self.evidence.write_bytes(content)
                result=self.receber()
                self.assertEqual(result['evidencia_validacao']['estado'],'rejeitada')
                self.assertFalse(result['disponibilidade_registrada_no_prazo'])
                self.assertEqual((Path(result['execucao_caminho'])/'evidencia.json').read_bytes(),content)

    def test_evidencia_ausente_informada_rejeitada_sem_hash_inventado(self):
        self.evidence.unlink()
        result=self.receber();event=self.evento(result)
        self.assertEqual(result['evidencia_validacao']['codigo'],'arquivo_evidencia_ausente')
        self.assertIsNone(event['evidencia_coleta_id'])
        self.assertFalse((Path(result['execucao_caminho'])/'evidencia.json').exists())

    def test_repeticao_nao_altera_registro_anterior(self):
        first=self.receber();first_path=Path(first['execucao_caminho'])/'eventos.json'
        before=first_path.read_bytes()
        second=self.receber()
        self.assertEqual(first_path.read_bytes(),before)
        self.assertNotEqual(first['run_id'],second['run_id'])
        self.assertEqual(self.evento(first)['evidencia_coleta_id'],self.evento(second)['evidencia_coleta_id'])
        self.assertTrue(second['snapshot_reutilizado'])

    def test_revisao_csv_nao_pode_reutilizar_evidencia_de_outros_bytes(self):
        first=self.receber()
        rows=linhas_csv();rows[-1]['roubo_rua']='999';escrever_csv(self.source,rows)
        second=self.receber()
        self.assertNotEqual(first['snapshot_sha256'],second['snapshot_sha256'])
        self.assertEqual(second['evidencia_validacao']['codigo'],'hash_evidencia_divergente')
        self.assertFalse(second['disponibilidade_registrada_no_prazo'])
        self.assertTrue(first['disponibilidade_registrada_no_prazo'])

    def test_janela_e_csv_sao_avaliados_separadamente_da_estrutura_da_evidencia(self):
        escrever_evidencia(self.evidence,self.source,observado_em='2026-11-30T12:00:00Z')
        result=self.receber()
        self.assertEqual(result['evidencia_validacao']['estado'],'validada_localmente')
        self.assertEqual(result['evidencia_validacao']['codigo'],'observacao_fora_da_janela')
        self.assertFalse(result['disponibilidade_registrada_no_prazo'])
        escrever_csv(self.source,linhas_csv('2026-10'));escrever_evidencia(self.evidence,self.source)
        result=self.receber()
        self.assertEqual(result['estado'],'aguardando_dados')
        self.assertEqual(result['evidencia_validacao']['codigo'],'csv_nao_elegivel')

    def test_corrupcao_da_evidencia_impede_confirmacao_da_tentativa(self):
        save=p._salvar_json
        def tamper(path,data):
            save(path,data)
            if path.name=='eventos.json':(path.parent/'evidencia.json').write_bytes(b'CORRUPCAO FICTICIA')
        with patch.object(p,'_salvar_json',side_effect=tamper),self.assertRaises(p.ErroIntegridade):self.receber()
        self.assertEqual(list((self.dados/'local/execucoes').iterdir()),[])
        self.assertFalse((self.dados/'local/recepcao.lock').exists())

    def test_falha_de_copia_da_evidencia_nao_e_aceita_como_rejeicao_confirmada(self):
        copy=p._copiar
        def fail(source,destination):
            if source==self.evidence:raise OSError('FALHA SINTETICA NA EVIDENCIA')
            return copy(source,destination)
        with patch.object(p,'_copiar',side_effect=fail),self.assertRaises(OSError):self.receber()
        self.assertEqual(list((self.dados/'local/execucoes').iterdir()),[])
        self.assertFalse((self.dados/'local/recepcao.lock').exists())

    def test_cli_preserva_registro_manual_e_rejeita_hash_incorreto(self):
        escrever_csv(self.source,linhas_csv('2017-11'))
        escrever_evidencia(self.evidence,self.source,observado_em='2017-12-10T12:00:00Z')
        command=[sys.executable,'-B','-m','src.predicao_seguranca_rio',str(self.source),'--dados',str(self.dados),'--evidencia',str(self.evidence)]
        proc=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        result=json.loads(proc.stdout)
        self.assertEqual(result['evidencia_validacao']['estado'],'validada_localmente')
        self.assertFalse(result['disponibilidade_registrada_no_prazo'])
        self.assertFalse(result['emissao_realizada'])
        escrever_evidencia(self.evidence,self.source,csv_sha256='0'*64,observado_em='2017-12-10T12:00:00Z')
        proc=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(proc.returncode,2,proc.stderr)
        self.assertEqual(json.loads(proc.stdout)['evidencia_validacao']['estado'],'rejeitada')


if __name__=='__main__':unittest.main()
