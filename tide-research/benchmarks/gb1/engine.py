"""Only freshly allocated Neo4j homes. Bolt optional, authenticated loopback only."""
import os, secrets, tempfile, time
from pathlib import Path
from contextlib import contextmanager
import jpype as j

J=j.JClass

def jvm():
    root=Path(os.environ["NEO_CACHE"])
    libs=root/'dbmss/neo4j-enterprise-2026.11.0/lib'
    if not j.isJVMStarted():
        j.startJVM(str(next(root.glob('runtime/zulu25*/bin/server/jvm.dll'))),'-Xmx1024m',
            '--add-opens=java.base/java.nio=ALL-UNNAMED','--enable-native-access=ALL-UNNAMED',
            classpath=[str(libs/'*')],convertStrings=True)

@contextmanager
def database(path, bolt=False):
    assert not path.exists()
    jvm()
    config=J('org.neo4j.configuration.GraphDatabaseSettings')
    builder=J('org.neo4j.dbms.api.DatabaseManagementServiceBuilder')(J('java.io.File')(str(path)).toPath())
    builder.setConfig(config.pagecache_memory,j.JLong(96<<20))
    if bolt:
        bc=J('org.neo4j.configuration.connectors.BoltConnector')
        addr=J('org.neo4j.configuration.helpers.SocketAddress')
        builder.setConfig(config.auth_enabled,j.JBoolean(True))
        builder.setConfig(bc.enabled,j.JBoolean(True))
        builder.setConfig(bc.listen_address,addr('127.0.0.1',0))
    manager=builder.build()
    try:
        db=manager.database('neo4j')
        if not bolt:
            yield db
        else:
            pw=secrets.token_hex(24)
            query(manager.database('system'),"ALTER USER neo4j SET PASSWORD $p CHANGE NOT REQUIRED",p=pw)
            reg=J('org.neo4j.configuration.connectors.ConnectorPortRegister')
            port=db.getDependencyResolver().resolveDependency(reg.class_).getLocalAddress(J('org.neo4j.configuration.connectors.ConnectorType').BOLT).getPort()
            yield 'bolt://127.0.0.1:'+str(port),pw
    finally:
        manager.shutdown()

def query(db,sql,**params):
    tx=db.beginTx()
    try:
        result=tx.execute(sql,J('java.util.HashMap')(params))
        rows=[]
        while result.hasNext():
            rows.append(dict(result.next()))
        result.close()
        tx.commit()
        return rows
    finally:
        tx.close()

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir='.') as tmp, database(Path(tmp)/'graph',True) as (url,pw):
        from neo4j import GraphDatabase
        with GraphDatabase.driver(url,auth=('neo4j',pw)) as d:
            print(d.execute_query('RETURN 1 AS check').records)
