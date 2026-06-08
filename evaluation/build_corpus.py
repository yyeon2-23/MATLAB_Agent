"""Build answer-free worksheets and separate, traceable reviewed answer sheets."""
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.answer_key import FAMILIES, SOURCE_FAMILIES
from evaluation.corpus import inventory
from matlab_agent.live_script import survey
from matlab_agent.script_context import Script
from matlab_agent.course import assigned_names

QUESTIONS = ROOT.parent/'문제지'
ANSWERS = ROOT.parent/'답지'


def normalized(text):
    return text.replace('\\_', '_').lstrip('#').strip()


def task_comments(code):
    return [line.strip() for line in code.splitlines() if line.lstrip().startswith('%')
            and not re.search(r'^(?:%\s*)+(?:clear\b|options\w*\s*=|net\w*\s*=|[-]+|data\{|\d+[.]?\s*Figure)',line.strip())]


def add_extra_regions(rows, extras):
    rows = list(rows); additions = []
    for prefix, code in extras.items():
        start = next(i for i,(kind,text) in enumerate(rows) if kind=='heading' and normalized(text).startswith(prefix))
        end = next((i for i in range(start+1,len(rows)) if rows[i][0]=='heading'),len(rows))
        additions.append((end, code, prefix))
    for index,code,prefix in sorted(additions,reverse=True):
        rows[index:index] = [('text','[보완된 답안 칸] 위 작업을 재현하는 코드를 작성하세요.'),('code','% EXTRA '+prefix)]
    return rows


def canonical(family, source):
    spec = FAMILIES[family]; original = source['rows']; original_blocks=survey(Script(Path('source.m'),original)).blocks
    assert len(original_blocks)==len(spec['answers']), family
    by_code = {b.start:answer for b,answer in zip(original_blocks,spec['answers'])}
    # Replace code with a marker before inserting GUI-only answer regions.
    rows=[]; references={}; old_to_new={}; skip=-1
    for i,(kind,text) in enumerate(original):
        if i<=skip: continue
        if i in by_code:
            block=next(b for b in original_blocks if b.start==i)
            marker=f'% REF {block.number}'
            references[marker]=by_code[i];old_to_new[marker]=block.number
            notes=task_comments(block.code)
            if notes: rows.append(('text','\n'.join(n.lstrip('%').strip() for n in notes)))
            # Explicit reconstruction of provided setup removed from the worksheet.
            if family=='week3' and block.number==1:
                rows.append(('text','[주어진 초기 코드의 요구사항] face.jpg를 image로 읽고 크기 sz와 영상을 표시하세요. SqueezeNet을 net으로 불러오고 layers에 계층을 저장해 확인하세요.'))
            if family=='week3' and block.number==9: rows.append(('text','cnnLayerBehavior.jpg를 읽어 표시하세요.'))
            if family in ('week4','week7') and block.number==1: rows.append(('text','satData.mat의 영상과 라벨을 불러오세요.'))
            if family=='week4' and block.number==9: rows.append(('text','sunflower.jpg를 읽어 빨간색 채널을 redIm으로 추출하고 표시하세요.'))
            if family=='final_detection' and block.number==13:
                rows.append(('text','[제공 보조 함수] 영상과 경계 상자를 함께 [224 224]로 변환하며 나머지 셀 값은 보존합니다.'))
            if family=='mid_transfer' and block.number==5:
                rows.append(('text','[원본 제공 코드: 수정 금지] 아래 코드는 풀이가 아닌 문제의 제공 조건입니다.'))
                # Preserve exactly what the instructor supplied in the worksheet.
                references[marker]=block.code
            rows.append(('code',marker));skip=block.end
        else: rows.append((kind,normalized(text) if kind=='heading' else text))
    rows=add_extra_regions(rows,spec.get('extras',{}))
    blocks=survey(Script(Path(family+'.m'),rows)).blocks
    cases=[]; question_rows=[];answer_rows=[];prefix_code=[]
    for kind,text in rows:
        if kind!='code':
            question_rows.append((kind,text));answer_rows.append((kind,text));continue
        if not text.startswith(('% REF ','% EXTRA ')):
            question_rows.append((kind,text));answer_rows.append((kind,text));continue
        block=next(b for b in blocks if b.code==text)
        code=references[text] if text in references else spec['extras'][text.removeprefix('% EXTRA ')]
        case_id=f'{family}:{len(cases)+1:02d}'
        original_number=old_to_new.get(text)
        given=(family=='mid_transfer' and original_number==5) or (family=='final_detection' and original_number==13)
        outputs=assigned_names(code)
        task=block.task
        if outputs: task+='\nEvaluation interface (required output variable names): '+', '.join(outputs)+'.'
        cases.append({'id':case_id,'family':family,'region':len(cases)+1,'problem':task,
                      'reference':code,'prior_code':'\n'.join(prefix_code),'outputs':outputs,
                      'given':given,'original_region':original_number})
        question_rows += [('code',line) for line in (code.splitlines() if given else [f'% TODO {case_id}: 여기에 답을 작성하세요.',''])]
        answer_rows += [('code',line) for line in code.splitlines()]
        prefix_code.append(code)
    assert len(cases)==len(spec['answers'])+len(spec.get('extras',{}))
    return {'family':family,'question_rows':question_rows,'answer_rows':answer_rows,'cases':cases,'notes':spec['notes']}


