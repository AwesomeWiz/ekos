"""Extract only the official XTDB standalone Java archive from the public OCI image."""
import hashlib, json, os, tarfile, io
from pathlib import Path
from urllib.request import Request, urlopen

repo = "xtdb/xtdb"
base = "https://ghcr.io/v2/"+repo+"/"
rev = "73ec0f016574b76601fdd07b0ddf5f8cb8657e08"
token = json.load(urlopen("https://ghcr.io/token?scope=repository:xtdb/xtdb:pull&service=ghcr.io"))["token"]

def get(path):
    req = Request(base+path, headers={"Authorization":"Bearer "+token,
        "Accept":"application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/octet-stream"})
    with urlopen(req,timeout=120) as r:
        data = r.read()
    if 'sha256:' in path and hashlib.sha256(data).hexdigest()!=path.split(':')[-1]:
        raise ValueError("OCI digest")
    return data

m = json.loads(get("manifests/2.2.1"))
if "manifests" in m:
    target = next(x for x in m["manifests"] if x["platform"]["architecture"]=="amd64")
    print(target["digest"])
    m = json.loads(get("manifests/"+target["digest"]))
config = json.loads(get("blobs/"+m["config"]["digest"]))
labels = config["config"]["Labels"]
print(labels["org.opencontainers.image.revision"])
if not rev.startswith(labels["org.opencontainers.image.revision"]):
    raise ValueError("image revision differs")
for step,layer in zip([h for h in config["history"] if not h.get("empty_layer")],m["layers"],strict=True):
    if "xtdb.jar" in step["created_by"] and "COPY" in step["created_by"]:
        print(layer,flush=True)
        with tarfile.open(fileobj=io.BytesIO(get("blobs/"+layer["digest"]))) as t:
            jar = t.extractfile("usr/local/lib/xtdb/xtdb.jar").read()
        print(hashlib.sha256(jar).hexdigest())
        with (Path(os.environ["GB_SCRATCH"])/"cbdeps"/"xtdb.jar").open("xb") as out:
            out.write(jar)
        break
else:
    raise ValueError("missing jar")
