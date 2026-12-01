"""The API image has the base dependencies only: parsing libraries (Pillow, pdfplumber, python-docx,
python-pptx, openpyxl, Tesseract) live in the worker image. Everything the API runs must work
without them (0.7.2: a PNG upload failed with 500 because the upload check imported Pillow)."""

import base64
import json
import subprocess
import sys
import textwrap
from pathlib import Path

from tests import samples

WORKER_ONLY = ["PIL", "pytesseract", "pdfplumber", "pdfminer", "pypdfium2", "docx", "pptx", "openpyxl", "defusedxml"]


def test_the_api_runs_without_the_worker_libraries(tmp_path):
    files = {"a.png": samples.png(), "a.jpg": samples.jpg(), "a.pdf": samples.native_pdf(), "a.docx": samples.docx(),
             "a.pptx": samples.pptx(), "a.xlsx": samples.xlsx(), "a.md": b"# Title", "a.csv": b"a,b\n1,2",
             "a.json": b'{"a": 1}', "a.yaml": b"a: 1"}
    (tmp_path / "files.json").write_text(json.dumps({k: base64.b64encode(v).decode() for k, v in files.items()}))
    code = textwrap.dedent(f"""
        import importlib.abc, sys
        class Block(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path, target=None):
                if name.split(".")[0] in {WORKER_ONLY!r}:
                    raise ModuleNotFoundError(f"{{name}} is not in the API image")
        sys.meta_path.insert(0, Block())
        for m in [m for m in list(sys.modules) if m.split(".")[0] in {WORKER_ONLY!r}]:
            del sys.modules[m]
        import app.main  # every route module
        from app.services.uploads import check_upload
        import base64, json
        for name, data in json.load(open({str(tmp_path / "files.json")!r})).items():
            check_upload(name, base64.b64decode(data))
        from app.ingestion.htmltext import to_markdown  # links
        from app.ingestion.text import fenced_lines     # exports
        print("ok")
    """)
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent.parent, capture_output=True, text=True,
                       env={"MENTIS_ENV": "development", "PATH": "/usr/bin:/bin"})
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stderr[-2000:]
