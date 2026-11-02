"""Offline case validation and reference-agreement policies."""
import math
import hashlib
import json
import re
import statistics
from collections import Counter
from pathlib import Path


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def _korean(value, field):
    if not isinstance(value, str) or not value.strip() or not re.search('[가-힣ㄱ-ㅎㅏ-ㅣ]', value):
        raise ValueError(f'{field}: Korean text is required')
    if any(c.isalpha() and not ('가' <= c <= '힣' or 'ㄱ' <= c <= 'ㅣ' or '\u1100' <= c <= '\u11ff') for c in value):
        raise ValueError(f'{field}: non-Korean letters are not allowed in evaluation text')


def asset_path(root, value):
    root = Path(root).resolve()
    if not isinstance(value, str) or not value or Path(value).is_absolute() or ':' in value or '\\' in value:
        raise ValueError('Images need relative forward-slash paths, not URLs or absolute paths')
    path = (root / value).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('Image is missing or outside the dataset directory')
    if path.suffix.lower() not in ('.png', '.jpg', '.jpeg') or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError('Only PNG/JPEG images up to 16 MiB are supported')
    with path.open('rb') as handle:
        magic = handle.read(8)
    if not (magic == b'\x89PNG\r\n\x1a\n' or magic.startswith(b'\xff\xd8\xff')):
        raise ValueError('Image bytes do not match PNG/JPEG')
    return path


