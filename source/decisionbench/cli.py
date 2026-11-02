"""Explicit CLI commands. API operations are disabled in the shipped configuration."""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
import uuid

from . import core

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / 'source' / 'benchmark.json'


def load_config(path):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('Duplicate configuration key')
            value[key] = item
        return value
    config = json.loads(Path(path).read_text(encoding='utf-8-sig'), object_pairs_hook=unique)
    expected = {'version', 'network_enabled', 'dataset', 'reference', 'evaluation', 'execution', 'policy'}
    if (not isinstance(config, dict) or set(config) != expected or type(config['network_enabled']) is not bool
            or type(config['version']) is not int or config['version'] != 1):
        raise ValueError('Invalid configuration; network_enabled must be an explicit boolean')
    checks = [('dataset', {'target_cases', 'text_share', 'ranking_group_size'}),
              ('reference', {'primary_model', 'secondary_model', 'reasoning_effort'}),
              ('evaluation', {'openai', 'jev'}),
              ('execution', {'timeout_seconds', 'concurrency', 'max_attempts'}),
              ('policy', {'predicate_threshold', 'score_tolerance'})]
    for section, keys in checks:
        if not isinstance(config[section], dict) or set(config[section]) != keys:
            raise ValueError(f'Invalid {section} configuration')
    for section, field in [('dataset', 'target_cases'), ('dataset', 'ranking_group_size'),
                           ('execution', 'concurrency'), ('execution', 'max_attempts')]:
        value = config[section][field]
        if type(value) is not int or value < 1:
            raise ValueError(f'{field} must be a positive integer')
    if config['dataset']['ranking_group_size'] < 2:
        raise ValueError('ranking_group_size must be at least two')
    for section, field, maximum in [('dataset', 'text_share', 1), ('policy', 'predicate_threshold', 1),
                                    ('policy', 'score_tolerance', 1), ('execution', 'timeout_seconds', math.inf)]:
        value = config[section][field]
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= maximum:
            raise ValueError(f'Invalid numeric {field}')
    if config['execution']['timeout_seconds'] == 0:
        raise ValueError('timeout_seconds must be positive')
    if config['reference']['reasoning_effort'] not in {'low', 'medium', 'high', 'xhigh', 'max'}:
        raise ValueError('Unknown reasoning effort')
    for value in [config['reference']['primary_model'], config['reference']['secondary_model']]:
        if not isinstance(value, str) or not value.strip():
            raise ValueError('Reference model IDs are required')
    for provider in ('openai', 'jev'):
        value = config['evaluation'][provider]
        if not isinstance(value, dict) or set(value) != {'model'} or not isinstance(value['model'], str) or not value['model']:
            raise ValueError('Evaluation model ID is required')
    return config


def parser_for_cli():
    parser = argparse.ArgumentParser(description='Decision benchmark tools — offline by default')
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('status', help='환경과 계획만 표시; 외부 호출 없음')
    validate = commands.add_parser('validate', help='이미 존재하는 데이터 규격 검사; 생성 없음')
    validate.add_argument('dataset', type=Path)
    for name in ('reference', 'evaluate', 'recheck'):
        command = commands.add_parser(name, help='유료 호출 가능 — 기본 설정에서는 차단')
        command.add_argument('dataset', type=Path)
        command.add_argument('--split', choices=['all', 'dev', 'test'], default='all' if name == 'reference' else 'test')
        command.add_argument('--out', type=Path)
        if name == 'evaluate':
            command.add_argument('--provider', choices=['openai', 'jev'], required=True)
        if name == 'recheck':
            command.add_argument('--reference', type=Path, required=True)
            command.add_argument('--evaluations', type=Path, nargs='+', required=True)
    report = commands.add_parser('report', help='기존 응답 비교·검토 목록·보고서; 외부 호출 없음')
    report.add_argument('dataset', type=Path)
    report.add_argument('--reference', type=Path, required=True)
    report.add_argument('--evaluation', type=Path, required=True)
    report.add_argument('--secondary', type=Path)
    report.add_argument('--split', choices=['all', 'dev', 'test'], default='test')
    report.add_argument('--out', type=Path)
    return parser


def load_index(path, units, dataset_fingerprint, stages):
    known = {u['unit_id']: u for u in units}
    result = {}
    for row in core.read_jsonl(path):
        key = row.get('unit_id')
        if key not in known or key in result:
            raise ValueError('Unknown or duplicate unit in result/reference file')
        if row.get('stage') not in stages or row.get('dataset_fingerprint') != dataset_fingerprint:
            raise ValueError('Result stage or dataset version does not match')
        core.check_record(row, known[key], reference='evaluate' not in stages)
        result[key] = row
    return result


def selected_units(units, split):
    selected = [u for u in units if split == 'all' or u['cases'][0]['split'] == split]
    if not selected:
        raise ValueError('No comparison units in the requested split')
    return selected


def default_output(stage):
    identifier = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '_' + uuid.uuid4().hex[:8]
    return (ROOT if stage == 'report' else ROOT / 'source' / 'runs') / (stage + '_' + identifier)


