"""Resumable, sequential campaign/evaluation pipeline."""
import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path

from config import (ROOT_DIR, REQUESTS_FILE, SAMPLE_REQUESTS_FILE,
                    CAMPAIGN_MODEL, EVALUATION_MODEL, VISION_MODEL)
from schemas.request import load_requests
from schemas.campaign_plan import CampaignPlan
from schemas.evaluation_result import EvaluationResult
from infrastructure.csv_writer import CSVWriter
from infrastructure.usage_tracker import UsageTracker


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('w', encoding='utf-8', newline='\n') as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class PersistentUsageTracker(UsageTracker):
    def __init__(self, path):
        super().__init__()
        self.path = path
        if path.exists():
            self.records = json.loads(path.read_text(encoding='utf-8'))

    def record(self, *args, **kwargs):
        result = super().record(*args, **kwargs)
        atomic_json(self.path, self.records)
        return result


def identity(requests):
    content = json.dumps([r.model_dump(mode='json') for r in requests],
                         sort_keys=True, ensure_ascii=False)
    return {'request_sha256': hashlib.sha256(content.encode('utf-8')).hexdigest(),
            'case_ids': [r.case_id for r in requests],
            'models': [CAMPAIGN_MODEL, EVALUATION_MODEL, VISION_MODEL]}


def validate_coverage(items, ids):
    by_id = {item.case_id: item for item in items}
    if len(items) != len(by_id) or set(by_id) != set(ids):
        raise ValueError('Missing, duplicate or unexpected case IDs')
    return by_id


def run_pipeline(requests, campaign, evaluator, directory, batch_size=2, delay=0):
    if batch_size < 1 or delay < 0:
        raise ValueError('Invalid batch size or delay')
    directory.mkdir(parents=True, exist_ok=True)
    checkpoint = directory / 'checkpoint.json'
    manifest = identity(requests)
    state = {'manifest': manifest, 'cases': {}}
    if checkpoint.exists():
        state = json.loads(checkpoint.read_text(encoding='utf-8'))
        if state['manifest'] != manifest:
            raise ValueError('Checkpoint belongs to different requests or models. Use another run directory.')
    else:
        atomic_json(checkpoint, state)
    expected = [r.case_id for r in requests]
    if not set(state['cases']).issubset(expected):
        raise ValueError('Unexpected checkpoint cases')
    for case_id, saved in state['cases'].items():
        if (CampaignPlan.model_validate(saved['plan']).case_id != case_id or
                EvaluationResult.model_validate(saved['evaluation']).case_id != case_id):
            raise ValueError('Checkpoint case mismatch')
    pending = [r for r in requests if r.case_id not in state['cases']]
    print(f'Resuming: {len(state["cases"])}/{len(requests)} completed', flush=True)
    for start in range(0, len(pending), batch_size):
        batch = pending[start:start+batch_size]
        ids = [r.case_id for r in batch]
        print('Processing: ' + ', '.join(ids), flush=True)
        plans = campaign.run_batch(batch)
        p = validate_coverage(plans, ids)
        results = evaluator.evaluate_batch(plans, campaign.last_batch)
        e = validate_coverage(results, ids)
        # Save the actual model-generated results, even when internal evaluation fails.
        # Non-pass cases are recorded for the later repair stage, never silently marked pass.
        for case_id in ids:
            state['cases'][case_id] = {'plan': p[case_id].model_dump(mode='json'),
                                       'evaluation': e[case_id].model_dump(mode='json')}
        atomic_json(checkpoint, state)
        print(f'Checkpoint: {len(state["cases"])}/{len(requests)}; '
              + ', '.join(f'{i}={e[i].verdict}' for i in ids), flush=True)
        if delay and start+batch_size < len(pending):
            time.sleep(delay)
    return ([CampaignPlan.model_validate(state['cases'][i]['plan']) for i in expected],
            [EvaluationResult.model_validate(state['cases'][i]['evaluation']) for i in expected])


def main():
    from agents.campaign_agent import CampaignAgent
    from agents.evaluator_agent import EvaluatorAgent
    from infrastructure.llm_client import LLMClient
    from infrastructure.trace_logger import TraceLogger
    from evaluation.report_writer import EvaluationReportWriter
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample', action='store_true')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--batch-size', type=int, default=2)
    parser.add_argument('--delay', type=float, default=0)
    parser.add_argument('--run-name', default=None)
    args = parser.parse_args()
    if args.batch_size < 1 or args.delay < 0 or (args.limit is not None and args.limit < 1):
        parser.error('Batch size and limit must be positive; delay must be nonnegative')
    requests = load_requests(SAMPLE_REQUESTS_FILE if args.sample else REQUESTS_FILE)
    if args.limit is not None:
        requests = requests[:args.limit]
    if not requests:
        parser.error('No requests selected')
    name = args.run_name or ('sample' if args.sample else 'scored') + (f'-{args.limit}' if args.limit else '')
    if not re.fullmatch(r'[A-Za-z0-9_-]+', name):
        parser.error('Invalid run name')
    directory = ROOT_DIR / '.adworth_runs' / name
    directory.mkdir(parents=True, exist_ok=True)
    tracker = PersistentUsageTracker(directory / 'usage.json')
    client = LLMClient(usage_tracker=tracker, trace_logger=TraceLogger(directory / 'traces'))
    try:
        plans, results = run_pipeline(requests, CampaignAgent(client), EvaluatorAgent(client), directory,
                                      args.batch_size, args.delay)
    except KeyboardInterrupt:
        print('Interrupted. Rerun with the same arguments to resume completed batches.')
        return 130
    except Exception as exc:
        print(f'Run stopped ({type(exc).__name__}). Completed batches are saved. '
              'Inspect the local traces; rerun with the same arguments to resume.')
        return 1
    finally:
        saved_path = directory / 'checkpoint.json'
        count = len(json.loads(saved_path.read_text(encoding='utf-8'))['cases']) if saved_path.exists() else 0
        tracker.write_report(directory / 'usage_report.md', count)
    ids = [r.case_id for r in requests]
    path = directory / 'output.csv'
    writer = CSVWriter()
    writer.write(plans, path, expected_case_ids=ids)
    print(writer.validate(path))
    EvaluationReportWriter().write(results, directory / 'evaluation.md', expected_case_ids=ids)
    review = [e.case_id for e in results if e.requires_repair]
    atomic_json(directory / 'repair_queue.json', review)
    print(f'Run output: {path}; evaluation cases needing repair: {len(review)}')
    print('This is a staging output. Final submission publication is a separate step.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
