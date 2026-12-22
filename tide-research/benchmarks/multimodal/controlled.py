"""Record deterministic fixture validation and the frozen synthetic expectations."""

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from model_runtime.contracts import Budget, Control, Failure, ModelId
from multimodal_intelligence.evidence import decode, digest
from multimodal_intelligence.visual import FixtureVision, candidate_graph, extract, parse_observation
from .corpus import CASES, expected, render, view
from .qualify import scores


def run():
    manifest=[]
    rows=[]
    for case in CASES:
        png,_,dimensions=render(case)
        truth=expected(case)
        manifest.append({'case':asdict(case),'image_sha256':sha256(png).hexdigest(), 'dimensions':dimensions,
                         'expectation_sha256':digest(truth),'expectation':truth})
        ref,raw=view('synthetic-bench',case.name,'image',['page',1,'image',0],
                     {'format':'png','pixel_width':dimensions[0],'pixel_height':dimensions[1]},blob=png)
        start=perf_counter_ns()
        record=decode(ref,raw)
        # Expected output is a simulated provider response. Scores measure only
        # transport-independent validation and preservation of fixture labels.
        provider=FixtureVision(ModelId('fixture','expected-observation','v1'),json.dumps(truth))
        result=extract(record,provider,Control(Budget(timeout_ms=3000)),lambda:True)
        if isinstance(result,Failure):
            rows.append({'case':case.name,'failure':result.code})
            continue
        graph=candidate_graph(record,result,lambda:True)
        observed=parse_observation(result.data.decode('ascii'))
        rows.append({'case':case.name,'split':case.split,'mode':'simulated_model_response',
                     'fixture_processing_ns':perf_counter_ns()-start,'image_bytes':len(png),
                     'nodes':len(graph.nodes),'directed_edges':len(graph.edges),'ambiguous_connectors':graph.ambiguous,
                     'scores':scores(case,observed),'status':result.validation})
    frozen={'version':'multimodal-synthetic-v1','provenance':'Original procedural bitmap graphics and typed controlled extraction records',
            'live_qualification':'NOT RUN','cases':manifest}
    report={'status':'controlled_fixture_only','cases':rows,'case_count':len(rows),
            'passed':sum('failure' not in row for row in rows),'failures':sum('failure' in row for row in rows),
            'held_out_expectations_sha256':digest([row for row in manifest if row['case']['split']=='held_out']),
            'runtime_metrics':{'native_vision':'NOT RUN','remote_text':'NOT RUN','ocr':'NOT RUN','gpu':None,'network':None},
            'limitations':['Simulated response equals predeclared fixture expectation. Accuracy of actual extraction or models is unmeasured.',
                           'Fixture processing time excludes all model inference and networking.']}
    return frozen,report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    manifest,report=run()
    for path,value in ((args.manifest,manifest),(args.output,report)):
        with path.open('x',encoding='utf-8') as handle:
            json.dump(value,handle,indent=2,sort_keys=True)
            handle.write('\n')


if __name__=='__main__':
    main()
