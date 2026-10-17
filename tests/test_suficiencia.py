"""Provas dos cortes e da instrumentação do benchmark congelado."""
import csv
import math
from pathlib import Path
import tempfile
import unittest
from scripts import medir_suficiencia as bench


class BenchmarkTests(unittest.TestCase):
    def test_nearest_rank_not_interpolated(self):
        self.assertEqual(bench.percentile(list(range(1, 31)), .95), 29)
        self.assertEqual(bench.percentile(list(range(1, 201)), .95), 190)
        self.assertEqual(bench.percentile([9, 1, 3, 7], .5), 3)
        with self.assertRaises(ValueError):
            bench.percentile([], .95)

    def test_prefix_ignores_future_values_before_interpretation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'fixture.csv'
            months = bench.base.month_range('2014-01', '2017-11')
            with path.open('w', newline='') as stream:
                writer = csv.writer(stream, delimiter=';')
                writer.writerow(['ano', 'mes', 'fmun_cod', 'roubo_rua', 'fase'])
                for month in months:
                    year, number = month.split('-')
                    writer.writerow([year, number, '3304557', 42, 3])
                # Mesmo mês de desenvolvimento ainda indisponível; reserva ilegível também.
                writer.writerow([2017, 12, '3304557', 'NAO_LER', 'NAO_LER'])
                writer.writerow([2024, 1, '3304557', 'NAO_LER', 'NAO_LER'])
            self.assertEqual(bench.load_prefix(path, '2017-11'), [42]*47)
            with self.assertRaises(ValueError):
                bench.load_prefix(path, '2024-01')

    def test_missing_prefix_month_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'fixture.csv'
            path.write_text('ano;mes;fmun_cod;roubo_rua;fase\n2017;11;3304557;42;3\n')
            with self.assertRaises(ValueError):
                bench.load_prefix(path, '2017-11')

    def test_last_value_matches_frozen_formula(self):
        history = [100+i for i in range(47)]
        self.assertEqual(bench.infer('ultimo_valor', history[-1]),
                         bench.base.forecast_baselines(history)['ultimo_valor'])
        for invalid in (-1, math.nan, math.inf):
            with self.assertRaises(ValueError):
                bench.infer('ultimo_valor', invalid)

    @unittest.skipUnless(bench.os.name == 'nt', 'API nativa Windows')
    def test_memory_includes_resident_allocation(self):
        before = bench.peak_working_set()
        block = bytearray(32*1024*1024)
        for i in range(0, len(block), 4096):
            block[i] = 1
        after = bench.peak_working_set()
        self.assertGreaterEqual(after, before)
        self.assertGreater(after, len(block))


if __name__ == '__main__':
    unittest.main()
