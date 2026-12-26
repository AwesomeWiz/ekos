"""Standalone paper figure index and long-form CSV for reproduction."""
from common import *
import csv,base64
from html import escape
from statistics import median
from analysis import groups
import analysis
stats=load('stats')
data=load('figures')
analysis.plots={}
bars=analysis.bars
bars('ownership','Ownership retrieval with different clocks',
     {k:sum(x['correct'] for x in g) for k,g in groups([r for r in load('ownership')['rows'] if not r['repeat']],lambda r:r['mode']).items()},
     'Exploratory | 11 AT01 ownership cases | BM25 top 3 | owner sets and status only')
bars('serving','Compile, resolve and answer at 10,000 entities (ms)',
     {m:median(x[m]['ms'] for x in load('serving')['rows'] if x['n']==10000) for m in ('scan','rebuild','reuse','incremental')},
     'Task 3 synthetic serving paths | median of three | single-record correction in incremental')
bars('support','Unsupported outputs in the evidence fixture suite',
     {'slot drafts':stats['support']['full'][4],'verified claims':stats['support']['full'][2]},
     'Offline draft heuristic and verified path differ | 30 cases | no unverified drafts released')
bars('modality','Document verification outcomes',
     {'typed operators / 8':sum(x['exact'] for x in load('documents')['operators']),
      'native prompts / 9':sum(x['correct'] for x in load('documents')['physical']['answers']),
      'transfer answers / 14':sum(x['status']=='candidate' and bool(x['edges']) for x in load('documents')['transfer'])},
     'Controlled cases | transfer has no connected candidates | different denominators')
save('extra-figures',analysis.plots)
data.update(analysis.plots)
with (OUT/'tables.csv').open('x',encoding='utf8',newline='') as f:
    writer=csv.writer(f)
    writer.writerow(['figure','metric','category','value','scope'])
    for name,d in data.items():
        for k,v in d['values'].items():writer.writerow([name,d['title'],k,v,d['subtitle']])
figures=''.join('<figure><img alt="'+escape(d['title'])+'" src="data:image/svg+xml;base64,'+
                base64.b64encode((OUT/(key+'.svg')).read_bytes()).decode()+'"></figure>' for key,d in data.items())
(OUT/'charts.html').write_text("""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>AEKOS / FR1</title>
<style>body{font:17px system-ui;background:#efefeb;color:#17354a;max-width:900px;margin:3em auto}figure{margin:14px 0}img{width:100%;height:auto}h1{letter-spacing:-1px}</style>
<h1>AEKOS · controlled architecture comparison</h1><p>FR1 / December 2026 · Exploratory measurements.
Read the report for sampling, failures, cost boundaries and limits on interpretation.</p>"""+figures+'</html>',encoding='utf8')

