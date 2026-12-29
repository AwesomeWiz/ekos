"""Read unmodified Graphiti edges before and after ingestion. No label-driven filtering."""
import datetime as dt
import time
from graphiti_core.search.search_filters import SearchFilters, DateFilter, edge_search_filter_query_constructor

async def inspect_edges(driver,day):
    def stamp(d):return dt.datetime(2026,1,d,tzinfo=dt.UTC)
    out=dict(observed_day=day,raw=[],queries=[])
    sql="""MATCH (n:Entity)-[e:RELATES_TO]->(m:Entity) WHERE e.group_id=$scope """
    projection=""" RETURN n.name AS subject, e.name AS relation, m.name AS object,
              e.fact AS fact, e.episodes AS episodes, toString(e.valid_at) AS starts,
              toString(e.invalid_at) AS ends, toString(e.created_at) AS created,
              toString(e.expired_at) AS expired ORDER BY fact"""
    rows=await driver.execute_query(sql+projection,params={'scope':'gb1'})
    out['raw']=[dict(r) for r in rows.records]
    for effective in (9,10,16):
        for trial in range(6):
            t=time.perf_counter_ns()
            v=stamp(effective)
            terms,args=edge_search_filter_query_constructor(SearchFilters(
                 valid_at=[[DateFilter(date=v,comparison_operator='<=')]],
                 invalid_at=[[DateFilter(date=v,comparison_operator='>')],[DateFilter(comparison_operator='IS NULL')]]))
            r=await driver.execute_query(sql+' AND '+' AND '.join(terms)+projection,params=dict(scope='gb1',**args))
            found=[dict(row) for row in r.records]
            out['queries'].append(dict(day=effective,trial=trial,ms=(time.perf_counter_ns()-t)/1e6,rows=found))
    return out