def render(rows, header):
    lines=['%[text] '+header]
    for kind,text in rows:
        if kind in ('heading','text'):
            lines.extend('%[text] '+('# ' if kind=='heading' else '')+part for part in text.splitlines())
        elif kind=='section': lines.append('%%')
        else: lines.append(text)
    return '\n'.join(lines).rstrip()+'\n'


def safe_relative(source):
    path=PurePosixPath(source.replace('!/', '/').replace('.zip/','_zip/'))
    if path.is_absolute() or '..' in path.parts:raise ValueError('Unsafe source path')
    return Path(*path.parts).with_suffix('.m')


def main():
    data=inventory(ROOT.parent/'인공지능')
    assert len(data['sources'])==len(SOURCE_FAMILIES), 'Source list changed; review mapping before rebuilding'
    (ROOT/'evaluation/source_inventory.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    docs={family:canonical(family,data['sources'][spec['source']]) for family,spec in FAMILIES.items()}
    facts=json.loads((ROOT/'evaluation/data_facts.json').read_text(encoding='utf-8'))
    pictures=[]
    for name in ['Q4_answer1.jpg','Q4_answer2.jpg','Q4_answer3.jpg','Q4_answer4.JPG']:
        original=ROOT/'evaluation/data/final_detection'/name
        destination=QUESTIONS/'참고그림/final_detection'/name
        if original.exists():
            destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(original,destination);pictures.append(destination)
    records=[]
    for i,item in enumerate(data['sources']):
        family=SOURCE_FAMILIES[i];doc=docs[family];rel=safe_relative(item['source'])
        q=QUESTIONS/rel.with_name(rel.stem+'_test.m');a=ANSWERS/rel.with_name(rel.stem+'_answer.m')
        q.parent.mkdir(parents=True,exist_ok=True);a.parent.mkdir(parents=True,exist_ok=True)
        setup=[('text',f'데이터 준비: setup_exam("{family}")을 먼저 실행하고 현재 폴더를 자료 폴더로 유지하세요. setup_exam은 문제지/답지 최상위 폴더에 있습니다.'),
               ('text','제공 데이터 정보 (풀이가 아닌 파일·크기 정보): '+facts[family])]
        def figure_links(parent):
            if family!='final_detection':return []
            labels=['2. Annotation','3.4. Resized image','4.2. Detection','4.3. Threshold']
            return [('text','원문에서 제공한 비교용 참고 그림입니다. 검출·스케일링 결과는 원본 데이터로 직접 계산하세요.')] + [
                ('text',f'[{label} 참고 그림](<{os.path.relpath(p,parent).replace(chr(92),"/")}>)') for label,p in zip(labels,pictures)]
        q.write_text(render(setup+figure_links(q.parent)+doc['question_rows'],f'문제지 | {family} | 원본: {item["source"]}'),encoding='utf-8')
        answer_rows=setup+figure_links(a.parent)+[('text','검토 메모: '+note) for note in doc['notes']]+doc['answer_rows']
        a.write_text(render(answer_rows,f'답지 | R2026a | {family} | 실제 학습 정확도는 별도 측정'),encoding='utf-8')
        records.append({'source':item['source'],'source_sha256':item['sha256'],'family':family,
                        'representative':i==FAMILIES[family]['source'],'question':str(q.relative_to(QUESTIONS)),
                        'answer':str(a.relative_to(ANSWERS)),'regions':len(doc['cases'])})
    cases=[c for doc in docs.values() for c in doc['cases']]
    bundle={'version':1,'source_count':len(records),'family_count':len(docs),'records':records,'documents':docs,
            'cases':cases,'answer_content_available_to_model':False,'training_performed':False}
    (ROOT/'evaluation/corpus.json').write_text(json.dumps(bundle,ensure_ascii=False,indent=2),encoding='utf-8')
    for folder in (QUESTIONS,ANSWERS):
        with (folder/'00_파일목록.csv').open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=list(records[0]));writer.writeheader();writer.writerows(records)
    print(json.dumps({'sources':len(records),'families':len(docs),'regions':len(cases),'scored_regions':sum(not c['given'] for c in cases)},indent=2))


if __name__=='__main__':main()
