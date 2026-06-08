"""Answer-isolated, resumable local evaluation of code regions.

Only the selected problem, full problem inventory, *preceding* reference code,
provided data metadata and official API documentation reach the model. Current
and future reference answers, submissions, course answer DB and scores do not.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matlab_agent.agent import Agent,make_client
from matlab_agent.config import load_config
from matlab_agent.document_store import DocumentStore
from matlab_agent.knowledge import Knowledge
from matlab_agent.script_context import Script
from matlab_agent.live_script import LiveContext,survey
from matlab_agent.diagnostics import setup_logging

METADATA={
 'assignment1':'Images/ has 5 class folders: Pizza, Hot Dog, Ice Cream, French Fries, Chocolate Cake.',
 'assignment2':'dataAssignment2.mat contains xTrain uint8 [32 32 3 50000], xTest uint8 [32 32 3 10000], yTrain and yTest categorical labels.',
 'assignment3':'detector.mat contains detector (fasterRCNNObjectDetector); assignment3_testImage.JPG is the test image.',
 'assignment4':'classify3InstrumentsData_SequenceLength.mat: XTrain cell [380 1], XTest cell [90 1]; each recording is channels x time, 1 x variable length. YTrain,YTest categorical; fs sampling rate. net1.mat/net2.mat contain provided dlnetwork objects net1/net2. Evaluate provided models as instructed; show the requested training call commented out.',
 'week2':'harper.jpg is the single image. petImages/ has class subfolders, including Lucy. Use the actual label categories to derive the class count.',
 'week3':'face.jpg and cnnLayerBehavior.jpg are present. The network is SqueezeNet.',
 'week4':'satData.mat: XTrain uint8 [28 28 4 3000], XVal and XTest [28 28 4 600], YTrain,YVal,YTest categorical with six categories. Channel 4 is infrared. sunflower.jpg and roses.JPG exist.',
 'week7':'satData.mat: XTrain uint8 [28 28 4 3000], XVal and XTest [28 28 4 600], YTrain,YVal,YTest categorical with six categories. Use XVal,YVal for validation, never XTest,YTest.',
 'final_spectrogram':'fluteSound.mat contains flute double [1 3528] and fs scalar sampling rate. Q2_Spectrograms/ has 3 instrument class folders.',
 'final_detection':'petGT.mat contains table petGT: imageFilename and box-label columns including Ginny. Image paths may point to the old PC; actual images are petImages/<class>/<filename>. detector.mat contains fasterRCNNObjectDetector detector. Provided scaleGT resizes an image and its boxes together to [224 224], preserving labels.',
 'mid_transfer':'q2_data/ is the image data folder with class subfolders including squirrel.',
 'mid_cnn':'q3_data.mat: xTrain double [28 28 1 4000], xTest double [28 28 1 1000], yTrain,yTest categorical with categories 0 through 9.',
}


def context(case,document):
    rows=[('heading',case['family']),('text',METADATA[case['family']])]
    target=None
    for other in document['cases']:
        rows.extend([('heading',other['id']),('text',other['problem'])])
        start=len(rows)
        # Teacher-forced region completion: preceding correct workspace only.
        helper=other.get('given',False) and other['reference'].lstrip().startswith('function ')
        code=other['reference'] if other['region']<case['region'] or helper else ''
        rows.extend(('code',line) for line in (code.splitlines() or ['']))
        if other['id']==case['id']:target=start
    path=ROOT.parent/'문제지'/f'{case["family"]}_test.m'
    script=Script(path,rows);inventory=survey(script)
    block=next(b for b in inventory.blocks if b.start==target)
    return LiveContext(path,script,(block.start,block.end),1.0,METADATA[case['family']],[],survey=inventory,target=block)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--label',required=True);parser.add_argument('--ctx',type=int)
    parser.add_argument('--only');parser.add_argument('--limit',type=int);parser.add_argument('--config')
    parser.add_argument('--repair-from');parser.add_argument('--runtime');args=parser.parse_args()
    setup_logging();bundle=json.loads((ROOT/'evaluation/corpus.json').read_text(encoding='utf-8'))
    cfg=dict(load_config(args.config),keep_alive=120)
    assets={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in
            (ROOT/'knowledge/r2026a/documentation.sqlite3',ROOT/'knowledge/r2026a/network_facts.json',ROOT/'.runtime/tokenizer.json') if p.exists()}
    if args.ctx:cfg['num_ctx']=args.ctx
    # No coursework solution or answer-derived rule can enter either condition.
    knowledge=Knowledge(index={'sources':[],'chunks':[],'edges':[]},graph=[],course=False,
                        document_store=DocumentStore(ROOT/'knowledge/r2026a/documentation.sqlite3'))
    client=make_client(cfg);agent=Agent(cfg,client,knowledge)
    last_response={};generate=client.generate
    def tracked_generate(*a,**kw):
        answer=generate(*a,**kw);last_response.clear()
        if isinstance(answer,dict):last_response.update(answer)
        return answer
    client.generate=tracked_generate
    path=ROOT/'reports'/f'{args.label}.json'
    prior={};grades={}
    if args.repair_from:
        prior_report=json.loads((ROOT/'reports'/args.repair_from).read_text(encoding='utf-8'))
        prior={r['id']:r for r in prior_report['rows']}
        grades={r['id']:r for r in json.loads((ROOT/'reports'/args.runtime).read_text(encoding='utf-8'))}
    report=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'label':args.label,'rows':[],
        'protocol':'region completion with correct preceding workspace; not autonomous whole-script execution',
        'course_answers_accessible':False,'current_or_future_answer_key_in_prompt':False,
        'preceding_reference_code_supplied':True,
        'instructor_provided_helper_functions_supplied':True,
        'model_weights_modified_by_training':False,'evidence_assets_sha256':assets,'config':cfg,'source_sha256':hashlib.sha256((ROOT/'matlab_agent/agent.py').read_bytes()).hexdigest(),
        'corpus_sha256':hashlib.sha256((ROOT/'evaluation/corpus.json').read_bytes()).hexdigest(),
        'module_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'matlab_agent').glob('*.py')}}
    current_modules={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'matlab_agent').glob('*.py')}
    if report.get('module_sha256')!=current_modules or report.get('config')!=cfg:
        raise SystemExit('Source/config changed since this label began. Use a new label; never mix conditions in one result.')
    if report.get('evidence_assets_sha256')!=assets:raise SystemExit('Evidence assets changed; use a new label.')
    if report.get('corpus_sha256')!=hashlib.sha256((ROOT/'evaluation/corpus.json').read_bytes()).hexdigest():
        raise SystemExit('Corpus changed since this label began. Use a new label.')
    if args.repair_from and report.get('rows') and (report.get('repair_from')!=args.repair_from or report.get('prior_runtime')!=args.runtime):
        raise SystemExit('Repair inputs changed since this label began. Use a new label.')
    done={r['id'] for r in report['rows']}
    if prior:
        report['repair_protocol']='Previous candidate, MATLAB error, required output type/shape and prior workspace. No current/future reference code, expected numeric answers, labels, weights or image contents supplied.'
        report['repair_from']=args.repair_from
        report['prior_runtime']=args.runtime
    cases=[c for c in bundle['cases'] if not c['given'] and (not args.only or c['id'] in args.only.split(','))]
    if args.limit:cases=cases[:args.limit]
    try:
        for case in cases:
            if case['id'] in done:continue
            ctx=context(case,bundle['documents'][case['family']]);states=[];start=time.monotonic()
            last_response.clear()
            problem=ctx.problem()
            grade=grades.get(case['id'],{})
            if prior and (grade.get('status')=='passed' or (grade.get('status')=='gui_static_only' and grade.get('checks'))):
                report['rows'].append(dict(prior[case['id']],reused_from=args.repair_from));continue
            if prior:
                old=prior[case['id']]
                errors=grade.get('message','')
                if old['status']!='ready':
                    errors+=' '+str(old.get('notes',[]))+' '+str([a.get('errors',[]) for a in old.get('validation',{}).get('attempts',[])])
                ctx.repair_feedback={'diagnostic':errors[:2400],'previous_candidate':old.get('code','') or old.get('rejected_candidate','')}
                if 'smoke' in errors+ctx.repair_feedback['previous_candidate']:
                    ctx.repair_feedback['runtime_note']='smokeTrain, smokeLegacyTrain, smokeDetect and smokePredict are temporary evaluation wrappers, NOT MATLAB APIs. Write the public trainnet, trainNetwork, detect and minibatchpredict APIs instead. Do not copy smoke names into your code.'
            try:result=agent.solve(problem,script=ctx,progress=states.append)
            except Exception as exc:
                from matlab_agent.diagnostics import exception
                exception('benchmark',exc)
                result={'status':'error','code':'','error_kind':getattr(exc,'kind',type(exc).__name__)}
            row={'id':case['id'],'family':case['family'],'seconds':round(time.monotonic()-start,2),'states':states,
                 'status':result['status'],'code':result.get('code',''),'error':result.get('error_kind'),
                 'notes':result.get('missing_context',[]),'validation':result.get('validation',{})}
            if result['status']!='ready':row['rejected_candidate']=result.get('rejected_candidate') or last_response.get('code','')
            report['rows'].append(row)
            report['summary']={'total':len(report['rows']),'ready':sum(r['status']=='ready' for r in report['rows']),
                               'needs_context':sum(r['status']=='needs_context' for r in report['rows']),
                               'errors':sum(r['status']=='error' for r in report['rows']),
                               'semantic_correctness':'not yet graded'}
            temp=path.with_suffix('.tmp');temp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)
            print(json.dumps({k:row[k] for k in ('id','seconds','status','error')},ensure_ascii=True),flush=True)
    finally:
        client.unload()
    report['summary']={'total':len(report['rows']),'ready':sum(r['status']=='ready' for r in report['rows']),
                       'needs_context':sum(r['status']=='needs_context' for r in report['rows']),
                       'errors':sum(r['status']=='error' for r in report['rows']),
                       'semantic_correctness':'not yet graded'}
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report['summary']),flush=True)


if __name__=='__main__':main()
