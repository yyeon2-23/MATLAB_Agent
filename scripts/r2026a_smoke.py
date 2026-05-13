"""Benchmark R2026a retrieval and a fixed synthetic problem; no clipboard/UI access."""
import json
from pathlib import Path
import statistics
import sys
import time
import argparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from matlab_agent.document_store import DocumentStore
from matlab_agent.knowledge import Knowledge
from matlab_agent.config import load_config
from matlab_agent.agent import Agent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generate',action='store_true')
    parser.add_argument('--output',default='reports/r2026a_smoke.json')
    parser.add_argument('--problem-file')
    args=parser.parse_args()
    store = DocumentStore(ROOT / 'knowledge/r2026a/documentation.sqlite3')
    durations = []
    samples = []
    for query in ['imageDatastore', 'trainingOptions', 'zeros', 'fft', 'trainnet', '이미지 파일 imageDatastore']:
        for repeat in range(5):
            start = time.perf_counter()
            result = store.retrieve(query)
            durations.append((time.perf_counter() - start) * 1000)
            assert result, query
            assert all(r['release'] == 'R2026a' and '/releases/R2026a/' in r['location'] for r in result)
            assert sum(len(r['text']) for r in result) <= 2200
        samples.append({'query': query, 'first_source': result[0]['location'], 'kind': result[0]['kind']})
    report = {'retrieval': {'queries': len(durations), 'median_ms': statistics.median(durations),
                            'p95_ms': sorted(durations)[int(len(durations) * .95)-1], 'samples': samples}}
    if args.generate:
        knowledge = Knowledge({'sources': [], 'chunks': [], 'edges': []}, [], store)
        cfg = load_config()
        start = time.perf_counter()
        problem = (ROOT/args.problem_file).read_text(encoding='utf-8') if args.problem_file else 'Create A as a 3-by-3 matrix of zeros using zeros. Return MATLAB code only.'
        try:
            answer = Agent(cfg, knowledge=knowledge).solve(problem, static=True)
            report['generation'] = {'seconds': time.perf_counter()-start, 'backend': cfg['inference_backend'],
                                    'fixed_problem': problem, 'result': answer,
                                    'clipboard_accessed': False, 'generated_code_executed': False}
        except Exception as exc:
            report['generation'] = {'seconds': time.perf_counter()-start, 'error_kind': getattr(exc, 'kind', type(exc).__name__)}
    (ROOT / args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    summary={'report':args.output,'retrieval':report['retrieval']}
    if args.generate:
        generation=report['generation']; result=generation.get('result',{})
        summary['generation']={'seconds':generation['seconds'],'status':result.get('status'),
                               'code':result.get('code'),'error_kind':generation.get('error_kind'),
                               'static_checks':[x['static_analysis']['status'] for x in result.get('validation',{}).get('attempts',[])]}
    print(json.dumps(summary, ensure_ascii=True, indent=2), flush=True)
    if args.generate and report['generation'].get('result',{}).get('status')!='ready':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