def validate_cases(cases, asset_root, group_size=5):
    if not isinstance(cases, list) or not cases:
        raise ValueError('Dataset must contain at least one case; no dataset has been generated')
    if type(group_size) is not int or group_size < 2:
        raise ValueError('Ranking group size must be an integer of at least two')
    required = {'id', 'family_id', 'split', 'modality', 'task', 'domain', 'role', 'scenario', 'instructions', 'input'}
    permitted = required | {'images', 'choices', 'levels', 'ranking_group', 'provenance', 'image_language'}
    ids, families, groups, units = set(), {}, {}, []
    image_hashes = {}
    for case in cases:
        if not isinstance(case, dict) or not required <= case.keys() or case.keys() - permitted:
            raise ValueError('Case keys are invalid; answer/reference fields never belong in model inputs')
        for field in ('id', 'family_id'):
            if not isinstance(case[field], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', case[field]):
                raise ValueError(f'{field}: use a nonempty anonymous ASCII ID')
        if case['id'] in ids:
            raise ValueError('Duplicate case ID')
        ids.add(case['id'])
        if case['split'] not in ('dev', 'test') or case['modality'] not in ('text', 'image') or case['task'] not in ('predicate', 'choice', 'score'):
            raise ValueError('Unknown split, modality or task')
        if case['family_id'] in families and families[case['family_id']] != case['split']:
            raise ValueError('A source family cannot cross development and test splits')
        families[case['family_id']] = case['split']
        for field in ('domain', 'role', 'scenario', 'instructions', 'input'):
            _korean(case[field], field)
        if 'images' in case and not isinstance(case['images'], list):
            raise ValueError('images must be a list of relative paths')
        if case['modality'] == 'text' and case.get('images'):
            raise ValueError('Text cases cannot include image evidence')
        if case['modality'] == 'image' and (not isinstance(case.get('images'), list) or not case['images']):
            raise ValueError('Image cases require local image evidence')
        for image in case.get('images', []):
            path = asset_path(asset_root, image)
            if image not in image_hashes:
                with path.open('rb') as handle:
                    image_hashes[image] = hashlib.file_digest(handle, 'sha256').hexdigest()
        task = case['task']
        if task == 'choice':
            choices = case.get('choices')
            if not isinstance(choices, list) or len(choices) < 2:
                raise ValueError('Choice needs at least two options')
            values = []
            for option in choices:
                if not isinstance(option, dict) or set(option) != {'value', 'description'} or not isinstance(option['value'], str) or not option['value']:
                    raise ValueError('Choice needs unique value/description options')
                _korean(option['description'], 'choice description')
                values.append(option['value'])
            if len(values) != len(set(values)):
                raise ValueError('Choice values must be unique')
        elif 'choices' in case:
            raise ValueError('Choices are only valid for choice cases')
        if task == 'score':
            levels = case.get('levels')
            if not isinstance(levels, list) or not 2 <= len(levels) <= 10:
                raise ValueError('Score requires 2..10 ordered levels')
            labels = []
            for level in levels:
                if not isinstance(level, dict) or set(level) != {'label', 'description'}:
                    raise ValueError('Score levels need label and description')
                _korean(level['label'], 'level label')
                _korean(level['description'], 'level description')
                labels.append(level['label'])
            if len(set(labels)) != len(labels):
                raise ValueError('Score level labels must be unique')
            group = case.get('ranking_group')
            if not isinstance(group, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', group):
                raise ValueError('Score requires an anonymous ranking_group ID')
            groups.setdefault(group, []).append(case)
        elif 'levels' in case or 'ranking_group' in case:
            raise ValueError('Ranking metadata is only valid for score cases')
        else:
            units.append({'unit_id': 'case:' + case['id'], 'task': task, 'cases': [case]})
    for group, members in groups.items():
        if len(members) != group_size:
            raise ValueError(f'Ranking group {group} needs exactly {group_size} candidates')
        common = ('split', 'modality', 'domain', 'role', 'scenario', 'instructions', 'levels')
        if any(any(member[field] != members[0][field] for field in common) for member in members):
            raise ValueError('Ranking candidates must share split, task context and rubric')
        units.append({'unit_id': 'rank:' + group, 'task': 'score', 'cases': members})
    for unit in units:
        hashes = {image: image_hashes[image] for case in unit['cases'] for image in case.get('images', [])}
        unit['fingerprint'] = digest({'unit': unit, 'images': hashes})
    return units


def read_jsonl(path):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError('Duplicate JSON key')
            value[key] = item
        return value
    def bad_number(value):
        raise ValueError('Non-finite JSON numbers are not allowed')
    values = []
    with Path(path).open(encoding='utf-8-sig') as handle:
        for index, line in enumerate(handle, 1):
            if line.strip():
                try:
                    value = json.loads(line, object_pairs_hook=pairs, parse_constant=bad_number)
                except (ValueError, RecursionError) as error:
                    raise ValueError(f'Invalid JSONL at line {index}') from error
                if not isinstance(value, dict):
                    raise ValueError(f'JSONL line {index} must be an object')
                values.append(value)
    return values


def load_dataset(path, group_size=5):
    path = Path(path).resolve()
    units = validate_cases(read_jsonl(path), path.parent, group_size)
    return units, digest(sorted((u['unit_id'], u['fingerprint']) for u in units))


def dataset_summary(units):
    cases = [case for unit in units for case in unit['cases']]
    return {'candidate_judgments': len(cases), 'comparison_units': len(units),
            'ranking_groups': sum(u['task'] == 'score' for u in units),
            'families': len({c['family_id'] for c in cases}),
            'by_modality': dict(Counter(c['modality'] for c in cases)),
            'by_task': dict(Counter(c['task'] for c in cases)),
            'by_split': dict(Counter(c['split'] for c in cases))}


def compare_ranking(reference, scores, tolerance=1e-9):
    if (not isinstance(reference, list) or not reference or not isinstance(scores, dict)
            or not scores or type(tolerance) not in (int, float)
            or not math.isfinite(tolerance) or tolerance < 0):
        raise ValueError('Invalid ranking input')
    flattened = []
    for group in reference:
        if not isinstance(group, list) or not group or any(not isinstance(k, str) or not k for k in group):
            raise ValueError('Reference ranking needs nonempty ID groups')
        flattened.extend(group)
    if len(flattened) != len(set(flattened)) or set(flattened) != set(scores):
        raise ValueError('Ranking IDs must cover every candidate exactly once')
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in scores.values()):
        raise ValueError('Scores must be finite numbers, not booleans')
    actual = []
    for key in sorted(scores, key=lambda k: (-scores[k], k)):
        if actual and abs(scores[key] - scores[actual[-1][0]]) <= tolerance:
            actual[-1].append(key)
        else:
            actual.append([key])
    first, position = None, 1
    for index in range(max(len(reference), len(actual))):
        a = reference[index] if index < len(reference) else []
        b = actual[index] if index < len(actual) else []
        if set(a) != set(b):
            first = position
            break
        position += len(a)
    passed = set(actual[0]) <= set(reference[0])
    if passed:
        status = 'match_allowed_tie' if len(reference[0]) > 1 else ('match_lower_rank_difference' if first else 'match')
    else:
        status = 'top_tie' if len(actual[0]) > 1 else 'mismatch'
    winner_position = next(i for i, g in enumerate(actual, 1) if set(g) & set(reference[0]))
    return {'passed': passed, 'first_difference': first, 'status': status,
            'reference_ranking': reference, 'evaluated_ranking': actual,
            'reference_winner_group_position': winner_position}


RECHECK_STATUSES = {'mismatch', 'top_tie', 'reference_unresolved', 'reference_error'}
VALID_COMPARISONS = {'match', 'match_lower_rank_difference', 'match_allowed_tie', 'mismatch', 'top_tie'}


def check_record(record, unit, reference=False):
    if (not isinstance(record, dict) or record.get('unit_id') != unit['unit_id']
            or record.get('fingerprint') != unit['fingerprint']
            or record.get('task') != unit['task']):
        raise ValueError('Result/reference IDs, task or input fingerprint do not match this dataset')
    valid_statuses = {'ok', 'error', 'unresolved'} if reference else {'ok', 'error'}
    if record.get('status') not in valid_statuses:
        raise ValueError('Unknown result status')
    if record['status'] != 'ok':
        return
    case = unit['cases'][0]
    if unit['task'] == 'predicate':
        if type(record.get('answer')) is not bool:
            raise ValueError('Predicate answer must be a JSON boolean')
        if 'probability' in record:
            probability = record['probability']
            if type(probability) not in (int, float) or not math.isfinite(probability) or not 0 <= probability <= 1:
                raise ValueError('Invalid predicate probability')
    elif unit['task'] == 'choice':
        if not isinstance(record.get('answer'), str) or record['answer'] not in {o['value'] for o in case['choices']}:
            raise ValueError('Choice answer is not an allowed label')
    elif reference:
        compare_ranking(record.get('ranking'), {c['id']: 0 for c in unit['cases']})
    else:
        scores = record.get('scores')
        expected = {c['id'] for c in unit['cases']}
        if not isinstance(scores, dict) or set(scores) != expected:
            raise ValueError('Every ranking candidate must have one score')
        maximum = len(case['levels']) - 1
        if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= maximum for v in scores.values()):
            raise ValueError('Score is not finite or outside the configured levels')


