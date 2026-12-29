from pathlib import Path
from difflib import unified_diff
import zipfile
changes=[]
with zipfile.ZipFile("copy.zip") as z:
    for name in ("tide-research/intelligence/knowledge_plan.py","tide-research/integration-tests/test_remaining.py"):
        path=Path("app")/name
        original=z.read(name).decode() if name in z.namelist() else ""
        if original:
            old=r'    if TEMPORAL.search(q) or re.search(r"\b(before|after|since|previously|yesterday|at time)\b", q):'
            new=r'''    if TEMPORAL.search(q) or re.search(r"\b(before|since|previously|yesterday|at time)\b", q):
        return build(Op.TEMPORAL)
    # A bounded remainder question needs a balance operator we do not support.
    # Never drop a qualifier and answer using current values.
    if re.fullmatch(r"how many (?:[a-z]+ )?(?:tickets|requests|items|cases) remain "
                    r"(?:open )?after (?:the )?(?:closures|cancellations|removals|deductions)", q):
        return build(Op.STOP)
    if re.search(r"\bafter\b", q):'''
            assert original.count(old)==1
            path.write_bytes(original.replace(old,new).encode())
        changes.extend(unified_diff(original.splitlines(True),path.read_text().splitlines(True),
                                    "a/"+name if original else "/dev/null","b/"+name))
Path("compiler.patch").write_bytes("".join(changes).encode())
