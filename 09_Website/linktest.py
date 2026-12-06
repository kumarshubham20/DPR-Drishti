"""Tests every href/src in the built site: local files exist, #anchors exist, external URLs answer 200."""
import re, sys, httpx
from pathlib import Path
site = Path(sys.argv[1]); html = (site / "index.html").read_text(encoding="utf-8")
ids = set(re.findall(r'id="([^"]+)"', html)); bad = 0; n = 0
for kind, url in re.findall(r'(href|src)="([^"]+)"', html):
    n += 1
    if url.startswith("#"):
        ok = url[1:] in ids
    elif url.startswith("http"):
        try: ok = httpx.get(url, follow_redirects=True, timeout=20).status_code == 200
        except Exception: ok = False
    else:
        ok = (site / url).is_file()
    if not ok: bad += 1
    print("OK  " if ok else "FAIL", kind, url)
print(f"{n} links, {bad} failed")
