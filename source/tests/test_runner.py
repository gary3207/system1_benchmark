"""Storage tests use only explicit artificial operations; no model calls."""
import importlib
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

SCRATCH = Path(os.environ.get('TMPDIR') or Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch')
SCRATCH.mkdir(parents=True, exist_ok=True)


class RunnerTests(unittest.TestCase):
    def test_partial_failures_are_persisted_without_secret_error_bodies(self):
        try:
            runner = importlib.import_module('decisionbench.runner')
        except ModuleNotFoundError:
            self.fail('Run storage is not implemented')
        units = [{'unit_id': name, 'task': 'predicate', 'fingerprint': name,
                  'cases': [{'id': name}]} for name in ['ok', 'bad']]
        def artificial_operation(unit):
            if unit['unit_id'] == 'bad':
                raise RuntimeError('do-not-save-this-secret')
            return {'status': 'ok', 'answer': True, 'model': 'artificial-test-only'}
        with tempfile.TemporaryDirectory(dir=SCRATCH) as folder:
            out = Path(folder) / 'run'
            manifest = runner.run_units(units, {'stage': 'test_fixture', 'configured_model': 'artificial-test-only'},
                                        out, artificial_operation, concurrency=2)
            self.assertEqual(manifest['phase'], 'complete')
            self.assertEqual(manifest['success_units'], 1)
            self.assertEqual(manifest['error_units'], 1)
            rows = [json.loads(line) for line in (out / 'results.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(rows), 2)
            self.assertNotIn('do-not-save-this-secret', (out / 'results.jsonl').read_text(encoding='utf-8'))
            failed = next(row for row in rows if row['status'] == 'error')
            self.assertEqual(failed['error_location']['function'], 'artificial_operation')
            self.assertGreater(failed['error_location']['line'], 0)
            with closing(sqlite3.connect(out / 'results.sqlite3')) as db:
                self.assertEqual(db.execute('select count(*) from results').fetchone()[0], 2)
            with self.assertRaises(FileExistsError):
                runner.run_units(units, {}, out, artificial_operation)


    def test_interrupt_cancels_queued_operations(self):
        import threading
        from unittest.mock import patch
        runner = importlib.import_module('decisionbench.runner')
        units = [{'unit_id': str(i), 'task': 'predicate', 'fingerprint': str(i),
                  'cases': [{'id': str(i)}]} for i in range(4)]
        started, release = threading.Event(), threading.Event()
        calls = []
        def artificial_operation(unit):
            calls.append(unit['unit_id'])
            started.set()
            self.assertTrue(release.wait(5))
            return {'status': 'ok', 'answer': True}
        timer = threading.Timer(0.1, release.set)
        def interrupt(futures):
            self.assertTrue(started.wait(5))
            timer.start()
            raise KeyboardInterrupt('Artificial cancellation')
        with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
            out = Path(directory) / 'run'
            with patch.object(runner, 'as_completed', side_effect=interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    runner.run_units(units, {}, out, artificial_operation, concurrency=1)
            timer.join()
            self.assertEqual(len(calls), 1, 'Pending paid operations must not run after cancellation')
            self.assertEqual(json.loads((out / 'run.json').read_text())['phase'], 'interrupted')


    def test_progress_snapshots_follow_committed_results_without_polluting_stdout(self):
        import contextlib
        import io
        from unittest.mock import patch
        runner = importlib.import_module('decisionbench.runner')
        units = [{'unit_id': str(i), 'task': 'predicate', 'fingerprint': str(i),
                  'cases': [{'id': str(i)}]} for i in range(2)]
        snapshots, stdout, stderr = [], io.StringIO(), io.StringIO()
        original = runner._manifest
        def snapshot(path, value):
            original(path, value)
            snapshots.append(dict(value))
        with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
            out = Path(directory) / 'run'
            with patch.object(runner, '_manifest', side_effect=snapshot), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                runner.run_units(units, {}, out, lambda unit: {'status': 'ok', 'answer': True})
            running = [item['finished_units'] for item in snapshots if item['phase'] == 'running']
            self.assertEqual(running, [0, 1, 2])
            self.assertEqual(stdout.getvalue(), '')
            event = json.loads(stderr.getvalue().strip())
            self.assertEqual(event['event'], 'evaluation_progress')
            self.assertEqual(event['finished_units'], 2)
            self.assertEqual(event['expected_units'], 2)
            with closing(sqlite3.connect(out / 'results.sqlite3')) as db:
                self.assertEqual(db.execute('select count(*) from results').fetchone()[0], 2)


    def test_shared_access_or_rate_limit_stops_new_requests(self):
        from decisionbench.providers import ProviderError
        runner = importlib.import_module('decisionbench.runner')
        units = [{'unit_id': str(i), 'task': 'predicate', 'fingerprint': str(i),
                  'cases': [{'id': str(i)}]} for i in range(4)]
        for status in (401, 403, 429):
            with self.subTest(status=status), tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
                calls = []
                def artificial_operation(unit):
                    calls.append(unit['unit_id'])
                    if unit['unit_id'] == '1':
                        raise ProviderError(status=status)
                    return {'status': 'ok', 'answer': True}
                out = Path(directory) / 'run'
                manifest = runner.run_units(units, {}, out, artificial_operation, concurrency=1)
                self.assertEqual(calls, ['0', '1'])
                self.assertEqual(manifest['phase'], 'blocked')
                self.assertEqual(manifest['finished_units'], 2)
                self.assertEqual(manifest['expected_units'], 4)
                self.assertEqual(manifest['success_units'], 1)
                self.assertEqual(manifest['error_units'], 1)
                self.assertEqual(manifest['stop_http_status'], status)
                self.assertEqual(len((out / 'results.jsonl').read_text().splitlines()), 2)


    def test_long_retry_after_is_not_shortened_into_an_early_retry(self):
        from unittest.mock import patch
        from decisionbench.providers import ProviderError
        runner = importlib.import_module('decisionbench.runner')
        unit = {'unit_id': 'limited', 'task': 'predicate', 'fingerprint': 'limited', 'cases': [{'id': 'limited'}]}
        calls = []
        def artificial_operation(value):
            calls.append(value['unit_id'])
            raise ProviderError(status=429, retry_after=1728)
        with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
            out = Path(directory) / 'run'
            with patch.object(runner.time, 'sleep') as sleep:
                manifest = runner.run_units([unit], {}, out, artificial_operation, max_attempts=2)
            self.assertEqual(len(calls), 1)
            sleep.assert_not_called()
            self.assertEqual(manifest['phase'], 'blocked')
            row = json.loads((out / 'results.jsonl').read_text())
            self.assertEqual(row['retry_after_seconds'], 1728)


if __name__ == '__main__':
    unittest.main()
