"""File helpers: JSON persistence, safe file names, safe zip extraction, fingerprints, format sniffing."""
from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile

from fastapi import HTTPException

from .config import ANALYSABLE, MAX_ZIP_MEMBERS, STORE_ONLY

SAFE = re.compile(r"[^A-Za-z0-9 ._()\-+&]")


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def safe_name(name: str) -> str:
    return SAFE.sub("_", os.path.basename((name or "file").replace("\\", "/")) or "file")[:150]


def unique_path(fdir: str, name: str) -> str:
    """Safe, non-colliding file path inside fdir (folder parts of the name are dropped)."""
    name = safe_name(name)
    base, ext = os.path.splitext(name)
    cand, i = name, 2
    while os.path.exists(os.path.join(fdir, cand)):
        cand, i = f"{base} ({i}){ext}", i + 1
    return os.path.join(fdir, cand)


def sha1_file(path: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sniff_ok(path: str) -> bool:
    """The content must match the extension for formats we parse (stops renamed executables etc.)."""
    low = path.lower()
    with open(path, "rb") as f:
        head = f.read(8)
    if low.endswith(".pdf"):
        if not head.startswith(b"%PDF"):
            return False
        try:                                   # a PDF must actually open and have pages (damaged files are refused here)
            import fitz
            with fitz.open(path) as pdf:
                return len(pdf) > 0
        except Exception:
            return False
    if low.endswith((".xlsx", ".xlsm", ".docx", ".pptx", ".zip")):
        if not head.startswith(b"PK"):
            return False
        if not low.endswith((".xlsx", ".xlsm", ".zip")):
            return True                       # Word / PowerPoint files are stored only, never parsed
        try:
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
        except (zipfile.BadZipFile, OSError):
            return False
        if low.endswith((".xlsx", ".xlsm")):
            return "xl/workbook.xml" in names
        return True
    return True


def kind_of(name: str) -> str:
    low = name.lower()
    if low.endswith(ANALYSABLE):
        return "analysable"
    if low.endswith(".zip"):
        return "zip"
    if low.endswith(STORE_ONLY):
        return "store"
    return "reject"


def extract_zip(zpath: str, fdir: str, out: list, rejected: list, budget: list):
    """Extract a DPR package zip into fdir. Appends extracted file paths to out.

    Safe by construction: only the leaf name of each member is used (no path traversal), sizes are
    budgeted (zip bombs), declared sizes are verified while copying, password-protected and macOS
    resource members are skipped, nested zips are unpacked recursively.
    """
    try:
        zf = zipfile.ZipFile(zpath)
    except zipfile.BadZipFile:
        rejected.append({"name": os.path.basename(zpath), "reason": "not a valid zip file"})
        return
    with zf:
        members = [m for m in zf.infolist() if not m.is_dir()]
        if len(members) > MAX_ZIP_MEMBERS:
            raise HTTPException(400, f"{os.path.basename(zpath)} has more than {MAX_ZIP_MEMBERS} files")
        for m in members:
            leaf = m.filename.replace("\\", "/").rsplit("/", 1)[-1]
            if not leaf or leaf.startswith(".") or "__MACOSX" in m.filename:
                continue
            k = kind_of(leaf)
            if k == "reject":
                rejected.append({"name": leaf, "reason": "file type not accepted"})
                continue
            if m.flag_bits & 0x1:
                rejected.append({"name": leaf, "reason": "password protected inside the zip"})
                continue
            budget[0] -= m.file_size
            if budget[0] < 0:
                raise HTTPException(400, "The zip files are too large to unpack (over 4 GB)")
            dest = unique_path(fdir, leaf)
            written = 0
            with zf.open(m) as src, open(dest, "wb") as fo:
                while chunk := src.read(1 << 20):
                    written += len(chunk)
                    if written > m.file_size + (1 << 20):   # declared size was a lie
                        raise HTTPException(400, f"{leaf} in the zip is corrupt")
                    fo.write(chunk)
            if k == "zip":
                extract_zip(dest, fdir, out, rejected, budget)
                os.remove(dest)
            else:
                out.append(dest)
