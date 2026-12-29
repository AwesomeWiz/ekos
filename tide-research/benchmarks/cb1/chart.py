"""Standalone trial explorer. No external scripts or network requests."""
import csv
import json
import sys
from pathlib import Path

root=Path(__file__).resolve().parent
with (root/"trials.csv").open() as f:
    cells=list(csv.DictReader(f))
assert len(cells)==54
html="""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CB-1 · Structured history</title>
<style>
body{margin:4vw auto;padding:0 4%;max-width:980px;background:#f6f5ef;color:#1d3534;font:16px/1.5 system-ui}
h1{line-height:1.05;font-size:clamp(32px,5vw,58px);letter-spacing:-.045em;margin:20px 0}
header{letter-spacing:.15em;font-weight:700;font-size:13px;border-top:4px solid;padding-top:12px}
select{font:inherit;border:1px solid #82938e;padding:.45em;color:inherit;background:white}
section{padding:4%;background:white;border-radius:12px;margin:24px 0}
.row{display:grid;grid-template-columns:26% auto 20%;align-items:center;min-height:60px;border-bottom:1px solid #ebeeec}
.bar{height:10px;background:#eef3f0;position:relative;margin:0 10px}
i,b{position:absolute;display:block;background:#17796f;height:100%}
i{background:#769991;height:4px;top:3px}
b{height:14px;width:14px;top:-2px;border-radius:50%;margin-left:-7px}
output{text-align:right;font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse;text-align:right}td,th{padding:.4em}td:first-child,th:first-child{text-align:left}
small{display:block;color:#506a64}a{color:#106256}
@media(max-width:580px){body{font-size:13px}.row{grid-template-columns:30% auto 25%}}
</style>
<header>AEKOS &nbsp; / &nbsp; CB-1 &nbsp; / &nbsp; CONTROLLED REPLAY</header>
<h1>What changes with fanout?</h1>
<p>Same temporal history, six execution paths and three independent stores per scale. Compare complete response time with the cost of building and maintaining each store.</p>
<label>Initial rows <select id="scale"><option>100000</option><option>10000</option><option>1000</option></select></label>
<label>Metric <select id="metric"></select></label>
<section aria-live="polite"><strong id="caption"></strong>
<p><small>Logarithmic scale from the smallest to the largest trial. Dots show the median and lines span all three trials. See the exact values below.</small></p>
<div id="plot"></div><p id="detail"></p></section>
<table><thead><tr><th>Path</th><th>Trial 1</th><th>Trial 2</th><th>Trial 3</th></tr></thead><tbody id="values"></tbody></table>
<p>Each trial measures 64 warm selective and eight warm fanout requests. P99 is the largest warm observation. Timings include complete proof output. The database adapters differ in durability, runtime, governance work and object conversion. The Neo4j arm uses supplied history with Graphiti date filters. No model calls.</p>
<p><a href="trials.csv">Download trials</a> · <a href="METHOD.md">Method</a> · <a href="README.md">Findings</a></p>
<script>
const data=DATA, labels=['A · Default TIDE','B · TIDE + stats','C · Direct SQLite','D · XTDB','E · DuckDB','F · Neo4j'];
const metrics={fan_p50:'Fanout P50 (ms)',select_p50:'Selective P50 (ms)',warm_p50:'Warm P50 (ms)',warm_p95:'Warm P95 (ms)',warm_p99:'Warm P99 (ms)',first_ms:'First point (ms)',warm_qps:'Queries per second',load_ms:'Bulk load (ms)',sparse_ms:'Sparse update (ms)',dense_ms:'Dense update (ms)',life_s:'Lifecycle (s)',cpu_s:'Process CPU (s)',peak_MiB:'Peak working set (MiB)',disk_MiB:'Closed storage (MiB)'};
const el=id=>document.getElementById(id);
for(const [key,label] of Object.entries(metrics))el('metric').add(new Option(label,key));
function draw(){
 const key=el('metric').value,n=el('scale').value, rows=data.filter(x=>x.n===n);
 const logs=rows.map(r=>Math.log(+r[key])),low=Math.min(...logs),span=Math.max(...logs)-low;
 const pos=v=>100*(Math.log(v)-low)/(span||1);
 el('caption').textContent=metrics[key]+' · '+(key==='warm_qps'?'higher is faster':'lower is smaller');
 el('plot').replaceChildren(); el('values').replaceChildren();
 for(const label of labels){
   const v=rows.filter(r=>r.arm===label[0]).map(r=>+r[key]),[lo,m,hi]=v.slice().sort((a,b)=>a-b);
   const row=document.createElement('div');row.className='row';
   row.innerHTML='<span>'+label+'</span><div class="bar"><i style="left:'+pos(lo)+'%;width:'+(pos(hi)-pos(lo))+'%"></i><b style="left:'+pos(m)+'%"></b></div><output>'+m.toFixed(2)+'</output>';
   el('plot').appendChild(row);
   const tr=el('values').insertRow();
   [label,...v.map(x=>x.toFixed(2))].forEach(x=>tr.insertCell().textContent=x);
 }
 el('detail').textContent='At this scale each fanout response carries '+(+n/100)+' proof records, including alternative witnesses.';
}
el('scale').onchange=el('metric').onchange=draw;draw();
</script></html>
""".replace("=DATA,", "="+json.dumps(cells,separators=(",",":"))+",")
p=root/"explore.html"
if "--create" in sys.argv:
    with p.open("xb") as fp:
        fp.write(html.encode())
assert p.read_bytes()==html.encode()
