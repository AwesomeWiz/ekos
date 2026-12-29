"""In-process official XTDB. Only synthetic identifiers from workload.py."""
from pathlib import Path
import os, hashlib
import jpype as j

J = j.JClass


class XT:
    def __init__(self, path):
        jar = Path(os.environ["GB_SCRATCH"])/"cbdeps"/"xtdb.jar"
        with jar.open("rb") as fp:
            assert hashlib.file_digest(fp,"sha256").hexdigest()=="cd07ac2523918510196a3881a32b2b7cc84b5c2be1b47a15836432dfcded28ab"
        j.startJVM(str(next(Path(os.environ["NEO_CACHE"]).glob("runtime/zulu25*/bin/server/jvm.dll"))),
                   "-Xmx768m","-XX:MaxDirectMemorySize=384m","-XX:ActiveProcessorCount=2",
                   "--add-opens=java.base/java.nio=ALL-UNNAMED","--enable-native-access=ALL-UNNAMED",
                   "-Dio.netty.tryReflectionSetAccessible=true","--sun-misc-unsafe-memory-access=allow",
                   classpath=[str(jar)],convertStrings=True)
        cl = J("clojure.java.api.Clojure")
        self.ev = lambda s: cl.var("clojure.core","eval").invoke(cl.var("clojure.core","read-string").invoke(s))
        self.ev("(require 'xtdb.node 'xtdb.api)")
        cfg = path.parent/"config.yaml"
        cfg.write_text(f'log: !Local\n  path: "{path.as_posix()}/log"\nstorage: !Local\n  path: "{path.as_posix()}/buffers"\n')
        self.node = cl.var("xtdb.node","start-node").invoke(J("java.io.File")(str(cfg)))
        self.query = cl.var("xtdb.api","q")
        self.tx = self.ev("""(fn [node epoch closing incoming]
          (let [tm (fn [x] (java.time.Instant/parse (format "2026-01-%02dT00:00:00Z" (Long/parseLong x))))
                rows (mapv (fn [line] (let [[id rev svc person start end res] (.split line "[|]")]
                        [id rev svc person (tm start) (when (seq end) (tm end)) res])) incoming)
                ops (cond-> [[:sql "INSERT INTO ticks (_id) VALUES (?)" [epoch]]]
                      (seq closing) (conj (into [:sql "DELETE FROM facts FOR ALL VALID_TIME WHERE _id = ?"] (map vector closing)))
                      true (conj (into [:sql "INSERT INTO facts (_id, rev, svc, person, _valid_from, _valid_to, res) VALUES (?, ?, ?, ?, ?, ?, ?)"] rows)))]
             (str (:system-time (xtdb.api/execute-tx node ops)))))""")
        self.times = {}

    def update(self,epoch,close,rows):
        strings = lambda vals: J("java.util.Arrays").asList(j.JArray(j.JString)(vals))
        lines = ["|".join([v.fid,str(v.rev),v.service,v.owner,str(v.start),str(v.end or ""),v.resource]) for v in rows]
        t = self.tx.invoke(self.node,str(epoch),strings([k.split(":")[0] for k in close]),strings(lines))
        if not t:
            raise ValueError("missing system time")
        self.times[epoch] = t

    def sql(self,sql):
        return self.query.invoke(self.node,sql)

    def verify(self):
        from datetime import datetime
        records=self.sql("SELECT _id, _system_from FROM ticks FOR ALL VALID_TIME")
        got={int(str(r.get(self.ev(":xt/id")))):str(r.get(self.ev(":xt/system-from")).toInstant()) for r in records}
        assert got==self.times and len(got)==8
        times=[datetime.fromisoformat(got[i]) for i in range(1,9)]
        assert all(x<y for x,y in zip(times,times[1:]))
        self.fields=[self.ev(k) for k in (":person",":xt/id",":rev",":res",":rev")]
        return self.times

    def read(self,q,service):
        import __main__ as bench
        import re
        assert re.fullmatch("[A-Za-z0-9_-]+",service)
        t=bench.clock()
        rows=self.sql(f"""SELECT _id,rev,person,res FROM facts
          FOR SYSTEM_TIME AS OF TIMESTAMP '{self.times[q.epoch]}'
          FOR VALID_TIME AS OF DATE '2026-01-{q.day:02}' WHERE svc='{service}'""")
        bench.mark("sql",t)
        return bench.check([[r.get(k) for k in self.fields] for r in rows],q)

    def close(self):
        self.node.close()
        J("clojure.java.api.Clojure").var("clojure.core","shutdown-agents").invoke()
