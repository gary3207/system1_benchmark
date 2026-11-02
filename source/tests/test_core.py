"""Small artificial policy fixtures, not benchmark data or generated answers."""
import importlib
import unittest
import copy
import os
import tempfile
from pathlib import Path


def artificial_case(identifier='c1', **changes):
    value = {'id': identifier, 'family_id': identifier, 'split': 'dev', 'modality': 'text',
             'task': 'predicate', 'domain': '시험', 'role': '시험', 'scenario': '단위 시험',
             'instructions': '제공 자료에 요청이 명시되어 있습니까?', 'input': '단위 시험용 입력입니다.'}
    value.update(changes)
    return value


class CaseValidationTests(unittest.TestCase):
    def test_case_validation_and_group_split(self):
        core = importlib.import_module('decisionbench.core')
        self.assertTrue(callable(getattr(core, 'validate_cases', None)), 'Case validator is missing')
        with tempfile.TemporaryDirectory(dir=Path(os.environ.get('TMPDIR') or Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch')) as folder:
            root = Path(folder)
            cases = [artificial_case()]
            units = core.validate_cases(cases, root)
            self.assertEqual(units[0]['unit_id'], 'case:c1')
            self.assertEqual(len(units[0]['fingerprint']), 64)
            scores = [artificial_case(str(i), task='score', ranking_group='g1', family_id='g1',
                                      levels=[{'label': '낮음', 'description': '우선순위가 낮습니다.'},
                                              {'label': '높음', 'description': '우선순위가 높습니다.'}])
                      for i in range(5)]
            self.assertEqual(len(core.validate_cases(scores, root)), 1)
            self.assertEqual(core.validate_cases(scores, root)[0]['unit_id'], 'rank:g1')
            separate_sources = [dict(case, family_id='source_' + case['id']) for case in scores]
            self.assertEqual(len(core.validate_cases(separate_sources, root)), 1)
            invalid = [[], cases + cases, [artificial_case(input='English only')],
                       [artificial_case(answer=True)],
                       [artificial_case(), artificial_case('c2', family_id='c1', split='test')],
                       scores[:-1], [artificial_case(modality='image', images=['../private.png'])]]
            for rows in invalid:
                with self.subTest(rows=rows), self.assertRaises(ValueError):
                    core.validate_cases(rows, root)


class AgreementTests(unittest.TestCase):
    def test_reference_agreement_tracks_unresolved_and_wrong_version(self):
        core = importlib.import_module('decisionbench.core')
        self.assertTrue(callable(getattr(core, 'compare_unit', None)), 'Reference agreement is missing')
        with tempfile.TemporaryDirectory(dir=Path(os.environ.get('TMPDIR') or Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch')) as folder:
            unit = core.validate_cases([artificial_case()], Path(folder))[0]
            base = {'unit_id': unit['unit_id'], 'fingerprint': unit['fingerprint'], 'task': 'predicate'}
            reference = dict(base, status='ok', answer=True, evidence='시험 근거')
            result = dict(base, status='ok', answer=True, probability=0.9)
            row = core.compare_unit(unit, reference, result)
            self.assertEqual(row['status'], 'match')
            self.assertTrue(row['passed'])
            self.assertEqual(core.compare_unit(unit, reference, None)['status'], 'missing_evaluation')
            self.assertEqual(core.compare_unit(unit, dict(reference, status='unresolved', answer=None), result)['status'], 'reference_unresolved')
            self.assertFalse(core.compare_unit(unit, reference, dict(result, answer=False, probability=0.1))['passed'])
            with self.assertRaises(ValueError):
                core.compare_unit(unit, dict(reference, fingerprint='outdated'), result)
            with self.assertRaises(ValueError):
                core.compare_unit(unit, reference, dict(result, answer='true'))
            rows = [row, core.compare_unit(unit, reference, None)]
            summary = core.summarize(rows)
            self.assertEqual(summary['groups'][0]['eligible'], 2)
            self.assertEqual(summary['groups'][0]['matched'], 1)
            self.assertEqual(summary['groups'][0]['agreement_all_eligible'], 0.5)
            self.assertEqual(summary['groups'][0]['agreement_valid_responses'], 1.0)


    def test_malformed_types_and_true_median(self):
        core = importlib.import_module('decisionbench.core')
        with tempfile.TemporaryDirectory(dir=Path(os.environ.get('HERMES_HOME', Path.home() / '.hermes')) / 'cache' / 'scratch') as folder:
            for images in [None, {}, '']:
                with self.subTest(images=images), self.assertRaises(ValueError):
                    core.validate_cases([artificial_case(images=images)], Path(folder))
            choice = artificial_case(task='choice', choices=[{'value': 'a', 'description': '첫 번째 항목입니다.'},
                                                            {'value': 'b', 'description': '두 번째 항목입니다.'}])
            unit = core.validate_cases([choice], Path(folder))[0]
            reference = dict(unit_id=unit['unit_id'], fingerprint=unit['fingerprint'], task='choice', status='ok', answer='a')
            with self.assertRaises(ValueError):
                core.compare_unit(unit, reference, dict(reference, answer=[]))
            rows = [dict(model='artificial-test-only', split='dev', modality='text', task='choice',
                         status='match', passed=True, latency_ms=latency) for latency in [1.0, 3.0]]
            self.assertEqual(core.summarize(rows)['groups'][0]['p50_ms'], 2.0)


class RankingPolicyTests(unittest.TestCase):
    def test_lower_ranking_difference_does_not_fail_top1(self):
        try:
            core = importlib.import_module('decisionbench.core')
        except ModuleNotFoundError:
            self.fail('Ranking comparison is not implemented')
        result = core.compare_ranking([['a'], ['b'], ['c']], {'a': 4.0, 'c': 2.0, 'b': 1.0})
        self.assertTrue(result['passed'])
        self.assertEqual(result['first_difference'], 2)
        self.assertEqual(result['status'], 'match_lower_rank_difference')


    def test_ranking_ties_and_invalid_inputs(self):
        core = importlib.import_module('decisionbench.core')
        with self.subTest('different winner'):
            self.assertFalse(core.compare_ranking([['a'], ['b']], {'a': 1, 'b': 2})['passed'])
        with self.subTest('candidate top tie cannot invent winner'):
            self.assertEqual(core.compare_ranking([['a'], ['b']], {'a': 2, 'b': 2})['status'], 'top_tie')
        with self.subTest('allowed reference top tie'):
            self.assertEqual(core.compare_ranking([['a', 'b'], ['c']], {'a': 1, 'b': 3, 'c': 0})['status'], 'match_allowed_tie')
        for reference, scores in [([], {}), ([['a'], ['a']], {'a': 1}),
                                  ([['a'], ['b']], {'a': 1}), ([['a']], {'a': True}),
                                  ([['a']], {'a': float('nan')}), ([['a']], {'a': float('inf')})]:
            with self.subTest(reference=reference, scores=scores):
                with self.assertRaises(ValueError):
                    core.compare_ranking(reference, scores)


if __name__ == '__main__':
    unittest.main()
