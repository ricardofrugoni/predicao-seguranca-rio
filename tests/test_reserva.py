"""Provas sintéticas da reserva, executadas antes de consultar valores reais."""
import csv
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import avaliar_reserva as r


def fixture(path, changes=None, omit=(), duplicate=None, constant=False):
    changes=changes or {}
    with path.open('w',encoding='latin-1',newline='') as stream:
        writer=csv.writer(stream,delimiter=';')
        writer.writerow(['fmun_cod','ano','mes','roubo_rua','fase'])
        for i,month in enumerate(r.base.month_range('2014-01','2025-12')):
            if month in omit: continue
            value,phase=changes.get(month,(100 if constant else 100+2*i,3))
            year,number=month.split('-')
            row=[r.base.MUNICIPALITY,year,number,value,phase]
            writer.writerow(row)
            if month==duplicate: writer.writerow(row)
        writer.writerow([r.base.MUNICIPALITY,2026,1,'NAO_LER','NAO_LER'])


class ReserveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)
        self.path=self.directory/'fixture.csv'
        fixture(self.path)

    def test_h2_seasonal_scale_and_rolling_origins(self):
        preds=r.generate_predictions(self.path)
        self.assertEqual(len(preds),48)
        self.assertEqual(set(p['metodo'] for p in preds),set(r.METHODS))
        first=preds[:2]
        self.assertEqual(first[0]['mes_alvo'],'2024-01')
        self.assertEqual(first[0]['historico_fim'],'2023-11')
        self.assertEqual(first[0]['n_meses_historico'],119)
        self.assertEqual(first[1]['referencia_sazonal'],'2023-01')
        self.assertEqual(first[0]['escala_mase'],24)
        self.assertEqual(preds[-1]['mes_alvo'],'2025-12')
        self.assertEqual(preds[-1]['historico_fim'],'2025-10')
        self.assertEqual(preds[-1]['n_meses_historico'],142)
        history=[100+2*i for i in range(119)]
        baseline=r.base.forecast_baselines(history)
        for p in first: self.assertEqual(p['previsao'],baseline[p['metodo']])
        # Janeiro/2024 entra como histórico de março/2024, sem mudar a receita.
        march=next(p for p in preds if p['mes_alvo']=='2024-03' and p['metodo']=='ultimo_valor')
        self.assertEqual(march['previsao'],340)

    def test_future_intermediate_and_labels_do_not_change_current_prediction(self):
        original=r.predict_origin(self.path,'2023-11')
        fixture(self.path,{'2023-12':('NAO_LER','NAO_LER'),'2024-01':('NaN',1)})
        self.assertEqual(original,r.predict_origin(self.path,'2023-11'))
        with self.assertRaises(ValueError): r.predict_origin(self.path,'2025-11')
        with self.assertRaises(ValueError): r.load_window(self.path,'2026-01','2026-01')

    def test_known_metrics_and_same_origins(self):
        rows=r.join_labels(self.path,r.generate_predictions(self.path))
        scores=r.score_tables(rows)
        self.assertEqual(len(scores),6)
        for s in scores:
            expected=4 if s['metodo']=='ultimo_valor' else 24
            self.assertEqual(s['mae'],expected)
            self.assertEqual(s['rmse'],expected)
            self.assertEqual(s['vies'],-expected)
            self.assertAlmostEqual(s['mase'],expected/24)
            self.assertEqual(s['n_origens'],24 if s['periodo']=='reserva_2024_2025' else 12)
            self.assertAlmostEqual(s['ganho_mae_vs_sazonal'],1-expected/24)
        with self.assertRaises(ValueError): r.score_tables(rows[:-1])
        with self.assertRaises(ValueError): r.score_tables(rows[:-1]+[rows[0]])

    def test_zero_denominators_are_missing_without_epsilon(self):
        fixture(self.path,constant=True)
        scores=r.score_tables(r.join_labels(self.path,r.generate_predictions(self.path)))
        self.assertTrue(all(s['mase'] is None and s['n_mase']==0 and s['ganho_mae_vs_sazonal'] is None for s in scores))
        self.assertTrue(all(s['mae']==s['rmse']==s['vies']==0 for s in scores))

    def test_missing_and_duplicate_months_fail_without_imputation(self):
        for kwargs in ({'omit':('2015-01',)},{'duplicate':'2015-01'}):
            with self.subTest(kwargs=kwargs):
                fixture(self.path,**kwargs)
                rows=r.generate_predictions(self.path)
                self.assertEqual(len(rows),48)
                self.assertTrue(all(p['estado_previsao']=='falha' and p['previsao'] is None for p in rows))
                self.assertEqual(r.score_tables(r.join_labels(self.path,rows)),[])

    def test_invalid_counts_and_phases_are_explicit(self):
        for value,phase in ((-1,3),('NaN',3),('inf',3),(1.5,3),(10,1)):
            with self.subTest(value=value,phase=phase):
                fixture(self.path,{'2015-01':(value,phase)})
                with self.assertRaises(ValueError): r.predict_origin(self.path,'2023-11')

    def test_phase2_target_blocks_main_result_and_remains_logged(self):
        predictions=r.generate_predictions(self.path)
        fixture(self.path,{'2024-01':(340,2)})
        scored=r.join_labels(self.path,predictions)
        failed=[p for p in scored if p['mes_alvo']=='2024-01']
        self.assertTrue(all(p['fase_rotulo_no_snapshot']==2 and p['erro'] is None and p['estado_pontuacao']=='falha' for p in failed))
        self.assertTrue(all(p['periodo']=='2025' for p in r.score_tables(scored)))
        # Fase 2 é permitida como entrada histórica, não como rótulo maduro.
        self.assertTrue(all(p['estado_previsao']=='ok' for p in r.predict_origin(self.path,'2024-01')))

    def test_predictions_are_persisted_and_hashed_before_labels(self):
        raw=self.directory/'raw'; raw.mkdir()
        source=raw/'synthetic.csv'; fixture(source)
        output=self.directory/'result'
        original_join=r.join_labels
        def check_join(path,predictions):
            frozen=output/'previsoes_congeladas.csv'
            proof=json.loads((output/'congelamento_previsoes.json').read_text(encoding='utf-8'))
            self.assertEqual(r.base.sha256(frozen),proof['sha256'])
            self.assertFalse(proof['rotulos_unidos'])
            with frozen.open(encoding='utf-8-sig') as f:
                self.assertNotIn('observado',csv.DictReader(f,delimiter=';').fieldnames)
            self.assertFalse((output/'previsoes_pontuadas.csv').exists())
            return original_join(path,predictions)
        with patch.object(r,'SOURCE',source),patch.object(r,'OUT',output),patch.object(r,'verify_freeze',return_value=({'id':'SINTETICO'},{})),patch.object(r,'join_labels',side_effect=check_join) as join,patch('builtins.print'):
            self.assertEqual(r.run()['estado'],'concluida')
            self.assertEqual(join.call_count,1)
            with self.assertRaises(FileExistsError): r.run()

    def test_output_guard_preserves_source_and_existing_results(self):
        with self.assertRaises(ValueError): r.guard_output(self.path,self.directory/'subdir')
        existing=self.directory/'existing'; existing.mkdir()
        with self.assertRaises(FileExistsError): r.guard_output(self.directory/'raw'/'source.csv',existing)


if __name__=='__main__': unittest.main()
