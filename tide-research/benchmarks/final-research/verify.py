"""Integrity, pairing, frozen data and scoring invariants. Run without -O."""
from common import *
import subprocess, importlib.metadata as meta
from jsonschema import Draft202012Validator
from xml.etree import ElementTree
from benchmarks.conversation.evaluate_v2 import load_inputs

BASE='b588b68b3618c3c247ad9506e3a5b631cc409411'
repo=ROOT.parents[2]
def git(*args):
    return subprocess.check_output(['git',*args],cwd=repo)
def sha(data):
    return hashlib.sha256(data).hexdigest()

def ram():
    if os.name=='nt':
        import ctypes
        m=(ctypes.c_ulonglong*8)()
        m[0]=64
        assert ctypes.windll.kernel32.GlobalMemoryStatusEx(m)
        return m[1]//2**20
    return os.sysconf('SC_PHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')//2**20

def audit():
    assert git('rev-parse','HEAD').decode().strip()==BASE
    assert not git('diff','--name-only',BASE)
    assert len(read('labels'))==150 and len(load_inputs()[2])==180
    fixtures=repo/'tide-research/tests/fixtures'
    digests=dict(re.findall(r'"([^"]+\.json)": "([a-f0-9]{64})"',(repo/'tide-oracle/tests/test_schema.py').read_text()))
    assert len(digests)==4 and all(sha((fixtures/f).read_bytes())==h for f,h in digests.items())
    reports={}
    for task,pin in (('task2','93cedfcc6969dace777682517b927f429896417a'),('task3','0244412799e7ae0f036c8c2f4057f90ce82ec5f8')):
        data=json.loads((ROOT.parent/task/'manifest.json').read_bytes())
        hashes=data.get('sha256') or {x['path']:x['sha256'] for x in data['inventory'] if x['sha256']}
        changed=[p for p,h in hashes.items() if sha((repo/p).read_bytes())!=h]
        historical={p:sha(git('show',pin+':'+p))==hashes[p] for p in changed}
        reports[task]=dict(pin=pin,hashed=len(hashes),later_changes=historical)
        assert all(historical.values()),historical
    assert all(sha((repo/l[66:]).read_bytes())==l[:64] for l in
               (repo/'docs/productization-manifest.sha256').read_text().splitlines())
    paths=git('ls-tree','-r',BASE,'tide-oracle','tide-research/tests','tide-research/benchmarks','tide-research/tide')
    packages={k:meta.version(k) for k in ('torch','sentence-transformers','chromadb','pdfplumber','reportlab','pytest','fastapi','jsonschema')}
    return dict(baseline=BASE,protocol=PROTOCOL,fixtures=digests,existing=reports,protected_git_listing=sha(paths),
                python=platform.python_version(),system=platform.system(),release=platform.release(),
                processor=platform.processor(),threads=os.cpu_count(),packages=packages,torch_threads=2,
                ram_mib=ram(),ram_source='GlobalMemoryStatusEx' if os.name=='nt' else 'sysconf')

def verify():
    v=Draft202012Validator(json.loads((ROOT/'row.schema.json').read_bytes()))
    for name,n in [('comparison',3600),('robust',1680),('wording',1440),('temporal',1974),('generation',20),
                   ('schema-arm',20),('dense-arm',20),('full-arm',20)]:
        rows=load(name)
        assert len(rows)==n
        seen=set()
        for r in rows:
            v.validate(r)
            assert r['protocol']==PROTOCOL and min(r['cpu_ms'],r['ms'])>=0
            key=r['case'],r['architecture'],r['repeat']
            assert key not in seen
            seen.add(key)
            if name!='temporal':
                assert set(r['candidates']+r['citations'])<=set(r['eligible'])
                if name not in ('robust','wording') or r['expected']['sources']:
                    assert grade(r.copy(),r['expected'])['correct']==r['correct']
            else:
                assert (r['answer']==r['expected'])==r['correct']
    for m in ('B1','B2','B3','B4','B5','B6','P1','ABL-CONT'):
        for i in range(3):
            assert {r['case'] for r in load('comparison') if r['architecture']==m and r['repeat']==i}==set(read('labels'))
    for name in ('generation','schema-arm','dense-arm','full-arm'):
        assert [r['case'] for r in load(name)]==[r['case'] for r in load('generation')]
    assert len(load('pairs'))==150 and all(not(r['disclosure'] or r['influence']) for r in load('pairs'))
    assert all(not r['authorization_violation'] for r in load('evidence'))
    for chart in {**load('figures'),**load('extra-figures')}:
        ElementTree.parse(OUT/(chart+'.svg'))
    return audit()

if __name__=='__main__':
    data=verify()
    if '--capture' in sys.argv:save('environment',data)
    print('Validated 8,774 paired records, historical hashes, baseline and chart XML.')

