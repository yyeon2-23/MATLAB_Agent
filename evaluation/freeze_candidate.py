"""Freeze a production candidate before its development assessment.

Records module/config/asset hashes and the automated test result. Holdout
results must not be opened before this file exists.
"""
import argparse,hashlib,json,re,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.diagnostics import BUILD

ASSETS=['config.json','knowledge/r2026a/documentation.sqlite3','knowledge/r2026a/network_facts.json','.runtime/tokenizer.json',
        'evaluation/corpus.json','evaluation/holdout4_frozen.json','evaluation/holdout5_frozen.json','evaluation/holdout6_frozen.json']


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args()
    out=ROOT/a.output
    if out.exists():raise SystemExit('Candidate already frozen; use a new file')
    run=subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q','-p','no:cacheprovider','tests'],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
    tail=run.stdout.strip().splitlines()[-1] if run.stdout.strip() else ''
    passed=int(m[1]) if (m:=re.search(r'(\d+) passed',tail)) else 0
    failed=int(m[1]) if (m:=re.search(r'(\d+) (?:failed|error)',tail)) else 0
    if run.returncode or failed:raise SystemExit('Tests failed; not freezing:\n'+run.stdout[-3000:])
    frozen={'created_utc':datetime.now(timezone.utc).isoformat(),'build':BUILD,'tests':{'passed':passed,'failed':failed},
            'module_sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in (ROOT/'matlab_agent').glob('*.py')},
            'assets_sha256':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in ASSETS},
            'config':json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig')),
            'blind_holdout':'holdout6','blind_results_opened':False,'fine_tuning_performed':False}
    out.write_text(json.dumps(frozen,indent=2),encoding='utf-8')
    print(json.dumps({'build':BUILD,'tests':frozen['tests']}))


if __name__=='__main__':main()
