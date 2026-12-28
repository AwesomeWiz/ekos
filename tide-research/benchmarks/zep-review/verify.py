"""Offline review of recorded observations. Requires the pinned baseline in Git."""
import hashlib,json,re,subprocess
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[2]
rev='e11c2dc7d1f09d222a80a94b78f0b65aa1b89e7b'
def git(*args):return subprocess.check_output(['git',*args],cwd=root)
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read(name):return json.loads((here/(name+'.json')).read_bytes())
assert not git('diff','--name-only',rev,'--','tide-oracle','tide-research/tests','tide-research/tide','tide-research/intelligence','tide-research/benchmarks/final-research')
for name,count in [('manifest.sha256',87),('gap/manifest.sha256',126)]:
    d=here.parent/'final-research'
    lines=(d/name).read_text().splitlines()
    assert len(lines)==count-1
    for line in lines:assert digest(d/line[66:])==line[:64],line
fixtures=dict(re.findall(r'"([^"]+\.json)": "([a-f0-9]{64})"',(root/'tide-oracle/tests/test_schema.py').read_text()))
assert len(fixtures)==4 and all(digest(root/'tide-research/tests/fixtures'/k)==v for k,v in fixtures.items())
t=read('temporal')
assert len(t['rows'])==11 and len(t['insert_ms'])==4
for r in t['rows'][:5]:
    assert r['graph_filter']==sorted([o['owner_id'],w] for o in r['tide']['rows'] for w in o['witnesses'])
    assert len(r['filter_ms'])==3
assert [r['tide']['status'] for r in t['rows']]==['exact']*8+['unavailable','insufficient_data','unavailable']
assert [x['ends'] for x in t['explicit_contradiction']]==[[10,None],[None,10],[None,None]]
calls=[c for r in read('extraction') for c in r['calls']]
assert len(calls)==4 and all(c['status']==200 for c in calls)
assert [sum(c['usage'][k] for c in calls) for k in ('prompt_tokens','completion_tokens')]==[5097,2209]
d=read('lme-results')
assert sum(d['counts'].values())==500 and len(d['rows'])==12 and len(set(d['ids']))==22
for m,expected in [('bm25',[4,10,11,11]),('bge',[4,9,9,9]),('graphiti_rrf_default',[4,11,11,11]),('fr1_rrf',[4,9,9,11])]:
    assert [sum(max(r['ranks'][m])<=k for r in d['rows']) for k in (1,3,5,10)]==expected
for doc in here.glob('*.md'):
    for link in re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf8')):
        if '://' not in link:assert (here/link).exists(),link
print('Verified recorded temporal, extraction and retrieval results, FR1/G1 manifests and AT01 pins.')
