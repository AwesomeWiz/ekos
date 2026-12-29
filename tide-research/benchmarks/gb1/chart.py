"""Build a standalone view from the local stage CSV, without network assets."""
from pathlib import Path
import csv,json
with open('summary.csv') as f:
    rows=list(csv.DictReader(f))
data=[dict(arm=r['arm'],n=int(r['records']),**{k:float(r[k]) for k in ('warm_median','warm_p95','lifecycle','sparse','dense','cpu')}) for r in rows if r['records']!='32']
html="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>GB-1 · Controlled replay</title><style>
body{background:#f5f6fa;color:#162637;max-width:1000px;margin:4vh auto;padding:0 18px;font:16px/1.5 system-ui}
h1{font-size:clamp(24px,4vw,40px);letter-spacing:-.04em;margin:10px 0}
h2{margin:0;font-size:19px}small,p{color:#506077}small{font-weight:700;letter-spacing:.1em}
section{background:white;border:1px solid #dce2ed;border-radius:12px;padding:18px;margin:20px 0}
select{font:inherit;border:1px solid #a3afc2;padding:6px;border-radius:6px;background:white}
.row{display:grid;grid-template-columns:24% 50% 26%;align-items:center;min-height:32px}
.track{background:#edf0f7;height:12px;position:relative;border-radius:6px}
.dot{position:absolute;top:1px;width:10px;height:10px;border-radius:50%;transform:translateX(-50%)}
.value{text-align:right;font-variant-numeric:tabular-nums}.group{margin:1.5rem 0}
@media(max-width:670px){.row{grid-template-columns:36% 25% 39%;font-size:12px}section{padding:10px}}
</style><small>AEKOS / GB-1 · CONTROLLED FACTS</small><h1>Ownership replay across three sizes</h1>
<p>Each dot represents a new database. The range covers the observed trials. The horizontal axis is logarithmic and shared across sizes.</p>
<label>Measure <select id="metric"><option value="warm_median">Warm median</option><option value="warm_p95">Warm p95</option><option value="lifecycle">Lifecycle</option><option value="sparse">Sparse updates</option><option value="dense">Dense updates</option><option value="cpu">Process CPU</option></select></label>
<section id="plot" aria-live="polite"></section>
<p>Warm metrics use 65 eligible calls per trial. Lifecycle includes startup and verification. Statistics were collected after writes, so earlier update differences cannot be attributed to ANALYZE. Trials share synthetic cases and machine load varied.</p>
<a href="summary.csv">Stage data</a> · <a href="distributions.csv">Query distributions</a> · <a href="README.md">Methods and limits</a>
<script>
const data=DATASET, metric=document.querySelector('#metric');
function render(){
 const k=metric.value, vals=data.map(r=>Math.log10(r[k]));
 const a=Math.floor(Math.min(...vals)),b=Math.ceil(Math.max(...vals)),pos=x=>100*(Math.log10(x)-a)/(b-a);
 let s='<div class="row"><b>Arm</b><div style="display:flex;justify-content:space-between"><span>'+10**a+'</span><span>'+10**b+'</span></div><b class="value">Range (ms)</b></div>';
 for(const n of [1000,10000,100000]){
   s+='<div class="group"><h2>'+n.toLocaleString('en-US')+' initial records</h2>';
   for(const [arm,name,c] of [['graph','Graphiti + Cypher','#3762b4'],['tide','TIDE default','#a55220'],['stats','TIDE + ANALYZE','#047463']]){
     const v=data.filter(r=>r.arm===arm&&r.n===n).map(r=>r[k]);
     s+='<div class="row"><span>'+name+'</span><div class="track">'+v.map(x=>'<i class="dot" title="'+x+' ms" style="background:'+c+';left:'+pos(x)+'%"></i>').join('')+'</div><span class="value">'+Math.min(...v).toFixed(2)+' – '+Math.max(...v).toFixed(2)+'</span></div>';
   }
   s+='</div>';
 }
 document.querySelector('#plot').innerHTML=s;
}
metric.onchange=render;render()</script></html>"""
Path('results.html').write_bytes(html.replace('DATASET',json.dumps(data)).encode())
