import math,re
from collections import Counter,defaultdict
from .config import ROOT,read_json
from .document_store import DocumentStore

CLASSES=['Course','Lecture','Concept','Problem','Constraint','Function','CodeExample','DataType','Workflow','Release','Error','Source']
RELATIONS=['uses_api','has_constraint','illustrates','prerequisite_of','compatible_with','requires','fixes','mentions']

def tokens(text): return re.findall(r'[a-zA-Z_][a-zA-Z_0-9]*|[가-힣]+',text.lower())

def release_key(s):
    m=re.fullmatch(r'R?(\d{4})([ab])',s or '')
    return (int(m[1]),m[2]) if m else (0,'a')

class Knowledge:
    def __init__(self,index=None,graph=None,document_store=None,course=None,allow_course_answers=False,official_only=False):
        self.document_store=document_store if document_store is not None else (DocumentStore(ROOT/'knowledge/r2026a/documentation.sqlite3') if index is None else None)
        if official_only:
            index={'sources':[],'chunks':[],'edges':[]};graph=[];course=False
        self.index=index if index is not None else read_json(ROOT/'knowledge/index.json',{'sources':[],'chunks':[],'edges':[]})
        self.edges=self.index.get('edges',[])+(graph if graph is not None else read_json(ROOT/'knowledge/approved_graph.json',[]))
        if course is None and index is None:
            from .course import default_course
            course=default_course(allow_course_answers)
        self.course=course if course not in (None,False) and course.ok else None

    def retrieve(self,query,release='R2026a',workflow='auto',budget=2200,mode='graph',exclude=()):
        if mode=='none': return []
        from .coding_contracts import documentation_query
        doc_query=documentation_query(query,workflow)
        if self.course is not None:
            # 강의 DB(같은 과제 task·앞 섹션 변수·데이터셋·정리본)를 먼저 채우고, 남은 예산에
            # 그 task가 쓰는 API의 R2026a 구문을 붙인다(온톨로지: Task-uses_api->Function).
            course,apis=self.course.retrieve(query,int(budget*.65),exclude)
            used=sum(len(e['text']) for e in course)
            # 문장 전체 FTS(0.7~2.5초, 무관한 동명 함수 혼입) 대신 API 이름으로만 구문을 찾는다(약 15ms).
            names=list(dict.fromkeys(apis+re.findall(r'\b[a-z]+[A-Z]\w*\b|\b[A-Za-z]\w*(?=\()',query)))[:8]
            docs=self._documents(documentation_query(' '.join(names)+' '+query,workflow) if workflow=='modern' else (' '.join(names) if names else query),release,budget-used,mode)
            return course+docs
        if workflow=='auto':
            workflow='modern' if re.search(r'\b(trainnet|dlnetwork|imagePretrainedNetwork)\b',query) else ('legacy' if re.search(r'\b(alexnet|trainNetwork)\b',query,re.I) else 'any')
        allowed={s['source_id'] for s in self.index['sources'] if s.get('retrieval_allowed') and s.get('split') not in ('test','validation') and s.get('kind')!='evaluation_answer'}
        docs=[d for d in self.index['chunks'] if d['source_id'] in allowed
              and (not d.get('release') or release_key(d['release'])<=release_key(release))
              and (workflow=='any' or d.get('workflow','any') in ('any',workflow))]
        if not docs:return self._documents(doc_query,release,budget,mode)
        # Reserve space for actual installed help; catalogue summaries alone do not displace course context.
        local=self._documents(doc_query,release,min(1100,budget//2),mode)
        local=[d for d in local if d.get('kind')=='local_reference']
        remaining=budget-sum(len(d['text']) for d in local)
        terms=[Counter(tokens(d['text'])) for d in docs]; avg=sum(map(lambda t:sum(t.values()),terms))/len(terms)
        df=Counter(t for term in terms for t in term);q=set(tokens(query));scores={}
        for d,t in zip(docs,terms):
            score=0
            for word in q:
                freq=t[word]
                if freq:
                    idf=math.log(1+(len(docs)-df[word]+.5)/(df[word]+.5))
                    score+=idf*freq*2.5/(freq+1.5*(.25+.75*sum(t.values())/max(avg,1)))
            scores[d['chunk_id']]=score
        graph_proof=defaultdict(list)
        if mode=='graph':
            adjacent=defaultdict(list)
            for e in self.edges:
                if e.get('review_status')!='approved' or e.get('source_id') not in allowed:continue
                if e.get('context','any') not in ('any',workflow) and workflow!='any':continue
                adjacent[e['subject']].append((e['object'],e));adjacent[e['object']].append((e['subject'],e))
            frontier=[k for k,v in sorted(scores.items(),key=lambda p:-p[1])[:3] if v>0];seen=set(frontier)
            for hop in range(2):
                nxt=[]
                for node in frontier:
                    for target,e in adjacent[node]:
                        if target in scores and target not in seen:
                            scores[target]+=0.3/(hop+1);graph_proof[target].append(e)
                        if target not in seen: seen.add(target);nxt.append(target)
                frontier=nxt
        result=[];used=0;seen_text=set()
        for d in sorted(docs,key=lambda d:-scores[d['chunk_id']]):
            if scores[d['chunk_id']]<=0 or d['text'] in seen_text:continue
            # 조각 자체를 잘라서 거짓 문맥을 만들지 않습니다.
            if used+len(d['text'])>remaining:continue
            used+=len(d['text']);seen_text.add(d['text'])
            result.append(dict(d,score=round(scores[d['chunk_id']],4),graph_evidence=graph_proof[d['chunk_id']]))
        if local:return local+result
        return result+self._documents(doc_query,release,budget-used,mode)

    def _documents(self,query,release,budget,mode):
        if self.document_store is None:return []
        return self.document_store.retrieve(query,release=release,budget=budget,graph=mode=='graph')
