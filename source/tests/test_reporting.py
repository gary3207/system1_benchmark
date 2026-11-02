"""Reports tested with deliberately artificial in-memory rows only."""
import importlib
import os
from pathlib import Path
import tempfile
import unittest

from test_core import artificial_case

SCRATCH = Path(os.environ.get('TMPDIR') or Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch')


class ReportTests(unittest.TestCase):
    def test_report_keeps_disagreements_and_escapes_untrusted_cells(self):
        from decisionbench import core
        try:
            reporting = importlib.import_module('decisionbench.reporting')
        except ModuleNotFoundError:
            self.fail('Offline reporting is missing')
        with tempfile.TemporaryDirectory(dir=SCRATCH) as folder:
            root = Path(folder)
            unit = core.validate_cases([artificial_case(input='=단위 시험용 <태그>입니다.')], root)[0]
            base = {'unit_id': unit['unit_id'], 'fingerprint': unit['fingerprint'], 'task': 'predicate'}
            reference = dict(base, status='ok', answer=True, evidence='<script>시험</script>')
            evaluation = dict(base, status='ok', answer=False, model='artificial-test-only')
            out = root / 'report'
            summary = reporting.write_report([unit], {unit['unit_id']: reference}, {unit['unit_id']: evaluation}, out)
            self.assertEqual(summary['review_units'], 1)
            text = (out / 'report.html').read_text(encoding='utf-8')
            self.assertIn('&lt;script&gt;', text)
            self.assertNotIn('<script>시험', text)
            review = (out / 'review.csv').read_text(encoding='utf-8-sig')
            self.assertIn("'=단위 시험용", review)
            with self.assertRaises(FileExistsError):
                reporting.write_report([unit], {unit['unit_id']: reference}, {}, out)


if __name__ == '__main__':
    unittest.main()
