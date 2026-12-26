import sys, json, hashlib, os
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from common import load, read, eligible, strings, bm25, graph_order, typed, grade, AUTH, SEED, timed, row
OUT=HERE/os.environ.get('GAP_RUN','results')
assert OUT.parent==HERE
OUT.mkdir(exist_ok=True)
def sha(data):
    return hashlib.sha256(data).hexdigest()
def store(name,obj):
    with (OUT/(name+'.json')).open('x',encoding='utf8',newline='\n') as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        f.write('\n')
def data(name):
    return json.loads((OUT/(name+'.json')).read_bytes())
def preserve():
    f=HERE.parent/'manifest.sha256'
    assert sha(f.read_bytes())=='848edee1c1dd983907082388169b889dbf1d4f80a47648052288c5d2fd1fef5a'
    for line in f.read_text().splitlines():
        assert sha((HERE.parent/line[66:]).read_bytes())==line[:64],line
    return 1+len(f.read_text().splitlines())

