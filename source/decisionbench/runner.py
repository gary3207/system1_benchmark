"""Single-writer run storage; workers never write shared state."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timezone
import json
from itertools import islice
from pathlib import Path
import sqlite3
import sys
import time

from .core import canonical


def _now():
    return datetime.now(timezone.utc).isoformat()


def _manifest(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def run_units(units, metadata, output_dir, operation, concurrency=1, max_attempts=1):
    if not units or type(concurrency) is not int or concurrency < 1 or type(max_attempts) is not int or max_attempts < 1:
        raise ValueError('Need units and positive integer concurrency/attempts')
    if len({u['unit_id'] for u in units}) != len(units):
        raise ValueError('Duplicate unit IDs')
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)
    manifest = dict(metadata, phase='running', started_at=_now(), expected_units=len(units),
                    expected_judgments=sum(len(u['cases']) for u in units),
                    concurrency=concurrency, max_attempts=max_attempts,
                    success_units=0, unresolved_units=0, error_units=0, finished_units=0)
    _manifest(output / 'run.json', manifest)
    start = time.perf_counter()

    def work(unit):
        attempts, record = [], {}
        unit_start = time.perf_counter()
        for attempt in range(1, max_attempts + 1):
            attempt_start = time.perf_counter()
            try:
                record = operation(unit)
                if not isinstance(record, dict) or record.get('status') not in {'ok', 'unresolved'}:
                    raise ValueError('Invalid operation result')
                attempts.append({'attempt': attempt, 'status': record['status'],
                                 'latency_ms': (time.perf_counter() - attempt_start) * 1000})
                break
            except Exception as error:
                # Provider bodies and exception strings may contain keys or private input.
                status = getattr(error, 'status', getattr(error, 'code', None))
                status = status if type(status) is int else None
                trace = error.__traceback__
                while trace and trace.tb_next:
                    trace = trace.tb_next
                location = ({'file': Path(trace.tb_frame.f_code.co_filename).name,
                             'function': trace.tb_frame.f_code.co_name, 'line': trace.tb_lineno} if trace else {})
                record = {'status': 'error', 'error': f'Operation failed ({type(error).__name__})',
                          'error_type': type(error).__name__, 'http_status': status, 'error_location': location}
                delay = getattr(error, 'retry_after', None)
                if type(delay) in (int, float) and 0 <= delay < float('inf'):
                    record['retry_after_seconds'] = delay
                attempts.append(dict(record, attempt=attempt,
                                     latency_ms=(time.perf_counter() - attempt_start) * 1000))
                if attempt == max_attempts or status not in {429, 500, 502, 503, 504}:
                    break
                if record.get('retry_after_seconds', 0) > 30:
                    break
                delay = record.get('retry_after_seconds', min(2 ** (attempt - 1), 30))
                time.sleep(delay)
        record.update(unit_id=unit['unit_id'], fingerprint=unit['fingerprint'], task=unit['task'],
                      candidate_count=len(unit['cases']), attempts=attempts,
                      latency_ms=(time.perf_counter() - unit_start) * 1000,
                      configured_model=metadata.get('configured_model', 'unknown'),
                      stage=metadata.get('stage', 'unknown'), dataset_fingerprint=metadata.get('dataset_fingerprint'))
        return record

    try:
        with closing(sqlite3.connect(output / 'results.sqlite3')) as db, (output / 'results.jsonl').open('x', encoding='utf-8') as stream:
            db.execute('create table results (unit_id text primary key, payload text not null)')
            db.commit()
            pool = ThreadPoolExecutor(max_workers=concurrency)
            try:
                remaining = iter(units)
                futures = {pool.submit(work, unit) for unit in islice(remaining, concurrency)}
                while futures:
                    future = next(as_completed(futures))
                    futures.remove(future)
                    record = future.result()
                    text = canonical(record)
                    db.execute('insert into results values (?, ?)', (record['unit_id'], text))
                    db.commit()
                    stream.write(text + '\n')
                    stream.flush()
                    manifest['finished_units'] += 1
                    manifest[{'ok': 'success_units', 'unresolved': 'unresolved_units', 'error': 'error_units'}[record['status']]] += 1
                    if (manifest['phase'] != 'blocked' and record['status'] == 'error'
                            and (record.get('http_status') in {401, 403, 429}
                                 or record.get('retry_after_seconds', 0) > 30)):
                        manifest.update(phase='blocked', stop_reason='provider_access_or_rate_limit',
                                        stop_http_status=record['http_status'])
                        for pending in list(futures):
                            if pending.cancel():
                                futures.remove(pending)
                    _manifest(output / 'run.json', manifest)
                    if manifest['finished_units'] % 100 == 0 or manifest['finished_units'] == manifest['expected_units']:
                        print(json.dumps({'event': 'evaluation_progress', 'finished_units': manifest['finished_units'],
                                          'expected_units': manifest['expected_units'], 'error_units': manifest['error_units']}),
                              file=sys.stderr, flush=True)
                    if manifest['phase'] != 'blocked':
                        unit = next(remaining, None)
                        if unit is not None:
                            futures.add(pool.submit(work, unit))
            finally:
                pool.shutdown(wait=True, cancel_futures=True)
            if manifest['phase'] != 'blocked':
                manifest['phase'] = 'complete'
    except BaseException:
        manifest['phase'] = 'interrupted'
        raise
    finally:
        manifest.update(finished_at=_now(), elapsed_seconds=time.perf_counter() - start)
        _manifest(output / 'run.json', manifest)
    return manifest
