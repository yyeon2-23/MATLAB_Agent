"""Complete, in-memory problem inventory for a captured Live Script."""
from dataclasses import dataclass, field
import hashlib
import json
import re
from pathlib import Path

from .errors import LocalError
from .script_context import Script, ScriptContext, build_context


@dataclass
class ProblemBlock:
    number: int
    start: int
    end: int
    heading: str
    instructions: str
    code: str

    @property
    def task(self):
        return '\n'.join(x for x in (self.heading, self.instructions) if x)


@dataclass
class Survey:
    fingerprint: str
    introduction: str
    blocks: list = field(default_factory=list)
    outline: str = ''

    def render(self):
        # Preserve every instruction. If this cannot fit the model, the caller
        # reports an input-budget error instead of silently dropping problems.
        return self.outline


def survey(script):
    rows = script.lines
    fingerprint = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode('utf-8')).hexdigest()
    blocks = []; heading = ''; notes = []; introduction = []
    i = 0
    while i < len(rows):
        kind, text = rows[i]
        if kind != 'code':
            if kind == 'heading':
                heading = text.lstrip('#').strip(); notes = []
            elif kind == 'section': notes = []
            elif text.strip(): notes.append(text)
            if not blocks and text.strip(): introduction.append(text.lstrip('#').strip())
            i += 1; continue
        start = i
        while i < len(rows) and rows[i][0] == 'code': i += 1
        code = '\n'.join(t for _, t in rows[start:i]).strip('\n')
        blocks.append(ProblemBlock(len(blocks) + 1, start, i - 1, heading, '\n'.join(notes), code))
        notes = []
    # Keep prose before nested headings too: those are often requirements for
    # every following sub-question, even without a code region of their own.
    starts={b.start:b for b in blocks};outline=[]
    for i,(kind,text) in enumerate(rows):
        if i in starts: outline.append(f'Code region [{starts[i].number}]')
        if kind!='code' and text.strip(): outline.append(text.lstrip('#').strip())
        elif kind=='code' and text.lstrip().startswith('%'): outline.append(text)
    return Survey(fingerprint, '\n'.join(introduction), blocks, '\n'.join(outline))


@dataclass
class LiveContext(ScriptContext):
    hover: bool = True
    survey: Survey | None = None
    target: ProblemBlock | None = None

    def section_text(self, limit=600):
        return self.target.task  # target requirements must never be truncated

    def problem(self):
        task = self.target.task
        if self.target.code.strip():
            task += '\n\nCurrent code in this code region:\n' + self.target.code
        return task

    def render(self, memory=None, compact=False, limit=6000):
        prior = '\n'.join(self.saved_code_before())
        parts = [f'Script: {self.path.name}; folder: {self.path.parent}',
                 'Complete problem inventory for this Live Script (reference context; solve ONLY the target region):\n' + self.survey.render(),
                 f'Target code region: [{self.target.number}]. Return the complete code for only this region. Preserve supplied code and satisfy its adjacent instructions.',
                 'Code present ABOVE the target in the current editor (execution is not verified; reuse its variable names):\n' + (prior or '(none)')]
        if self.tree_text:
            parts.append('Files next to the script:\n' + (self.tree_text[:450] if compact else self.tree_text))
        if self.mentions: parts.append('Data paths: ' + '; '.join(self.mentions))
        helpers=[b.code for b in self.survey.blocks if b.start!=self.target.start and re.match(r'^\s*function\b',b.code)]
        if helpers:parts.append('Helper functions already present in this editor (reuse their actual input/output structure):\n'+'\n\n'.join(helpers))
        # Deliberately do not slice required context by a character limit.
        return '\n\n'.join(parts)


def context_from_snapshot(snapshot):
    script = Script(Path(snapshot['path']), [(k, t) for k, t in snapshot['rows']])
    inventory = survey(script)
    target = next((b for b in inventory.blocks if b.start <= snapshot['target'] <= b.end), None)
    if target is None:
        raise LocalError('not_code_region', '마우스 위치에 해당하는 코드 영역을 찾지 못했습니다.')
    if not target.task.strip() and not target.code.strip():
        raise LocalError('empty_task', '이 코드 영역에는 문제 설명이나 코드가 없습니다.')
    base = build_context(script.path, script, (target.start, target.end), 1.0, target.task + '\n' + target.code)
    return LiveContext(base.path, base.script, base.span, base.score, base.tree_text, base.mentions,
                       workspace=snapshot.get('workspace'),survey=inventory, target=target)
