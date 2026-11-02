"""Artificial transport fixtures; not benchmark reference answers."""
import importlib
import json
import unittest
from pathlib import Path


class CodexReferenceTests(unittest.TestCase):
    def test_batches_keep_whole_ranking_groups_and_image_budget(self):
        try:
            module = importlib.import_module('decisionbench.codex_reference')
        except ModuleNotFoundError:
            self.fail('Codex reference batcher is missing')
        units = []
        for index in range(5):
            cases = [{'id': f'c{index}_{j}', 'modality': 'image', 'images': [f'{index}_{j}.png']} for j in range(5)]
            units.append({'unit_id': f'rank:g{index}', 'task': 'score', 'cases': cases})
        batches = module.make_batches(units, max_candidates=80, max_images=10)
        self.assertEqual([len(batch) for batch in batches], [2, 2, 1])
        self.assertEqual(sum(len(batch) for batch in batches), 5)


    def test_batch_payload_and_actual_cli_answer_validation(self):
        from decisionbench import core
        from test_core import artificial_case
        module = importlib.import_module('decisionbench.codex_reference')
        self.assertTrue(callable(getattr(module, 'batch_payload', None)), 'Batch reference payload is missing')
        unit = core.validate_cases([artificial_case()], Path('unused'))[0]
        unit['cases'][0]['provenance'] = {'private_oracle': 'DO_NOT_SEND'}
        body, schema = module.batch_payload([unit], {})
        self.assertNotIn('DO_NOT_SEND', json.dumps(body))
        self.assertNotIn('fingerprint', json.dumps(body))
        self.assertEqual(schema['properties']['results']['minItems'], 1)
        raw = {'results': [{'unit_id': unit['unit_id'], 'status': 'ok', 'answer': True, 'ranking': [], 'evidence': '인공 시험 근거'}]}
        records = module.normalize_batch(raw, [unit], 'dataset-test-only', 'gpt-6.1-sol', 'reference', 'b0001')
        self.assertEqual(records[0]['transport'], 'codex-cli-chatgpt-oauth')
        self.assertEqual(records[0]['model'], 'unknown')
        self.assertEqual(records[0]['configured_model'], 'gpt-6.1-sol')
        with self.assertRaises(ValueError):
            module.normalize_batch({'results': []}, [unit], 'x', 'gpt-6.1-sol', 'reference', 'b0001')
        bad = {'results': [dict(raw['results'][0], answer='true')]}
        with self.assertRaises(ValueError):
            module.normalize_batch(bad, [unit], 'x', 'gpt-6.1-sol', 'reference', 'b0001')


    def test_partial_run_resumes_without_regenerating_completed_batches(self):
        import os
        import tempfile
        from test_core import artificial_case
        module = importlib.import_module('decisionbench.codex_reference')
        self.assertTrue(callable(getattr(module, 'generate_references', None)), 'Resumable reference execution is missing')
        scratch = Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch'
        calls = []
        def artificial_invoke(batch, asset_root, executable, model, attempt_dir, timeout):
            calls.extend(u['unit_id'] for u in batch)
            return {'results': [{'unit_id': u['unit_id'], 'status': 'ok', 'answer': True,
                                 'ranking': [], 'evidence': '인공 시험 근거'} for u in batch]}, {'usage': {'input_tokens': 10, 'output_tokens': 2}, 'returncode': 0}
        with tempfile.TemporaryDirectory(dir=scratch) as directory:
            root = Path(directory)
            data = root / 'artificial.jsonl'
            data.write_text(''.join(json.dumps(artificial_case(f'c{i}'), ensure_ascii=False) + '\n' for i in range(2)), encoding='utf-8')
            out = root / 'reference'
            first = module.generate_references(data, out, Path('artificial.exe'), max_candidates=1,
                                               max_batches=1, invoke=artificial_invoke)
            self.assertEqual(first['phase'], 'partial')
            self.assertEqual(first['finished_units'], 1)
            second = module.generate_references(data, out, Path('artificial.exe'), max_candidates=1,
                                                resume=True, invoke=artificial_invoke)
            self.assertEqual(second['phase'], 'complete')
            self.assertEqual(second['finished_units'], 2)
            self.assertEqual(len(calls), 2)
            self.assertEqual(len((out / 'results.jsonl').read_text(encoding='utf-8').splitlines()), 2)
            with self.assertRaises(FileExistsError):
                module.generate_references(data, out, Path('artificial.exe'), invoke=artificial_invoke)


    def test_cli_transport_preserves_only_final_answer_and_usage(self):
        import os
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch
        from decisionbench import core
        from test_core import artificial_case
        module = importlib.import_module('decisionbench.codex_reference')
        self.assertTrue(callable(getattr(module, 'invoke_cli', None)), 'Codex transport is missing')
        scratch = Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch'
        unit = core.validate_cases([artificial_case()], Path('unused'))[0]
        def artificial_run(argv, **kwargs):
            self.assertEqual(argv[argv.index('--model') + 1], 'gpt-6.1-sol')
            self.assertEqual(argv[argv.index('--sandbox') + 1], 'read-only')
            self.assertNotIn('--dangerously-bypass-approvals-and-sandbox', argv)
            result = {'results': [{'unit_id': unit['unit_id'], 'status': 'ok', 'answer': True, 'ranking': [], 'evidence': '인공 시험 근거'}]}
            Path(argv[argv.index('--output-last-message') + 1]).write_text(json.dumps(result), encoding='utf-8')
            events = [{'type': 'item.completed', 'item': {'type': 'reasoning', 'text': 'DO_NOT_PERSIST_PRIVATE_REASONING'}},
                      {'type': 'turn.completed', 'usage': {'input_tokens': 10, 'output_tokens': 2}}]
            return SimpleNamespace(returncode=0, stdout='\n'.join(json.dumps(e) for e in events).encode(), stderr=b'')
        with tempfile.TemporaryDirectory(dir=scratch) as directory:
            target = Path(directory) / 'attempt'
            target.mkdir()
            with patch.object(module.subprocess, 'run', side_effect=artificial_run):
                raw, metadata = module.invoke_cli([unit], Path('unused'), Path('artificial.exe'), 'gpt-6.1-sol', target, 60)
            self.assertTrue(raw['results'][0]['answer'])
            self.assertEqual(metadata['usage']['input_tokens'], 10)
            self.assertEqual(metadata['tool_item_types'], [])
            for path in target.iterdir():
                self.assertNotIn('DO_NOT_PERSIST_PRIVATE_REASONING', path.read_text(encoding='utf-8'))


    def test_recheck_rejects_foreign_ids_fingerprints_and_nonprimary_stage(self):
        import os
        import tempfile
        from decisionbench import core
        from test_core import artificial_case
        module = importlib.import_module('decisionbench.codex_reference')
        scratch = Path(os.environ['HERMES_HOME']) / 'cache' / 'scratch'
        with tempfile.TemporaryDirectory(dir=scratch) as directory:
            root = Path(directory)
            data = root / 'artificial.jsonl'
            data.write_text(json.dumps(artificial_case()), encoding='utf-8')
            units, fingerprint = core.load_dataset(data)
            unit = units[0]
            original = dict(unit_id=unit['unit_id'], fingerprint=unit['fingerprint'], task=unit['task'],
                            status='ok', answer=True, ranking=[], evidence='인공 시험 근거',
                            stage='reference', dataset_fingerprint=fingerprint)
            def forbidden(*args):
                self.fail('Invalid recheck inputs must not invoke a model')
            for changes in ({'unit_id': 'case:foreign'}, {'dataset_fingerprint': 'foreign'}, {'stage': 'recheck'}):
                with self.subTest(changes=changes):
                    source = root / 'artificial-primary.jsonl'
                    source.write_text(json.dumps(dict(original, **changes)), encoding='utf-8')
                    with self.assertRaises(ValueError):
                        module.generate_references(data, root / 'must-not-exist', Path('artificial.exe'),
                                                   source_reference=source, invoke=forbidden)
                    self.assertFalse((root / 'must-not-exist').exists())
            source.write_text(json.dumps(original), encoding='utf-8')
            result = module.generate_references(data, root / 'must-not-exist', Path('artificial.exe'),
                                                source_reference=source, invoke=forbidden)
            self.assertEqual(result['expected_units'], 0)


    def test_interrupt_cancels_queued_batches_before_executor_waits(self):
        import os
        import tempfile
        import threading
        from unittest.mock import patch
        from test_core import artificial_case
        module = importlib.import_module('decisionbench.codex_reference')
        scratch = Path(os.environ['HERMES_HOME']) / 'cache' / 'scratch'
        started, release = threading.Event(), threading.Event()
        calls = []
        def artificial_invoke(batch, *args):
            calls.extend(u['unit_id'] for u in batch)
            started.set()
            self.assertTrue(release.wait(5), 'Artificial worker was not released')
            return {'results': [{'unit_id': u['unit_id'], 'status': 'ok', 'answer': True,
                                 'ranking': [], 'evidence': '인공 시험 근거'} for u in batch]}, {'usage': {}}
        timer = threading.Timer(0.1, release.set)
        def interrupt(futures):
            self.assertTrue(started.wait(5), 'Artificial worker did not start')
            timer.start()
            raise KeyboardInterrupt('Artificial cancellation')
        with tempfile.TemporaryDirectory(dir=scratch) as directory:
            root = Path(directory)
            data = root / 'artificial.jsonl'
            data.write_text(''.join(json.dumps(artificial_case(f'c{i}')) + '\n' for i in range(4)), encoding='utf-8')
            out = root / 'reference'
            with patch.object(module, 'as_completed', side_effect=interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    module.generate_references(data, out, Path('artificial.exe'), max_candidates=1,
                                               concurrency=1, invoke=artificial_invoke)
            timer.join()
            self.assertEqual(len(calls), 1, 'Queued batches must not consume additional model calls after interrupt')
            self.assertEqual(len(list((out / 'batches').glob('*/normalized.json'))), 1)
            self.assertEqual(json.loads((out / 'run.json').read_text(encoding='utf-8'))['phase'], 'interrupted')


if __name__ == '__main__':
    unittest.main()
