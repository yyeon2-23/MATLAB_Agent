"""Pure parsers and SQLite helpers for installed local documentation. No network I/O."""
import re,sqlite3
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit,unquote
RELEASE="R2026a"

def valid_reference_url(url):
    p = urlsplit(url)
    return (p.scheme == 'https' and p.netloc == 'www.mathworks.com'
            and p.path.startswith(f'/help/releases/{RELEASE}/') and p.path.endswith('.html')
            and '..' not in unquote(p.path).split('/') and '\\' not in unquote(p.path)
            and not p.query and not p.fragment and not p.username)

class DocParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]; self.parts=[]; self.title=[]; self.links=[]; self.found=False
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        active = bool(self.stack and self.stack[-1][1]) or a.get('id') in ('doc_center_content','doc-content') or tag=='main' or a.get('role')=='main'
        skip = bool(self.stack and self.stack[-1][2]) or tag in ('script','style','nav','footer','noscript')
        if active:self.found=True
        if active and tag=='a' and a.get('href'):self.links.append(a['href'])
        if active and tag in ('p','pre','li','h1','h2','h3','h4','br','tr'):self.parts.append('\n')
        if tag not in ('br','img','input','meta','link','hr','source','wbr','area','base','embed','param','col'):
            self.stack.append((tag,active,skip))
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:
                if self.stack[i][1] and tag in ('p','pre','li','h1','h2','h3','h4','tr','div'):self.parts.append('\n')
                del self.stack[i:];break
    def handle_data(self, value):
        if self.stack and self.stack[-1][0]=='title':self.title.append(value)
        if self.stack and self.stack[-1][1] and not self.stack[-1][2]:self.parts.append(value)
    @property
    def text(self):
        return '\n'.join(re.sub(r'[ \t\r\f\v]+',' ',x).strip() for x in ''.join(self.parts).splitlines() if x.strip())

def release_markers(html):
    found=set()
    class Metadata(HTMLParser):
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            if tag=='meta' and attrs.get('name','').lower() in ('docrelease','release'):
                value=attrs.get('content','')
                if re.fullmatch(r'R20\d{2}[ab]',value,re.I):found.add(value)
    parser=Metadata();parser.feed(html)
    for script in re.findall(r'<script\b[^>]*>(.*?)</script>',html,re.I|re.S):
        found.update(re.findall(r'\b(?:docrelease|release)["\']?\s*[:=]\s*["\'](R20\d{2}[ab])["\']',script,re.I))
    return found

def connect(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path)
    db.execute('''CREATE TABLE IF NOT EXISTS documents (
      source_id TEXT PRIMARY KEY, url TEXT NOT NULL UNIQUE, title TEXT,
      source_release TEXT, validated_release TEXT, toolbox TEXT, fetched_at TEXT,
      content_sha256 TEXT, text TEXT, status TEXT, robots_allowed INTEGER,
      training_allowed INTEGER, rights_status TEXT, error TEXT)''')
    return db
