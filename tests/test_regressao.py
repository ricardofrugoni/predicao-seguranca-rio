"""Testes sintéticos da receita direta h2; nenhum dado de reserva utilizado."""

import math
from unittest.mock import patch
import unittest

from scripts import avaliar_baselines as base
from scripts import avaliar_regressao as model


def series():
    return {m: base.Observation(10 + 3 * j, 3) for j, m in enumerate(base.month_range(base.HISTORY_START, base.TARGET_END))}


class RegressionTests(unittest.TestCase):
    def test_exact_line_with_h2_alignment(self):
        history = [10 + 3 * j for j in range(47)]
        fit = model.fit_h2(history)
        self.assertEqual(fit.pairs, 45)
        self.assertAlmostEqual(fit.intercept, 6)
        self.assertAlmostEqual(fit.slope, 1)
        self.assertAlmostEqual(fit.train_mse, 0)
        self.assertAlmostEqual(model.predict(fit, history[-1]), history[-1] + 6)

    def test_supervised_rows_stop_at_u_t_minus_2(self):
        rows = model.evaluate_development(series())
        self.assertEqual(len(rows), 70)
        first, last = rows[0], rows[-1]
        self.assertEqual((first['mes_alvo'], first['historico_fim'], first['origem_ajuste_fim'], first['n_pares_ajuste']), ('2018-01','2017-11','2017-09',45))
        self.assertEqual((last['mes_alvo'],last['historico_fim'],last['origem_ajuste_fim'],last['n_pares_ajuste']),('2023-10','2023-08','2023-06',114))
        self.assertTrue(all(r['estado']=='ok' and abs(r['erro'])<1e-8 for r in rows))
        self.assertTrue(all(r['mse_ajuste'] <= r['mse_ajuste_persistencia']+1e-8 for r in rows))

    def test_unavailable_months_change_truth_but_not_fit_or_forecast(self):
        data=series(); original=model.evaluate_development(data)[0]
        data['2017-12']=base.Observation(999999,3)
        data['2018-01']=base.Observation(888888,3)
        data['2024-01']=base.Observation(777777,3)
        changed=model.evaluate_development(data)[0]
        for key in ['previsao','intercepto','peso','mse_ajuste','escala_mase']:
            self.assertAlmostEqual(original[key],changed[key])
        self.assertEqual(changed['observado'],888888)

    def test_zero_variance_and_invalid_inputs_fail(self):
        for history in [[7]*36,list(range(35)),list(range(35))+[math.nan],list(range(35))+[-1]]:
            with self.assertRaises(model.InvalidModel):model.fit_h2(history)

    def test_negative_forecast_not_clipped(self):
        with self.assertRaises(model.InvalidModel):model.predict(model.Fit(-10,0,40,1),5)
        with self.assertRaises(model.InvalidModel):model.predict(model.Fit(math.inf,0,40,1),5)

    def test_fit_failures_kept_and_prevent_selection(self):
        data={m:base.Observation(7,3) for m in series()}
        rows=model.evaluate_development(data)
        self.assertEqual(len(rows),70)
        self.assertTrue(all(r['estado']=='falha' and r['previsao'] is None and r['motivo'] for r in rows))
        self.assertEqual(model.score_complete(rows,[]),([],[]))

    def test_negative_output_failure_keeps_coefficients(self):
        with patch.object(model,'fit_h2',return_value=model.Fit(-10,0,45,1)):
            rows=model.evaluate_development(series())
        self.assertTrue(all(r['estado']=='falha' and r['intercepto']==-10 and r['previsao'] is None for r in rows))

    def test_frozen_labels_must_match(self):
        data=series(); rows=model.evaluate_development(data); baselines=base.evaluate_development(data)
        totals,annual=model.score_complete(rows,baselines)
        self.assertEqual(len(totals),5)
        self.assertEqual(len(annual),30)
        self.assertTrue(all(r['n_origens']==70 for r in totals))
        baselines[0]['observado']+=1
        with self.assertRaisesRegex(ValueError,'rótulos diferentes'):model.score_complete(rows,baselines)


if __name__=='__main__':unittest.main()
