"""OPPO/Realme/OnePlus OFP i OZIP — rozpoznawanie; deszyfrowanie przez bkerler/oppo_decrypt.

OFP jest szyfrowany AES z kluczami zależnymi od platformy — klucze nie są dołączane do
GSM Toolkit; ekstrakcja delegowana do zewnętrznego narzędzia.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

from gsm_toolkit.core.tools import TOOLS, run

OZIP_MAGIC = b"OPPOENCRYPT!"


def detect(path: str | Path) -> dict:
    p = Path(path)
    with open(p, "rb") as f:
        head = f.read(0x1000)
        size = f.seek(0, 2)
        f.seek(max(0, size - 0x200))
        tail = f.read()
    if head.startswith(OZIP_MAGIC):
        return {"typ": "OZIP", "szyfrowany": True}
    if head[:2] == b"PK" and zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            if any(n.endswith(".ofp") for n in z.namelist()):
                return {"typ": "ZIP z OFP", "szyfrowany": True}
        return {"typ": "ZIP", "szyfrowany": False}
    if p.suffix.lower() == ".ofp":
        platform = "MTK" if b"MMM" in tail or b"MTK" in head[:0x100] else "Qualcomm (prawdopodobnie)"
        return {"typ": "OFP", "platforma": platform, "szyfrowany": True}
    return {"typ": "", "szyfrowany": False}


def decrypt(path: str | Path, outdir: str | Path, platform: str = "qc", log=None) -> str:
    tool = TOOLS["oppo_decrypt"]
    cmd = tool.find()
    if not cmd:
        raise RuntimeError(f"Deszyfrowanie OFP wymaga {tool.description}: {tool.install_hint()}")
    script = "ofp_mtk_decrypt.py" if platform.lower().startswith("m") else "ofp_qc_decrypt.py"
    if not cmd[0].endswith(script):
        cmd = [str(Path(cmd[0]).with_name(script))]
    return run(["python3", *cmd, str(path), str(outdir)], timeout=None, on_line=log)
