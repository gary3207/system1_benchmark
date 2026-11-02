"""Offline HTML/CSV reporting with no model-based grading calls."""
import csv
import html
import json
from pathlib import Path

from . import core


def _secondary_view(unit, reference, result, secondary):
    if secondary is None:
        return 'not_rechecked'
    core.check_record(secondary, unit, reference=True)
    if secondary['status'] != 'ok' or reference is None or reference['status'] != 'ok':
        return 'reference_unresolved'
    if unit['task'] == 'score':
        baseline = set(reference['ranking'][0])
        alternate = set(secondary['ranking'][0])
        if alternate == baseline:
            return 'secondary_supports_primary'
        if result and result['status'] == 'ok':
            top = set(core.compare_ranking(secondary['ranking'], result['scores'])['evaluated_ranking'][0])
            if top <= alternate:
                return 'secondary_supports_evaluation'
    else:
        if secondary['answer'] == reference['answer']:
            return 'secondary_supports_primary'
        if result and result['status'] == 'ok' and secondary['answer'] == result['answer']:
            return 'secondary_supports_evaluation'
    return 'reference_conflict'


def _cell(value):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        value = core.canonical(value)
    text = str(value)
    # Prevent spreadsheet formula execution; the original stays in comparison.jsonl.
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r')) else text


def _csv(path, rows, fields):
    with path.open('x', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fields, extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            writer.writerow({field: _cell(row.get(field)) for field in fields})


def write_report(units, references, evaluations, output_dir, secondaries=None, tolerance=1e-9, run_metadata=None):
    rows = []
    for unit in units:
        key = unit['unit_id']
        row = core.compare_unit(unit, references.get(key), evaluations.get(key), tolerance)
        row['secondary_assessment'] = _secondary_view(unit, references.get(key), evaluations.get(key), (secondaries or {}).get(key))
        row['input'] = unit['cases'][0]['input'] if len(unit['cases']) == 1 else '\n'.join(c['id'] + ': ' + c['input'] for c in unit['cases'])
        row['images'] = [image for case in unit['cases'] for image in case.get('images', [])]
        row['human_decision'], row['human_notes'] = '', ''
        rows.append(row)
    review = [row for row in rows if row['status'] in core.RECHECK_STATUSES]
    summary = core.summarize(rows)
    summary.update(review_units=len(review), dataset=core.dataset_summary(units), run_metadata=run_metadata or {},
                   references_are_model_generated=True, human_accuracy_claimed=False)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    (output / 'comparison.jsonl').write_text(''.join(core.canonical(row) + '\n' for row in rows), encoding='utf-8')
    fields = ['unit_id', 'model', 'reference_model', 'split', 'modality', 'task', 'domain', 'role', 'scenario', 'family_ids',
              'status', 'passed', 'first_difference', 'reference_answer', 'evaluation_answer',
              'reference_ranking', 'evaluated_ranking', 'reference_winner_group_position',
              'secondary_assessment', 'input', 'images', 'evidence', 'human_decision', 'human_notes']
    _csv(output / 'comparison.csv', rows, fields)
    _csv(output / 'review.csv', review, fields)
    escape = lambda value: html.escape(str(value))
    group_rows = ''.join('<tr>' + ''.join('<td>' + escape(group.get(field, '')) + '</td>' for field in
                         ['model', 'split', 'modality', 'task', 'total', 'eligible', 'matched',
                          'agreement_all_eligible', 'agreement_valid_responses', 'p50_ms', 'p95_ms']) + '</tr>'
                         for group in summary['groups'])
    details = ''.join('<details><summary>' + escape(row['unit_id']) + ' — ' + escape(row['status'])
                      + '</summary><pre>' + escape(json.dumps(row, ensure_ascii=False, indent=2)) + '</pre></details>'
                      for row in review)
    document = '''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>기준 모델 일치율 보고서</title><style>body{font-family:system-ui,sans-serif;line-height:1.6;padding:24px;color:#17212b;background:#fff}
table{border-collapse:collapse;display:block;overflow:auto}th,td{border:1px solid #ccd4dc;padding:8px}pre{white-space:pre-wrap;overflow-wrap:anywhere}
.notice{border-left:4px solid #a66b00;padding:12px;background:#fff4db}details{margin:12px 0}a{color:#1559a0}</style>
<h1>기준 모델 일치율</h1><p class="notice">사람이 확인한 실제 정확도가 아닙니다. 1위가 같으면 하위 순위 차이는 통과합니다.
동점·기준 미확정·오류·누락은 별도 상태로 보존합니다. 미검토 건을 확정 오답으로 표시하지 않습니다.</p>
<h2>과제·입력별 요약</h2><table><thead><tr><th>모델</th><th>분리</th><th>입력</th><th>과제</th><th>전체</th><th>기준 확정</th><th>일치</th>
<th>전체 기준 확정 대비</th><th>유효 응답 대비</th><th>중앙값 ms</th><th>p95 ms</th></tr></thead><tbody>'''
    document += group_rows + '</tbody></table><h2>검토 목록</h2><p>검토 단위: ' + str(len(review)) + '</p>' + details
    document += '<h2>실행 명세</h2><pre>' + escape(json.dumps(run_metadata or {}, ensure_ascii=False, indent=2)) + '</pre></html>'
    (output / 'report.html').write_text(document, encoding='utf-8')
    return summary
