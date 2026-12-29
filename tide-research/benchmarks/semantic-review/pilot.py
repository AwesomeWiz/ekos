"""Load only Alen's pinned single-account UTF-8 module in a disposable directory."""
from pathlib import Path
from contextlib import contextmanager
import subprocess,tempfile,io,zipfile,sys
import tide
REV="e3b48ea45a6c49ddb05e799682ae53a3cf31f4ba"
@contextmanager
def pilot():
    with tempfile.TemporaryDirectory() as tmp:
        blob=subprocess.check_output(["git","archive","--format=zip",REV,"tide/document_pilot"],
            cwd=Path(__file__).resolve().parents[2])
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            for name in archive.namelist():
                if name.startswith("tide/document_pilot/") and name.endswith(".py"):
                    archive.extract(name,tmp)
        tide.__path__.insert(0,str(Path(tmp)/"tide"))
        try:
            import tide.document_pilot as dp
            assert Path(dp.__file__).is_relative_to(tmp)
            def physical(raw):
                request=dp.ExtractionInput(raw,"text/plain; charset=utf-8","utf8-text","1")
                result=dp.run_extraction(dp.Utf8TextExtractor(),request)
                normal=dp.normalize_extraction(result)
                dp.validate_normalized_extraction(normal)
                return normal
            yield physical
        finally:tide.__path__.pop(0)
if __name__=="__main__":
    with pilot() as read:
        d=read(b"Example")
        print(d.result.pages[0].text,d.result.input_digest)