def run_report(args, config):
    from .reporting import write_report
    units, fingerprint = core.load_dataset(args.dataset, config['dataset']['ranking_group_size'])
    references = load_index(args.reference, units, fingerprint, {'reference'})
    evaluations = load_index(args.evaluation, units, fingerprint, {'evaluate'})
    secondary = load_index(args.secondary, units, fingerprint, {'recheck'}) if args.secondary else None
    metadata_path = args.evaluation.parent / 'run.json'
    metadata = json.loads(metadata_path.read_text(encoding='utf-8')) if metadata_path.is_file() else {}
    output = args.out or default_output('report')
    summary = write_report(selected_units(units, args.split), references, evaluations, output, secondary,
                           config['policy']['score_tolerance'], metadata)
    return dict(summary, output_dir=str(output.resolve()))


def main(argv=None):
    args = parser_for_cli().parse_args(argv)
    try:
        config = load_config(args.config)
        if args.command == 'status':
            total = config['dataset']['target_cases']
            text = round(total * config['dataset']['text_share'])
            value = {'network_enabled': config['network_enabled'], 'reference': config['reference'],
                     'targets': {'total': total, 'text': text, 'image': total - text,
                                 'score_groups': total // 3 // config['dataset']['ranking_group_size']},
                     'datasets_created_by_setup': 0, 'api_connectivity': 'not_tested',
                     'python': sys.version.split()[0], 'executable': sys.executable,
                     'default_dataset_exists': (ROOT / 'source' / 'datasets' / 'cases.jsonl').is_file()}
        elif args.command == 'validate':
            units, fingerprint = core.load_dataset(args.dataset, config['dataset']['ranking_group_size'])
            value = dict(core.dataset_summary(units), dataset_fingerprint=fingerprint)
        elif args.command == 'report':
            value = run_report(args, config)
        else:
            if not config['network_enabled']:
                raise ValueError('API calls are disabled: network_enabled=false. No data, answers or benchmark results were generated.')
            value = run_api_command(args, config)
        print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))
        return 2 if value.get('phase') == 'blocked' else 0
    except (ValueError, OSError, KeyError) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


def run_api_command(args, config):
    from .runner import run_units
    units, fingerprint = core.load_dataset(args.dataset, config['dataset']['ranking_group_size'])
    selected = selected_units(units, args.split)
    provider = args.provider if args.command == 'evaluate' else 'openai'
    model = (config['evaluation'][provider]['model'] if args.command == 'evaluate' else
             config['reference']['secondary_model' if args.command == 'recheck' else 'primary_model'])
    source_references = None
    if args.command == 'recheck':
        references = load_index(args.reference, units, fingerprint, {'reference'})
        selected_ids = set()
        for path in args.evaluations:
            evaluations = load_index(path, units, fingerprint, {'evaluate'})
            for unit in selected:
                row = core.compare_unit(unit, references.get(unit['unit_id']), evaluations.get(unit['unit_id']), config['policy']['score_tolerance'])
                if row['status'] in core.RECHECK_STATUSES:
                    selected_ids.add(unit['unit_id'])
        selected = [u for u in selected if u['unit_id'] in selected_ids]
        source_references = core.digest(core.read_jsonl(args.reference))
        if not selected:
            return {'stage': 'recheck', 'selected_units': 0, 'api_requests': 0, 'status': 'nothing_to_recheck'}
    env_name = 'TYPESAFE_API_KEY' if provider == 'jev' else 'OPENAI_API_KEY'
    api_key = os.environ.get(env_name)
    if not api_key:
        raise ValueError(f'{env_name} is not set; no API call was made')
    metadata = {'stage': args.command, 'configured_model': model, 'provider': provider,
                'dataset_fingerprint': fingerprint, 'config_fingerprint': core.digest(config),
                'reference_version': source_references, 'split': args.split,
                'settings': config, 'api_mode': 'live'}
    def operation(unit):
        value = call_unit(unit, config, args.command, provider, args.dataset.resolve().parent, api_key)
        value.update(unit_id=unit['unit_id'], fingerprint=unit['fingerprint'], task=unit['task'])
        core.check_record(value, unit, reference=args.command != 'evaluate')
        return value
    output = args.out or default_output(args.command)
    manifest = run_units(selected, metadata, output, operation,
                         config['execution']['concurrency'], config['execution']['max_attempts'])
    return dict(manifest, output_dir=str(output.resolve()))


def call_unit(unit, config, stage, provider, asset_root, api_key):
    from . import providers
    if not config['network_enabled']:
        raise ValueError('network_enabled=false')
    headers = None
    if stage in {'reference', 'recheck'}:
        model = config['reference']['secondary_model' if stage == 'recheck' else 'primary_model']
        payload = providers.build_reference_request(unit, model, asset_root, config['reference']['reasoning_effort'])
        url, parse = 'https://api.openai.com/v1/responses', providers.parse_reference_response
    elif provider == 'openai':
        payload = providers.build_decision_request(unit, config['evaluation']['openai']['model'], asset_root)
        url, parse = 'https://api.openai.com/v1/decisions', providers.parse_decision_response
    else:
        payload = providers.build_jev_request(unit, config['evaluation']['jev']['model'], asset_root)
        url, parse = 'https://api.typesafe.ai/v1/systemone', providers.parse_jev_response
        if any(case.get('images') for case in unit['cases']):
            headers = {'TypeSafe-Danger-Zone-Images': 'true'}
    response = providers.post_json(url, payload, api_key, config['execution']['timeout_seconds'], headers)
    if stage in {'reference', 'recheck'}:
        return parse(response, unit)
    return parse(response, unit, config['policy']['predicate_threshold'])
