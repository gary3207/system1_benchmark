"""Offline CLI tests. All sample rows are artificial and temporary."""
import contextlib
import importlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class CliTests(unittest.TestCase):
    def test_status_is_offline_and_configures_sol_before_astra(self):
        try:
            cli = importlib.import_module('decisionbench.cli')
        except ModuleNotFoundError:
            self.fail('Offline CLI is not implemented')
        output = io.StringIO()
        with patch('socket.socket.connect', side_effect=AssertionError('network forbidden')), contextlib.redirect_stdout(output):
            self.assertEqual(cli.main(['status']), 0)
        value = json.loads(output.getvalue())
        self.assertFalse(value['network_enabled'])
        self.assertEqual(value['reference']['primary_model'], 'gpt-6.1-sol')
        self.assertEqual(value['reference']['secondary_model'], 'gpt-6-astra')
        self.assertEqual(value['targets']['text'], 3600)
        self.assertEqual(value['targets']['image'], 900)
        self.assertEqual(value['datasets_created_by_setup'], 0)
        self.assertEqual(value['api_connectivity'], 'not_tested')


    def test_live_commands_are_blocked_before_reading_data_or_keys(self):
        cli = importlib.import_module('decisionbench.cli')
        for args in [['reference', 'missing.jsonl'],
                     ['evaluate', 'missing.jsonl', '--provider', 'openai'],
                     ['recheck', 'missing.jsonl', '--reference', 'missing-ref.jsonl', '--evaluations', 'missing-eval.jsonl']]:
            with self.subTest(args=args), patch('socket.socket.connect', side_effect=AssertionError('network forbidden')):
                output = io.StringIO()
                with contextlib.redirect_stderr(output):
                    self.assertEqual(cli.main(args), 2)
                self.assertIn('network_enabled', output.getvalue())

    def test_validate_reads_only_artificial_temporary_input(self):
        from test_core import artificial_case
        cli = importlib.import_module('decisionbench.cli')
        scratch = Path(os.environ.get('TMPDIR') or Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch')
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            dataset = Path(folder) / 'artificial-test-only.jsonl'
            dataset.write_text(json.dumps(artificial_case(), ensure_ascii=False) + '\n', encoding='utf-8')
            output = io.StringIO()
            with contextlib.redirect_stdout(output), patch('socket.socket.connect', side_effect=AssertionError('network forbidden')):
                self.assertEqual(cli.main(['validate', str(dataset)]), 0)
            value = json.loads(output.getvalue())
            self.assertEqual(value['candidate_judgments'], 1)
            self.assertEqual(value['comparison_units'], 1)
            self.assertEqual(len(list(Path(folder).iterdir())), 1)


    def test_simulated_pipeline_sol_then_only_disagreements_to_astra(self):
        from test_core import artificial_case
        cli = importlib.import_module('decisionbench.cli')
        scratch = Path(os.environ.get('TMPDIR') or Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch')
        calls = []
        def artificial_call(unit, config, stage, provider, asset_root, api_key):
            calls.append((stage, unit['unit_id']))
            model = config['evaluation'][provider]['model'] if stage == 'evaluate' else config['reference']['secondary_model' if stage == 'recheck' else 'primary_model']
            answer = not (stage == 'evaluate' and unit['unit_id'] == 'case:c2')
            return {'status': 'ok', 'answer': answer, 'model': model, 'evidence': '인공 시험값', 'usage': {}}
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            root = Path(folder)
            config = json.loads(cli.DEFAULT_CONFIG.read_text(encoding='utf-8'))
            config['network_enabled'] = True
            config_path = root / 'test-config.json'
            config_path.write_text(json.dumps(config), encoding='utf-8')
            dataset = root / 'artificial-test-only.jsonl'
            dataset.write_text(''.join(json.dumps(artificial_case(name, split='test'), ensure_ascii=False) + '\n' for name in ['c1', 'c2']), encoding='utf-8')
            def invoke(arguments):
                output, error = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
                    code = cli.main(['--config', str(config_path)] + arguments)
                self.assertEqual(code, 0, error.getvalue())
                return json.loads(output.getvalue())
            with patch.object(cli, 'call_unit', side_effect=artificial_call, create=True), \
                 patch.dict(os.environ, {'OPENAI_API_KEY': 'artificial-test-only'}), \
                 patch('socket.socket.connect', side_effect=AssertionError('network forbidden')):
                ref = root / 'ref'
                invoke(['reference', str(dataset), '--out', str(ref)])
                before = (ref / 'results.jsonl').read_bytes()
                ref_rows = [json.loads(line) for line in before.decode().splitlines()]
                self.assertEqual({r['configured_model'] for r in ref_rows}, {'gpt-6.1-sol'})
                evaluation = root / 'evaluation'
                invoke(['evaluate', str(dataset), '--provider', 'openai', '--out', str(evaluation)])
                secondary = root / 'secondary'
                invoke(['recheck', str(dataset), '--reference', str(ref / 'results.jsonl'),
                        '--evaluations', str(evaluation / 'results.jsonl'), '--out', str(secondary)])
                self.assertEqual([key for stage, key in calls if stage == 'recheck'], ['case:c2'])
                secondary_rows = [json.loads(line) for line in (secondary / 'results.jsonl').read_text(encoding='utf-8').splitlines()]
                self.assertEqual(secondary_rows[0]['configured_model'], 'gpt-6-astra')
                self.assertEqual((ref / 'results.jsonl').read_bytes(), before)
                report = root / 'report'
                summary = invoke(['report', str(dataset), '--reference', str(ref / 'results.jsonl'),
                                  '--evaluation', str(evaluation / 'results.jsonl'),
                                  '--secondary', str(secondary / 'results.jsonl'), '--out', str(report)])
                self.assertEqual(summary['review_units'], 1)
                self.assertTrue((report / 'report.html').is_file())


    def test_real_adapter_dispatch_is_exercised_only_with_mock_transport(self):
        from decisionbench import core, providers
        from test_core import artificial_case
        cli = importlib.import_module('decisionbench.cli')
        config = cli.load_config(cli.DEFAULT_CONFIG)
        config['network_enabled'] = True
        unit = core.validate_cases([artificial_case()], Path('unused'))[0]
        answer = json.dumps({'status': 'ok', 'answer': True, 'ranking': [], 'evidence': '인공 시험 근거'})
        response = {'model': 'artificial-test-only', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': answer}]}]}
        for stage, model in [('reference', 'gpt-6.1-sol'), ('recheck', 'gpt-6-astra')]:
            with patch.object(providers, 'post_json', return_value=response) as transport:
                result = cli.call_unit(unit, config, stage, 'openai', Path('unused'), 'artificial-test-only')
                self.assertTrue(result['answer'])
                self.assertEqual(transport.call_args.args[0], 'https://api.openai.com/v1/responses')
                self.assertEqual(transport.call_args.args[1]['model'], model)
        for provider, response, url in [
            ('openai', {'answers': [{'name': 'q0', 'type': 'predicate', 'probability': 0.9}]}, 'https://api.openai.com/v1/decisions'),
            ('jev', {'answers': {'q0': {'type': 'noul', 'noul': 0.9}}}, 'https://api.typesafe.ai/v1/systemone')]:
            with patch.object(providers, 'post_json', return_value=response) as transport:
                self.assertTrue(cli.call_unit(unit, config, 'evaluate', provider, Path('unused'), 'artificial-test-only')['answer'])
                self.assertEqual(transport.call_args.args[0], url)
        self.assertFalse(cli.load_config(cli.DEFAULT_CONFIG)['network_enabled'])


    def test_blocked_live_run_returns_nonzero_without_hiding_its_result(self):
        cli = importlib.import_module('decisionbench.cli')
        config = cli.load_config(cli.DEFAULT_CONFIG)
        config['network_enabled'] = True
        output = io.StringIO()
        with patch.object(cli, 'load_config', return_value=config), \
             patch.object(cli, 'run_api_command', return_value={'phase': 'blocked', 'stop_http_status': 429}), \
             contextlib.redirect_stdout(output):
            code = cli.main(['evaluate', 'artificial-not-read.jsonl', '--provider', 'openai'])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(output.getvalue())['stop_http_status'], 429)


if __name__ == '__main__':
    unittest.main()
