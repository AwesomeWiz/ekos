"""Offline evidence verification. No unpublished labels, services or graph imports."""
import hashlib,json,sys,subprocess,tempfile,shutil,csv
from pathlib import Path
from workload import labels
ROOT=Path(__file__).resolve().parent
def read(name):return json.loads((ROOT/name).read_bytes())

def main():
    if not __debug__:raise RuntimeError('Assertions required')
    pins=(ROOT/'manifest.sha256').read_text().splitlines()
    assert {l[66:] for l in pins}=={p.name for p in ROOT.iterdir() if p.is_file() and p.name!='manifest.sha256'}
    for line in pins:
        assert hashlib.sha256((ROOT/line[66:]).read_bytes()).hexdigest()==line[:64],line[66:]
    with tempfile.TemporaryDirectory() as tmp:
        for raw in ROOT.glob('*.json'):shutil.copyfile(raw,Path(tmp)/raw.name)
        subprocess.run([sys.executable,'-B',str(ROOT/'analyze.py')],cwd=tmp,check=True,stdout=subprocess.DEVNULL)
        subprocess.run([sys.executable,'-B',str(ROOT/'chart.py')],cwd=tmp,check=True)
        for name in ('summary.csv','distributions.csv','model-summary.json','results.html'):
            assert (Path(tmp)/name).read_bytes()==(ROOT/name).read_bytes(),name
    data=list(csv.DictReader((ROOT/'summary.csv').read_text().splitlines()))
    assert len(data)==23
    for d in data:
        assert d['queries']==d['answer_ok']==d['proof_ok']
        assert d['gated']==d['withheld_ok']
        if d['arm']=='stats':
            record=next(r for r in read(d['file'])['raw'] if r['stage']=='statistics')
            assert 'ix_fact_versions_k1' in str(record['after'])
        if d['records']=='32':
            for r in read(d['file'])['raw']:
                if 'trial' not in r:continue
                assert r['status']==('missing' if r['case']=='missing' else 'answer')
    for name in ('graph1000.json','tide1000.json'):
        wrong=[r for r in read(name)['raw'] if 'witnesses' in r and not r['witnesses']]
        assert len(wrong)==6 and all(r['case']=='two_hop' and r['result'][1]==sorted(labels(1000)['two_hop'][1]) for r in wrong)
    first,second=read('official.json'),read('official-local.json')
    assert sum(s['ok'] for s in first['steps'] if s['name']=='add_episode')==0
    assert [s['ok'] for s in second['steps'] if s['name']=='add_episode']==[True,True]
    assert read('model-summary.json')['primary_nonempty'] is False
    native=read('native-direct.json')
    assert len(native['prefixes'])==2
    assert [s['value_and_episode_ok'] for s in read('model-summary.json')['native_direct']]==[18,18]
    assert all(len(p['queries'])==18 for p in native['prefixes'])
    print('Verified',len(pins),'files and reproduced all 23 summary rows.')
if __name__=='__main__':main()
