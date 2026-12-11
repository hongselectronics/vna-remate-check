import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="vna remate ")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.report = self.folder / "cable study.html"

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "remate", *map(str, args)],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )

    def test_demo_results_and_offline_report(self):
        result = self.cli("demo", "--html", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Synthetic", result.stdout)
        self.assertIn("REVIEW | 4 sweeps | 12 frequencies", result.stdout)
        self.assertIn("11 PASS, 1 REVIEW, 0 FAIL", result.stdout)
        self.assertIn("0.21 dB at 1200000000 Hz", result.stdout)

        html = self.report.read_text(encoding="utf-8")
        self.assertIn("<svg ", html)
        self.assertIn("<style>", html)
        self.assertNotRegex(html, r"""(?i)\b(?:src|href)=["'](?!#|data:)""")
        self.assertNotRegex(html, r"(?i)@import\s|url\(\s*https?://")
        rows = re.findall(r"<tr\b[^>]*>.*?</tr>", html, flags=re.DOTALL)
        review_rows = [row for row in rows if ">REVIEW<" in row]
        self.assertEqual(len(review_rows), 1)
        self.assertIn(">1200000000<", review_rows[0])
        self.assertIn(">0.21<", review_rows[0])

    def test_check_returns_one_for_review(self):
        result = self.cli("demo", "--check")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("REVIEW", result.stdout)

    def test_custom_csv_and_escaped_description(self):
        first = self.folder / "cable & A.csv"
        second = self.folder / "cable B.csv"
        first.write_text("frequency_hz,s21_db\n100,-0.20\n", encoding="utf-8")
        second.write_text("frequency_hz,s21_db\n100,-0.30\n", encoding="utf-8")
        args = ("analyze", first, second, "--allowance-db", "0.05", "--check")
        result = self.cli(*args, "--limit-db", "0.35", "--html", self.report,
                          "--description", "Unit <A> & adapter")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 PASS, 0 REVIEW, 0 FAIL", result.stdout)
        html = self.report.read_text(encoding="utf-8")
        self.assertIn("Unit &lt;A&gt; &amp; adapter", html)
        self.assertNotIn("Unit <A>", html)
        self.assertIn("cable &amp; A.csv", html)

        result = self.cli(*args, "--limit-db", "0.14", "--html", self.report)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("0 PASS, 0 REVIEW, 1 FAIL", result.stdout)
        self.assertIn(">FAIL<", self.report.read_text(encoding="utf-8"))

    def test_invalid_sweep_preserves_existing_report(self):
        original = b"Previous study\r\n"
        self.report.write_bytes(original)
        valid, invalid = self.folder / "valid.csv", self.folder / "invalid.csv"
        valid.write_text("frequency_hz,s21_db\n100,-0.20\n", encoding="utf-8")
        invalid.write_text("frequency_hz,s21_db\n100,NaN\n", encoding="utf-8")
        result = self.cli("analyze", valid, invalid, "--limit-db", "1",
                          "--allowance-db", "0", "--html", self.report)
        self.assertEqual(result.returncode, 2)
        self.assertIn(invalid.name, result.stderr)
        self.assertIn("s21_db", result.stderr)
        self.assertEqual(self.report.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
