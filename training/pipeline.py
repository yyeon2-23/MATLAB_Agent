"""Installed-help indexing and verified-example training, entirely offline."""
import argparse
from datetime import datetime
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.offline import enable_offline
from matlab_agent.processes import hidden_process_options
enable_offline()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage',choices=['index','prepare','train','all'],default='index')
    p.add_argument('--steps',type=int,default=20)
    p.add_argument('--docroot',default=r'C:\Program Files\MATLAB\R2026a\help')
    p.add_argument('--output')
    p.add_argument('--data',default='training/corpus/matlab_docs.sqlite3')
    p.add_argument('--resume-adapter')
    a=p.parse_args()
    def run(module,*args):
        result=subprocess.run([sys.executable,'-m','training.'+module,*args],cwd=ROOT,**hidden_process_options())
        if result.returncode:raise SystemExit(result.returncode)
    if a.stage in ('index','all'):run('r2026a_corpus','--docroot',a.docroot)
    if a.stage in ('prepare','all'):run('build_dataset')
    if a.stage in ('train','all'):
        if not (ROOT/a.data).is_file():raise SystemExit('Local verified dataset missing; run --stage prepare first.')
        output=a.output or 'training/checkpoints/local-'+datetime.now().strftime('%Y%m%d-%H%M%S')
        run('gpu_probe')
        extra=['--resume-adapter',a.resume_adapter] if a.resume_adapter else []
        run('train_qlora','--data',a.data,'--steps',str(a.steps),'--output',output,*extra)
        print('Local training output: '+output,flush=True)
    return 0


if __name__=='__main__':raise SystemExit(main())
