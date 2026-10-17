"""Casos sintéticos identificados, sem substituição de dados reais do projeto."""

import csv
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import avaliar_baselines as b


def synthetic_series():
    return {month: b.Observation(index + 1, 3) for index, month in enumerate(b.month_range(b.HISTORY_START, b.TARGET_END))}


class BaselinesTests(unittest.TestCase):
    def test_h2_uses_target_month_last_year_and_latest_windows(self):
        history = list(range(1, 49))
        forecasts = b.forecast_baselines(history)
        self.assertEqual(forecasts, {"ultimo_valor": 48.0, "sazonal_ingenuo": 38.0, "media3": 47.0, "media12": 42.5})
        self.assertEqual(b.seasonal_scale(history), 12)
        self.assertEqual(b.shift_month("2024-01", -12), "2023-01")

    def test_intermediate_month_and_target_never_enter_origin_history(self):
        series = synthetic_series()
        original = [r for r in b.evaluate_development(series) if r["mes_alvo"] == "2018-01"]
        series["2017-12"] = b.Observation(1_000_000, 3)
        series["2018-01"] = b.Observation(2_000_000, 3)
        altered = [r for r in b.evaluate_development(series) if r["mes_alvo"] == "2018-01"]
        self.assertEqual([r["previsao"] for r in original], [r["previsao"] for r in altered])
        self.assertEqual([r["escala_mase"] for r in original], [r["escala_mase"] for r in altered])
        self.assertTrue(all(r["historico_fim"] == "2017-11" and r["n_meses_historico"] == 47 for r in altered))
        self.assertTrue(all(r["observado"] == 2_000_000 for r in altered))

    def test_loader_ignores_values_after_development_including_invalid_reserve(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "synthetic.csv"
            fields = ["fmun_cod", "ano", "mes", "fase", "roubo_rua"]
            def write(reserve_value):
                with path.open("w", encoding="latin-1", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";")
                    writer.writeheader()
                    for month, obs in synthetic_series().items():
                        year, number = month.split("-")
                        writer.writerow(dict(fmun_cod=b.MUNICIPALITY, ano=year, mes=number, fase=3, roubo_rua=obs.value))
                    writer.writerow(dict(fmun_cod=b.MUNICIPALITY, ano=2024, mes=1, fase="INVALID", roubo_rua=reserve_value))
            write("NaN")
            first = b.load_development_series(path)
            write("999999999")
            self.assertEqual(first, b.load_development_series(path))
            self.assertNotIn("2024-01", first)
            self.assertEqual(max(first), "2023-10")

    def test_missing_month_and_unmature_target_fail_explicitly(self):
        series = synthetic_series()
        del series["2015-04"]
        with self.assertRaises(KeyError):
            b.evaluate_development(series)
        series = synthetic_series()
        series["2023-10"] = b.Observation(10, 2)
        with self.assertRaisesRegex(ValueError, "fase 3"):
            b.evaluate_development(series)

    def test_metrics_sign_scale_and_zero_denominator(self):
        rows = [{"erro": 2.0, "escala_mase": 2.0}, {"erro": -4.0, "escala_mase": 4.0}]
        score = b.metrics(rows)
        self.assertEqual(score["mae"], 3)
        self.assertAlmostEqual(score["rmse"], math.sqrt(10))
        self.assertEqual(score["vies"], -1)
        self.assertEqual(score["mase"], 1)
        self.assertIsNone(b.seasonal_scale([5] * 36))
        self.assertIsNone(b.metrics([{"erro": 1, "escala_mase": None}])["mase"])

    def test_coverage_and_reference_are_identical_across_methods(self):
        predictions = b.evaluate_development(synthetic_series())
        self.assertEqual(len(predictions), 280)
        self.assertEqual(min(r["mes_alvo"] for r in predictions), "2018-01")
        self.assertEqual(max(r["mes_alvo"] for r in predictions), "2023-10")
        totals, annual = b.score_tables(predictions)
        self.assertTrue(all(r["n_origens"] == 70 for r in totals))
        self.assertEqual(len(annual), 24)
        self.assertEqual(next(r for r in totals if r["metodo"] == "sazonal_ingenuo")["ganho_mae_vs_sazonal"], 0)
        with self.assertRaisesRegex(ValueError, "mesmas origens"):
            b.score_tables(predictions[:-1])

    def test_perfect_reference_produces_no_percentage_gain(self):
        series = {month: b.Observation(5, 3) for month in synthetic_series()}
        totals, _ = b.score_tables(b.evaluate_development(series))
        self.assertTrue(all(r["mae"] == 0 and r["ganho_mae_vs_sazonal"] is None and r["mase"] is None for r in totals))

    def test_tie_rule_is_predeclared(self):
        scores = [{"metodo": m, "mae": 10.0, "rmse": 12.0, "vies": 1.0} for m in b.METHODS]
        self.assertEqual(b.choose_baseline(scores), "ultimo_valor")
        scores[0]["mae"] = 11.01
        self.assertEqual(b.choose_baseline(scores), "sazonal_ingenuo")

    def test_output_cannot_overwrite_source_or_existing_results(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            raw = base / "raw"
            raw.mkdir()
            source = raw / "synthetic.csv"
            source.write_text("synthetic fixture", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "pasta da fonte"):
                b.run(source, raw / "results")
            existing = base / "existing"
            existing.mkdir()
            with self.assertRaises(FileExistsError):
                b.run(source, existing)
            self.assertEqual(source.read_text(encoding="utf-8"), "synthetic fixture")


if __name__ == "__main__":
    unittest.main()
