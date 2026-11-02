"""Offline synthetic planning checks; tiny rendered fixtures are artificial, not a benchmark run."""
import importlib
import importlib.util
import os
import tempfile
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from decisionbench import core


class GeneratorTests(unittest.TestCase):
    def generator(self):
        self.assertIsNotNone(importlib.util.find_spec('decisionbench.generate'), 'Generator is missing')
        return importlib.import_module('decisionbench.generate')

    def scratch(self):
        root = Path(os.environ['HERMES_HOME']) / 'cache' / 'scratch'
        root.mkdir(parents=True, exist_ok=True)
        return tempfile.TemporaryDirectory(prefix='artificial-generator-test-', dir=root)

    def test_plan_exact_quotas_and_reproducibility(self):
        generator = self.generator()
        cases, facts = generator.plan_cases(seed=418)
        self.assertEqual((cases, facts), generator.plan_cases(seed=418))
        self.assertNotEqual(cases, generator.plan_cases(seed=419)[0])
        self.assertEqual(len(cases), 4500)
        self.assertEqual({c['id'] for c in cases}, {f['id'] for f in facts})
        self.assertEqual(len({c['id'] for c in cases}), 4500)
        actual = Counter((c['task'], c['modality'], c['split']) for c in cases)
        expected = {(task, modality, split): count
                    for task in ('predicate', 'choice', 'score')
                    for modality, split, count in [('text', 'dev', 240), ('text', 'test', 960),
                                                    ('image', 'dev', 60), ('image', 'test', 240)]}
        self.assertEqual(actual, expected)
        families, groups = defaultdict(set), defaultdict(list)
        for case in cases:
            families[case['family_id']].add(case['split'])
            if case['task'] == 'score':
                groups[case['ranking_group']].append(case)
        self.assertTrue(all(len(splits) == 1 for splits in families.values()))
        self.assertEqual(len(families), 125)
        self.assertEqual(Counter((rows[0]['modality'], rows[0]['split']) for rows in groups.values()),
                         {('text', 'dev'): 48, ('text', 'test'): 192,
                          ('image', 'dev'): 12, ('image', 'test'): 48})
        self.assertTrue(all(len(rows) == 5 for rows in groups.values()))
        self.assertEqual(len({c['input'] for c in cases if c['modality'] == 'text'}), 3600)
        with self.scratch() as folder:
            units = core.validate_cases([c for c in cases if c['modality'] == 'text'], folder)
            self.assertEqual(core.dataset_summary(units)['candidate_judgments'], 3600)


    def test_render_real_pngs_and_validate_a_small_mixed_slice(self):
        generator = self.generator()
        self.assertTrue(callable(getattr(generator, 'render_image', None)), 'Image renderer is missing')
        from PIL import Image
        cases, facts = generator.plan_cases()
        by_id = {fact['id']: fact for fact in facts}
        chosen = []
        for subtype in ('chart', 'form_table', 'schematic'):
            for style in range(5):
                chosen.append(next(case for case in cases if case['task'] != 'score'
                                   and by_id[case['id']].get('image_subtype') == subtype
                                   and by_id[case['id']]['style'] == style))
        group = next(case['ranking_group'] for case in cases
                     if case['task'] == 'score' and case['modality'] == 'image')
        chosen += [case for case in cases if case.get('ranking_group') == group]
        chosen += [next(case for case in cases if case['task'] == task and case['modality'] == 'text')
                   for task in ('predicate', 'choice')]
        with self.scratch() as folder:
            root = Path(folder)
            (root / 'images').mkdir()
            hashes = []
            for case in chosen:
                if case['modality'] != 'image':
                    continue
                fact = by_id[case['id']]
                path = root / case['images'][0]
                generator.render_image(case, fact, path)
                with Image.open(path) as image:
                    self.assertEqual(image.format, 'PNG')
                    self.assertEqual(image.mode, 'RGB')
                    self.assertTrue(all(280 <= length <= 1568 for length in image.size))
                    self.assertGreater(len(image.getcolors(image.width * image.height)), 20)
                duplicate = root / 'repeat.png'
                altered_qa = dict(fact, expected={'predicate': '인공 변경'}, criteria=[False] * 4)
                generator.render_image(case, altered_qa, duplicate)
                self.assertEqual(path.read_bytes(), duplicate.read_bytes())
                duplicate.unlink()
                hashes.append(path.read_bytes())
                self.assertNotIn('실적 ', case['input'])
                self.assertNotIn('접수시각 ', case['input'])
            self.assertEqual(len(hashes), len(set(hashes)))
            self.assertEqual(core.dataset_summary(core.validate_cases(chosen, root))['ranking_groups'], 1)


    def test_small_artificial_generation_has_a_real_hashed_manifest(self):
        generator = self.generator()
        self.assertTrue(callable(getattr(generator, 'generate_dataset', None)), 'Dataset writer is missing')
        import hashlib
        import json
        from unittest.mock import patch
        cases, facts = generator.plan_cases()
        by_id = {fact['id']: fact for fact in facts}
        chosen = [next(case for case in cases if case['task'] != 'score'
                       and by_id[case['id']].get('image_subtype') == subtype)
                  for subtype in ('chart', 'form_table', 'schematic')]
        group = next(case['ranking_group'] for case in cases
                     if case['task'] == 'score' and case['modality'] == 'text')
        chosen += [case for case in cases if case.get('ranking_group') == group]
        chosen += [next(case for case in cases if case['task'] == task and case['modality'] == 'text')
                   for task in ('predicate', 'choice')]
        chosen = [dict(case, provenance='인공 단위 시험용 소량 자료입니다.') for case in chosen]
        tiny_facts = [by_id[case['id']] for case in chosen]
        with self.scratch() as folder:
            out = Path(folder) / 'artificial-only'
            with patch.object(generator, 'plan_cases', return_value=(chosen, tiny_facts)):
                manifest = generator.generate_dataset(out)
            self.assertEqual(manifest, json.loads((out / 'manifest.json').read_text(encoding='utf-8')))
            self.assertTrue(manifest['complete'])
            self.assertEqual(manifest['summary'], core.dataset_summary(core.load_dataset(out / 'cases.jsonl')[0]))
            self.assertEqual(manifest['summary']['candidate_judgments'], 10)
            self.assertEqual(manifest['image_subtypes'], {'chart': 1, 'form_table': 1, 'schematic': 1})
            self.assertEqual(manifest['image_content_duplicates'], 0)
            self.assertFalse(manifest['human_validated'])
            self.assertTrue(manifest['qa_facts']['excluded_from_model_input'])
            self.assertEqual(manifest['generation']['seed'], generator.SEED)
            self.assertEqual({entry['path'] for entry in manifest['files']},
                             {'cases.jsonl', 'facts.jsonl'} | {c['images'][0] for c in chosen if c['modality'] == 'image'})
            for entry in manifest['files']:
                data = (out / entry['path']).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), entry['sha256'])
                self.assertEqual(len(data), entry['bytes'])
            stored_cases, stored_facts = core.read_jsonl(out / 'cases.jsonl'), core.read_jsonl(out / 'facts.jsonl')
            self.assertEqual(stored_cases, chosen)
            self.assertEqual(stored_facts, tiny_facts)
            self.assertTrue(all('expected' not in case and 'answer' not in case for case in stored_cases))
            self.assertEqual(list(Path(folder).iterdir()), [out])


    def test_cli_runs_only_when_requested_and_prints_actual_counts(self):
        generator = self.generator()
        self.assertTrue(callable(getattr(generator, 'main', None)), 'CLI entry point is missing')
        import contextlib
        import io
        import json
        import subprocess
        import sys
        from unittest.mock import patch
        cases, facts = generator.plan_cases()
        chosen = [case for case in cases if case['modality'] == 'text' and case['task'] == 'predicate'][:2]
        by_id = {fact['id']: fact for fact in facts}
        with self.scratch() as folder:
            root = Path(folder)
            env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]), PYTHONDONTWRITEBYTECODE='1')
            imported = subprocess.run([sys.executable, '-B', '-c', 'import decisionbench.generate'],
                                      cwd=root, env=env, capture_output=True, text=True, check=True)
            self.assertEqual(imported.stdout, '')
            self.assertEqual(list(root.iterdir()), [])
            script = Path(generator.__file__)
            help_run = subprocess.run([sys.executable, '-B', str(script), '--help'], cwd=root, env=env,
                                      capture_output=True, text=True, check=True)
            self.assertIn('--out', help_run.stdout)
            self.assertEqual(list(root.iterdir()), [])
            stdout = io.StringIO()
            with patch.object(generator, 'plan_cases', return_value=(chosen, [by_id[c['id']] for c in chosen])), contextlib.redirect_stdout(stdout):
                self.assertEqual(generator.main(['--out', str(root / 'artificial-cli')]), 0)
            self.assertEqual(json.loads(stdout.getvalue())['candidate_judgments'], 2)
            blocked = subprocess.run([sys.executable, '-B', str(script), '--out', str(root / 'artificial-cli')],
                                     cwd=root, env=env, capture_output=True, text=True)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertEqual(blocked.stdout, '')


    def test_source_facts_are_consistent_balanced_and_separate(self):
        import random
        generator = self.generator()
        state = random.getstate()
        cases, facts = generator.plan_cases()
        self.assertEqual(random.getstate(), state)
        by_id = {fact['id']: fact for fact in facts}
        counts = Counter()
        groups = defaultdict(list)
        contexts = defaultdict(set)
        self.assertEqual(Counter(fact.get('image_subtype') for fact in facts if 'image_subtype' in fact),
                         {'chart': 300, 'form_table': 300, 'schematic': 300})
        for case in cases:
            fact = by_id[case['id']]
            m, style = fact['metrics'], fact['style']
            enough = (m['quantity'] - (m['excluded'] if style in (1, 2, 3) else 0)) >= m['target']
            if style == 3:
                enough = enough or m['backup']
            on_time, rework_ok = m['received'] <= m['deadline'], m['rework'] <= m['allowance']
            expected_checks = [enough,
                               rework_ok if style == 1 else on_time,
                               rework_ok if style in (2, 4) else not m['blocked'],
                               not m['blocked'] if style == 2 else m['attached']]
            self.assertEqual(fact['criteria'], expected_checks)
            expected = {'predicate': all(expected_checks)} if case['task'] == 'predicate' else (
                {'choice': '보류' if not enough else '진행' if all(expected_checks) else '보완'}
                if case['task'] == 'choice' else {'score_level': sum(expected_checks)})
            self.assertEqual(fact['expected'], expected)
            self.assertEqual(fact['qa_basis'], 'rule_derived_not_model_reference')
            self.assertNotIn('expected', case)
            contexts[case['domain'], case['role']].add(style)
            if case['task'] != 'score':
                counts[case['task'], case['modality'], case['split'], next(iter(expected.values()))] += 1
            else:
                groups[case['ranking_group']].append(case)
            if case['modality'] == 'image':
                target_rows = [row for row in fact['rows'] if row['label'] == fact['target_label']]
                self.assertEqual(len(target_rows), 1)
                self.assertEqual(target_rows[0]['metrics'], m)
            else:
                self.assertIn(f'실적 {m["quantity"]}건', case['input'])
                self.assertIn(f'목표 {m["target"]}건', case['input'])
                self.assertNotIn(case['id'], case['input'])
        self.assertEqual(len(contexts), 25)
        self.assertTrue(all(styles == set(range(5)) for styles in contexts.values()))
        for modality, split, total in [('text', 'dev', 240), ('text', 'test', 960),
                                       ('image', 'dev', 60), ('image', 'test', 240)]:
            for outcome in (False, True):
                self.assertEqual(counts['predicate', modality, split, outcome], total // 2)
            for outcome in ('진행', '보완', '보류'):
                self.assertEqual(counts['choice', modality, split, outcome], total // 3)
        first_winners = 0
        for members in groups.values():
            self.assertEqual({by_id[c['id']]['expected']['score_level'] for c in members}, set(range(5)))
            for field in ('family_id', 'split', 'modality', 'domain', 'role', 'scenario', 'instructions', 'levels'):
                self.assertTrue(all(c[field] == members[0][field] for c in members))
            first_winners += by_id[members[0]['id']]['expected']['score_level'] == 4
        self.assertGreater(first_winners, 0)
        self.assertLess(first_winners, len(groups))

    def test_existing_outputs_are_not_touched_or_even_planned(self):
        from unittest.mock import patch
        generator = self.generator()
        with self.scratch() as folder:
            root = Path(folder)
            for name, directory in [('existing-folder', True), ('existing-file', False)]:
                output = root / name
                if directory:
                    output.mkdir()
                    marker = output / 'keep.txt'
                else:
                    marker = output
                marker.write_text('원래 자료', encoding='utf-8')
                with patch.object(generator, 'plan_cases', side_effect=AssertionError('Must not plan')):
                    with self.assertRaises(FileExistsError):
                        generator.generate_dataset(output)
                self.assertEqual(marker.read_text(encoding='utf-8'), '원래 자료')
            self.assertEqual({p.name for p in root.iterdir()}, {'existing-folder', 'existing-file'})

    def test_interruption_removes_only_private_staging(self):
        from unittest.mock import patch
        generator = self.generator()
        cases, facts = generator.plan_cases()
        case = next(case for case in cases if case['modality'] == 'image' and case['task'] != 'score')
        fact = next(fact for fact in facts if fact['id'] == case['id'])
        render = generator.render_image
        with self.scratch() as folder:
            root = Path(folder)
            output = root / 'interrupted'
            unrelated = root / 'unrelated.txt'
            unrelated.write_text('보존', encoding='utf-8')

            def interrupted_render(case, fact, path):
                self.assertFalse(output.exists())
                self.assertTrue(path.parent.parent.name.startswith('.interrupted-building-'))
                self.assertFalse((path.parent.parent / 'manifest.json').exists())
                render(case, fact, path)
                raise KeyboardInterrupt('Artificial interruption')

            with patch.object(generator, 'plan_cases', return_value=([case], [fact])), patch.object(generator, 'render_image', side_effect=interrupted_render):
                with self.assertRaises(KeyboardInterrupt):
                    generator.generate_dataset(output)
            self.assertEqual(list(root.iterdir()), [unrelated])
            self.assertEqual(unrelated.read_text(encoding='utf-8'), '보존')

    def test_duplicate_image_bytes_are_rejected_before_publication(self):
        from unittest.mock import patch
        generator = self.generator()
        cases, facts = generator.plan_cases()
        chosen = [case for case in cases if case['modality'] == 'image' and case['task'] != 'score'][:2]
        by_id = {fact['id']: fact for fact in facts}
        render = generator.render_image
        with self.scratch() as folder:
            root = Path(folder)
            rendered = []

            def repeated_render(case, fact, path):
                if rendered:
                    path.write_bytes(rendered[0])
                else:
                    render(case, fact, path)
                    rendered.append(path.read_bytes())

            with patch.object(generator, 'plan_cases', return_value=(chosen, [by_id[c['id']] for c in chosen])), patch.object(generator, 'render_image', side_effect=repeated_render):
                with self.assertRaisesRegex(ValueError, 'Duplicate image content'):
                    generator.generate_dataset(root / 'duplicates')
            self.assertEqual(list(root.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
