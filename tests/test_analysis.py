import csv
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from remate.analysis import analyze


class SweepAnalysisTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def sweep(self, name, rows, columns=("frequency_hz", "s21_db")):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(columns)
            writer.writerows(rows)
        return path

    def test_unsorted_sweeps_align_by_frequency_and_convert_to_loss(self):
        first = self.sweep("first.csv", [(200, "-1.25"), (100, "-0.25")])
        second = self.sweep("second.csv", [(100, "-0.50"), (200, "-1.00")])
        study = analyze([first, second], limit_db=2, allowance_db=0.125)

        self.assertEqual(len(study.runs), 2)
        self.assertEqual([p.frequency_hz for p in study.points], [100, 200])
        low, high = study.points
        self.assertEqual(tuple(low.losses_db), (0.25, 0.50))
        self.assertEqual(tuple(high.losses_db), (1.25, 1.00))
        self.assertEqual(low.lower_db, 0.125)
        self.assertEqual(low.upper_db, 0.625)
        self.assertEqual(high.spread_db, 0.25)
        self.assertEqual(study.verdict, "PASS")

    def test_decimal_boundary_decisions(self):
        # A binary float calculation of 0.1 + 0.2 can exceed 0.3.
        for loss_a, loss_b, expected in [
            ("0.1", "0.1", "PASS"),
            ("0.5", "0.55", "REVIEW"),
            ("0.5001", "0.55", "FAIL"),
        ]:
            with self.subTest(loss_a=loss_a, loss_b=loss_b):
                a = self.sweep("a.csv", [(100, "-" + loss_a)])
                b = self.sweep("b.csv", [(100, "-" + loss_b)])
                study = analyze(
                    [a, b], limit_db=Decimal("0.3"), allowance_db=Decimal("0.2")
                )
                self.assertEqual(study.points[0].verdict, expected)
                self.assertEqual(study.verdict, expected)

    def test_worst_frequency_sets_the_overall_verdict(self):
        for values, expected_points, expected_study in [
            ([-1, -2], ["PASS", "REVIEW"], "REVIEW"),
            ([-1, -2, -3], ["PASS", "REVIEW", "FAIL"], "FAIL"),
        ]:
            with self.subTest(expected_study=expected_study):
                rows = list(enumerate(values, start=1))
                a = self.sweep("a.csv", rows)
                b = self.sweep("b.csv", rows)
                study = analyze([a, b], limit_db=2, allowance_db=0.25)
                self.assertEqual([p.verdict for p in study.points], expected_points)
                self.assertEqual(study.verdict, expected_study)

    def test_zero_limit_and_allowance_are_valid(self):
        a = self.sweep("a.csv", [(1, 0)])
        b = self.sweep("b.csv", [(1, 0)])
        self.assertEqual(analyze([a, b], limit_db=0, allowance_db=0).verdict, "PASS")

    def test_requires_two_distinguishable_sweep_files(self):
        a = self.sweep("first/run.csv", [(100, -1)])
        b = self.sweep("second/run.csv", [(100, -1)])
        for paths in ([], [a], [a, a], [a, b]):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                analyze(paths, limit_db=2, allowance_db=0)

    def test_mismatched_grids_are_rejected(self):
        valid = self.sweep("good.csv", [(100, -1), (200, -2)])
        for rows in [[(100, -1)], [(100, -1), (201, -2)]]:
            with self.subTest(rows=rows):
                other = self.sweep("other.csv", rows)
                with self.assertRaises(ValueError):
                    analyze([valid, other], limit_db=2, allowance_db=0)

    def test_invalid_data_is_rejected_even_when_sweep_grids_agree(self):
        cases = {
            "duplicate frequency": [(100, -1), (100, -1), (200, -2)],
            "zero frequency": [(0, -1), (200, -2)],
            "negative frequency": [(-100, -1), (200, -2)],
            "infinite frequency": [("inf", -1), (200, -2)],
            "nonnumeric frequency": [("one", -1), (200, -2)],
            "NaN magnitude": [(100, "NaN"), (200, -2)],
            "infinite magnitude": [(100, "-inf"), (200, -2)],
            "missing magnitude": [(100, ""), (200, -2)],
            "empty sweep": [],
        }
        for label, rows in cases.items():
            with self.subTest(label=label):
                first = self.sweep("first.csv", rows)
                other = self.sweep("other.csv", rows)
                with self.assertRaises(ValueError):
                    analyze([first, other], limit_db=2, allowance_db=0)

    def test_expected_column_names_are_required(self):
        good = self.sweep("good.csv", [(100, -1)])
        other = self.sweep("other.csv", [(100, -2)], ("frequency_mhz", "s21_db"))
        with self.assertRaises(ValueError):
            analyze([good, other], limit_db=2, allowance_db=0)

    def test_invalid_thresholds_are_rejected(self):
        a = self.sweep("a.csv", [(100, -1)])
        b = self.sweep("b.csv", [(100, -1)])
        for field in ("limit_db", "allowance_db"):
            for value in (-1, float("nan"), float("inf")):
                settings = {"limit_db": 2, "allowance_db": 0}
                settings[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    analyze([a, b], **settings)


if __name__ == "__main__":
    unittest.main()