def compare_unit(unit, reference, result, tolerance=1e-9):
    case = unit['cases'][0]
    row = {key: case[key] for key in ('split', 'modality', 'domain', 'role', 'scenario', 'family_id')}
    row.update(unit_id=unit['unit_id'], task=unit['task'], fingerprint=unit['fingerprint'],
               family_ids=sorted({c['family_id'] for c in unit['cases']}),
               candidate_count=len(unit['cases']), passed=None, first_difference=None,
               model=(result or {}).get('configured_model', (result or {}).get('model', 'unknown')),
               reference_model=(reference or {}).get('model', 'unknown'))
    if reference is None:
        return dict(row, status='missing_reference')
    check_record(reference, unit, reference=True)
    if result is not None:
        check_record(result, unit)
        row['latency_ms'] = result.get('latency_ms')
    if reference['status'] != 'ok':
        return dict(row, status='reference_error' if reference['status'] == 'error' else 'reference_unresolved')
    row['evidence'] = reference.get('evidence', '')
    if result is None:
        return dict(row, status='missing_evaluation')
    if result['status'] == 'error':
        return dict(row, status='evaluation_error', error=result.get('error', 'Provider error'))
    if unit['task'] == 'score':
        row.update(compare_ranking(reference['ranking'], result['scores'], tolerance))
    else:
        passed = reference['answer'] == result['answer']
        row.update(passed=passed, status='match' if passed else 'mismatch',
                   reference_answer=reference['answer'], evaluation_answer=result['answer'])
    return row


def summarize(rows):
    groups = {}
    for row in rows:
        key = (row.get('model', 'unknown'), row['split'], row['modality'], row['task'])
        groups.setdefault(key, []).append(row)
    result = []
    for key, items in sorted(groups.items()):
        counts = Counter(row['status'] for row in items)
        eligible = sum(row['status'] not in {'missing_reference', 'reference_error', 'reference_unresolved'} for row in items)
        valid = sum(row['status'] in VALID_COMPARISONS for row in items)
        passed = sum(row.get('passed') is True for row in items)
        latencies = sorted(row['latency_ms'] for row in items if row['status'] in VALID_COMPARISONS
                           and type(row.get('latency_ms')) in (int, float) and math.isfinite(row['latency_ms']))
        result.append(dict(zip(('model', 'split', 'modality', 'task'), key), total=len(items),
                           eligible=eligible, valid_responses=valid, matched=passed, statuses=dict(counts),
                           agreement_all_eligible=passed / eligible if eligible else None,
                           agreement_valid_responses=passed / valid if valid else None,
                           p50_ms=statistics.median(latencies) if latencies else None,
                           p95_ms=latencies[math.ceil(len(latencies) * .95) - 1] if latencies else None))
    return {'label': '기준 모델 일치율 — 사람 확인 정확도가 아님', 'comparison_units': len(rows), 'groups': result}
