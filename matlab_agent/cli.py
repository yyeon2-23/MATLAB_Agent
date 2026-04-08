import argparse,json,sys,subprocess
from pathlib import Path
from .config import ROOT,load_config
from .processes import hidden_process_options

def main(argv=None):
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser(description='로컬 MATLAB 학습 보조 (외부 LLM 전송 없음)');p.add_argument('--config')
    subs=p.add_subparsers(dest='command',required=True)
    subs.add_parser('doctor');subs.add_parser('tray')
    for name in ('retrieve','solve'):
        s=subs.add_parser(name);s.add_argument('--file',required=True);s.add_argument('--mode',choices=['none','text','graph']);s.add_argument('--constraints');s.add_argument('--no-static',action='store_true');s.add_argument('--script',help='문제를 고른 .m/.mlx 파일 (생략 시 MATLAB 열린 파일에서 자동 탐색)')
    s=subs.add_parser('ingest');s.add_argument('files',nargs='+');s.add_argument('--allow-root',action='append',required=True);s.add_argument('--workflow',default='any',choices=['any','legacy','modern']);s.add_argument('--release')
    args=p.parse_args(argv)
    if args.command=='tray':
        from .startup import launch
        return launch(args.config)
    try:
        cfg=load_config(args.config)
        if args.command=='doctor':
            a=subprocess.run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'scripts/doctor.ps1')],cwd=ROOT,**hidden_process_options())
            b=subprocess.run([sys.executable,str(ROOT/'scripts/run_diagnostics.py')],cwd=ROOT,**hidden_process_options())
            return a.returncode or b.returncode
        if args.command=='ingest':
            from .ingest import ingest
            result=ingest(args.files,ROOT/'knowledge',args.allow_root,args.release,args.workflow)
            print(json.dumps({'sources':len(result['sources']),'chunks':len(result['chunks']),'pending_edges':len(result['edges'])}));return 0
        problem=Path(args.file).read_text(encoding='utf-8-sig')
        if args.mode:cfg['retrieval']=args.mode
        if args.command=='retrieve':
            from .knowledge import Knowledge
            print(json.dumps(Knowledge().retrieve(problem,cfg['matlab_release'],cfg.get('workflow','auto'),cfg['max_evidence_chars'],cfg['retrieval']),ensure_ascii=False,indent=2));return 0
        from .agent import Agent
        constraints=json.loads(Path(args.constraints).read_text(encoding='utf-8-sig')) if args.constraints else None
        from .script_context import ScriptLocator,context_for_file
        script=context_for_file(args.script,problem) if args.script else ScriptLocator(cfg).resolve(problem)
        result=Agent(cfg).solve(problem,constraints=constraints,static=False if args.no_static else None,script=script)
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['status']=='ready' else 3
    except Exception as e:
        print(json.dumps({'status':'error','kind':getattr(e,'kind',type(e).__name__),'message':str(e)},ensure_ascii=False),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
