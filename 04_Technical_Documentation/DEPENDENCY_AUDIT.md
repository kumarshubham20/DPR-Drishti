# DPR Drishti 3.2 – Dependency vulnerability scan

Date: 6 December 2026 · Tool: **pip-audit 2.10.1** (PyPA), installed from PyPI into its own isolated virtual environment.
It checks against the PyPI / OSV advisory databases. Severities come from the GitHub Security Advisory linked to each finding, looked up through the public OSV API (api.osv.dev).

## Summary

| Scope | Packages | Advisories | Affecting DPR Drishti at runtime |
|---|---:|---:|---|
| **A.** DPR Drishti environment: app runtime, optional OCR extras and test tools, at the exact versions used in testing | 49 | **1** (pytest, tests only) | **None** |
| **B.** The whole global Python on the development PC (156 packages, shared with unrelated tools) | 156 | 86 in 12 packages | **None.** None of these packages is imported by DPR Drishti (checked by scanning every `import` in `backend/` and `tests/`). |

**Runtime result.** No known vulnerability was found in any package DPR Drishti runs on: FastAPI 0.142.4, Starlette 1.7.0, Uvicorn 0.54.0, python-multipart 0.0.32, Pydantic 2.13.5, PyMuPDF 2.2, openpyxl 3.1.5, and their dependencies. The same holds for the optional OCR stack: RapidOCR 1.4.4, ONNX Runtime 1.32.0, OpenCV 5.1.0.95, NumPy 2.4.6, Pillow 13.0.0, Shapely 2.2.0, pyclipper 1.4.0, PyYAML 6.0.4.

## Findings and remediation

| Package | Severity | Where | Remediation | Done? |
|---|---|---|---|---|
| pytest 8.4.2 (CVE-2025-71176) | Moderate | Test tool only; never shipped or run in production. The flaw concerns `/tmp/pytest-of-{user}` directories on **UNIX** and does not apply on Windows. | Upgrade to pytest ≥ 9.0.3. | **Yes**, in the isolated DPR Drishti environment: all 125 tests pass on pytest 9.0.3. The global Python on the PC still has 8.4.2 (your choice whether to upgrade it). |
| setuptools 65.5.0 (5 advisories, up to High) | – | Build tool bundled with a new virtual environment; not imported by the app | Upgraded to ≥ 84.1.0 inside the DPR Drishti environment | **Yes**: the re-scan shows 0 setuptools advisories |
| aiohttp, autobahn, ecdsa, filelock, mcp, pyasn1, python-jose, soupsieve, twisted, urllib3, wcmatch (global Python) | Low to **Critical** (python-jose) | Installed for other tools on this PC; **not used by DPR Drishti** | Upgrade them in your own environment to the "Fixed in" versions below, or remove them if unused. **They were not changed here** because they belong to other software (including another running application) and an upgrade could break it. python-jose and ecdsa have no fixed release: remove them, or replace them where they are used. | No (out of scope; your decision) |

**How to deploy safely.** Install DPR Drishti in its own virtual environment from `requirements-lock.txt`, plus `requirements-ocr.txt` if you need OCR. That environment then contains only the scanned, clean packages and nothing from scope B.

To re-run the scan:
```
python -m venv audit-env
audit-env\Scripts\python -m pip install pip-audit
audit-env\Scripts\pip-audit -r requirements-lock.txt -r requirements-ocr.txt
```

Result of that exact command on 6 Dec 2026, which resolves the full dependency tree of both files: **"No known vulnerabilities found"**.

## Full advisory list

### A. DPR Drishti environment (app + OCR extras + test tools) - 49 packages scanned, 1 advisories

| Package | Version | CVE / ID | GHSA | Severity (GitHub advisory) | Fixed in | Role in DPR Drishti | Summary |
|---|---|---|---|---|---|---|---|
| pytest | 8.4.2 | CVE-2025-71176 | GHSA-6w46-j5rx-g56g | MODERATE | 9.0.3 | tests only | pytest through 9.0.2 on UNIX relies on directories with the `/tmp/pytest-of-{user}` name pattern, which allows |

### B. Global Python on this PC (156 packages, shared with other tools) - 156 packages scanned, 86 advisories

| Package | Version | CVE / ID | GHSA | Severity (GitHub advisory) | Fixed in | Role in DPR Drishti | Summary |
|---|---|---|---|---|---|---|---|
| aiohttp | 3.14.3 | CVE-2026-111064 | GHSA-5wr8-gcqf-gqf3 | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, keepalive tim |
| aiohttp | 3.14.3 | CVE-2026-111063 | GHSA-494j-54xm-rwp3 | MODERATE | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, the Secure at |
| aiohttp | 3.14.3 | CVE-2026-111066 | GHSA-9xw5-w5jj-pvcg | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. From 2.0.0 until 3.14.4, multi |
| aiohttp | 3.14.3 | CVE-2026-111748 | GHSA-f9xw-jh8m-3mwq | MODERATE | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, an attacker c |
| aiohttp | 3.14.3 | CVE-2026-111749 | GHSA-gx76-c99x-2c96 | LOW | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, Host-Only sco |
| aiohttp | 3.14.3 | CVE-2026-111065 | GHSA-6cjc-53gc-5rqm | MODERATE | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, Max-Age proce |
| aiohttp | 3.14.3 | CVE-2026-111750 | GHSA-pqxq-w44r-73xw | MODERATE | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, the pure Pyth |
| aiohttp | 3.14.3 | CVE-2026-123817 | GHSA-2g87-pp6c-29x5 | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, the WebSocket |
| aiohttp | 3.14.3 | CVE-2026-128127 | GHSA-24c4-3p7v-29cm | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, BodyPartReade |
| aiohttp | 3.14.3 | CVE-2026-128126 | GHSA-xgw8-8ccx-rmqh | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, Request.post( |
| aiohttp | 3.14.3 | CVE-2026-128124 | GHSA-jm3w-gw2p-xjfj | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, Application.a |
| aiohttp | 3.14.3 | CVE-2026-128128 | GHSA-3rp8-rxj8-mvjw | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, the C WebSock |
| aiohttp | 3.14.3 | CVE-2026-128125 | GHSA-5pv8-vvhc-h7jv | MODERATE | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, Set-Cookie pa |
| aiohttp | 3.14.3 | CVE-2026-128130 | GHSA-28qf-cpwq-vmc2 | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, when the pipe |
| aiohttp | 3.14.3 | CVE-2026-128132 | GHSA-5rmc-48h2-hvcm | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, the WebSocket |
| aiohttp | 3.14.3 | CVE-2026-128129 | GHSA-pw86-h8fm-j323 | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, aiohttp buffe |
| aiohttp | 3.14.3 | CVE-2026-128131 | GHSA-h4cc-hm5h-fmm9 | HIGH | 3.14.4 | not used by DPR Drishti | AIOHTTP is an asynchronous HTTP client/server framework for asyncio and Python. Prior to 3.14.4, aiohttp decom |
| autobahn | 19.11.2 | CVE-2020-35678 | GHSA-gwp7-vqr5-h33h | MODERATE | 20.12.3 | not used by DPR Drishti | Autobahn/Python before 20.12.3 allows redirect header injection. |
| autobahn | 19.11.2 | CVE-2026-77528 | GHSA-hxp9-w8x3-p566 | MODERATE | 26.7.1 | not used by DPR Drishti | ### Summary Autobahn Python enforces `maxMessagePayloadSize` against the compressed WebSocket frame length bef |
| ecdsa | 0.19.2 | CVE-2024-23342 | GHSA-wj6h-64fc-37mp | HIGH | no fix released | not used by DPR Drishti | python-ecdsa has been found to be subject to a Minerva timing attack on the P-256 curve. Using the `ecdsa.Sign |
| filelock | 3.32.3 | CVE-2026-112940 | GHSA-v4x8-3wr5-3wq8 | HIGH | 4.2.1 | not used by DPR Drishti | `ReadWriteLock` and `AsyncReadWriteLock` (the SQLite-backed reader/writer lock) hand SQLite a name they do not |
| filelock | 3.32.3 | CVE-2026-112913 | GHSA-9vhv-jxww-xfm5 | LOW | 4.2.1 | not used by DPR Drishti | On Windows, `ReadWriteLock` and `AsyncReadWriteLock` (the SQLite-backed reader/writer lock) connect SQLite to  |
| filelock | 3.32.3 | CVE-2026-112907 | GHSA-567q-5qvw-pf92 | LOW | 4.2.1 | not used by DPR Drishti | On Windows the soft locks (`SoftFileLock`, `MarkerSoftFileLock`, `SoftFileLease`, their async forms, and a `Fi |
| filelock | 3.32.3 | CVE-2026-112938 | GHSA-m462-7rxw-wvpg | MODERATE | 4.2.1 | not used by DPR Drishti | `StrictSoftFileLock` and `AsyncStrictSoftFileLock` check `<path>.filelock` (the coordination directory that ho |
| filelock | 3.32.3 | CVE-2026-112936 | GHSA-j8f7-rjxc-mr56 | MODERATE | 4.0.9 | not used by DPR Drishti | ### Summary  `ReadWriteLock` and `AsyncReadWriteLock` resolve the lock path with `pathlib.Path.resolve()` and  |
| filelock | 3.32.3 | CVE-2026-112910 | GHSA-8mx5-7m5m-r77g | MODERATE | 4.2.1 | not used by DPR Drishti | filelock on Windows ignores the `mode` argument. `FileLock(path, mode=0o600)` creates the same file as `FileLo |
| filelock | 3.32.3 | CVE-2026-112909 | GHSA-69hj-f68j-2879 | MODERATE | 4.2.1 | not used by DPR Drishti | `UnixFileLock`, the backend of `FileLock` and `AsyncFileLock` on Unix, empties whatever regular file it finds  |
| filelock | 3.32.3 | CVE-2026-112911 | GHSA-9c4x-gm8v-wgc4 | MODERATE | 4.2.1 | not used by DPR Drishti | `StrictSoftFileLock`, `AsyncStrictSoftFileLock`, `SoftReadWriteLock` and `AsyncSoftReadWriteLock` keep their w |
| filelock | 3.32.3 | CVE-2026-112939 | GHSA-rfpc-qcw5-3pc4 | MODERATE | 4.2.1 | not used by DPR Drishti | `SoftFileLock`, `MarkerSoftFileLock`, `SoftFileLease`, their async variants and a `FileLock` that has fallen b |
| filelock | 3.32.3 | CVE-2026-112915 | GHSA-cwqr-hh33-gh44 | MODERATE | 4.2.1 | not used by DPR Drishti | `ReadWriteLock` and `AsyncReadWriteLock` (the SQLite-backed reader/writer lock) run `PRAGMA journal_mode=MEMOR |
| filelock | 3.32.3 | CVE-2026-112935 | GHSA-fq56-3cx3-fjxp | MODERATE | 4.2.1 | not used by DPR Drishti | The stale-lock break shared by `SoftFileLock`, `MarkerSoftFileLock` and `SoftFileLease` (and their async varia |
| filelock | 3.32.3 | CVE-2026-112908 | GHSA-6627-m3xw-93mp | MODERATE | 4.2.1 | not used by DPR Drishti | `StrictSoftFileLock` and `AsyncStrictSoftFileLock` apply the caller's `mode` to the sentinel (the lock file at |
| filelock | 3.32.3 | CVE-2026-144352 | GHSA-v72p-9mx4-gh3c | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  Two `ReadWriteLock` callers can both acquire a write lock if the shared SQLite database advertises  |
| filelock | 3.32.3 | CVE-2026-144336 | GHSA-qg3h-xpfc-449f | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  If another local account can create or modify a SQLite lock database, loading its schema can consum |
| filelock | 3.32.3 | CVE-2026-144404 | GHSA-qhq2-c99f-cqjv | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On Windows, a process with read access to strict-lock claims can cause `StrictSoftFileLock.release( |
| filelock | 3.32.3 | CVE-2026-144391 | GHSA-q5j8-xrw5-8mhf | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On POSIX, a new `StrictSoftFileLock` sentinel can inherit group or other write permission. An accou |
| filelock | 3.32.3 | CVE-2026-144393 | GHSA-jw9g-h6rh-jp8v | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On POSIX, `SoftReadWriteLock` can accept a protocol directory whose owner it trusts but whose permi |
| filelock | 3.32.3 | CVE-2026-144386 | GHSA-x3f4-g3q6-f985 | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  A `SoftReadWriteLock` heartbeat can overwrite the beginning of an unrelated file with holder-record |
| filelock | 3.32.3 | CVE-2026-144385 | GHSA-vggp-mrgc-7g8j | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  Two `ReadWriteLock` callers can both enter write critical sections if another account can modify th |
| filelock | 3.32.3 | CVE-2026-144333 | GHSA-f65c-c2qh-wf3m | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  If another local account can write to a `StrictSoftFileLock` claims directory, a crowded directory  |
| filelock | 3.32.3 | CVE-2026-144382 | GHSA-7mx6-8qvh-pvc4 | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  A Linux user namespace can report the same overflow UID for unrelated host accounts. When the names |
| filelock | 3.32.3 | CVE-2026-144335 | GHSA-cx2x-xp53-fq3w | MODERATE | 4.3.0 | not used by DPR Drishti | ## Impact  On POSIX, an `AsyncReadWriteLock` constructor failure could prevent a forked child from resetting u |
| filelock | 3.32.3 | CVE-2026-144342 | GHSA-jcqr-c9r9-vgjh | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On Windows, a local account with read access to a shared strict-lock claims directory can delay a l |
| filelock | 3.32.3 | CVE-2026-144395 | GHSA-22wc-j8c9-7gxg | MODERATE | 4.3.0 | not used by DPR Drishti | ## Impact  On POSIX, another account with rename access in a shared, non-sticky lock directory can redirect a  |
| filelock | 3.32.3 | CVE-2026-144403 | GHSA-6w8w-m5rc-xhvp | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On POSIX, a `StrictSoftFileLock` holder and a soft-lock client using the same path could both enter |
| filelock | 3.32.3 | CVE-2026-144353 | GHSA-hjx8-83j4-9x3q | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  A `ReadWriteLock` database can retain an untrusted SQLite journal after its directory changes from  |
| filelock | 3.32.3 | CVE-2026-144394 | GHSA-fff3-xpx8-wvvv | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On Linux, two processes can both hold a `SoftReadWriteLock` write lock after its protocol directory |
| filelock | 3.32.3 | CVE-2026-144340 | GHSA-c7vg-7rqj-fjhq | MODERATE | 4.3.0 | not used by DPR Drishti | ## Impact  Concurrent `AsyncSoftReadWriteLock` waits could occupy every worker in the default executor and del |
| filelock | 3.32.3 | CVE-2026-144387 | GHSA-j77v-qg7h-37qr | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  An account with write access to a `SoftReadWriteLock` generation directory can keep an acquisition  |
| filelock | 3.32.3 | CVE-2026-144405 | GHSA-386w-3w6q-9c53 | LOW | 4.2.12 | not used by DPR Drishti | ## Summary  On Unix, `FileLock` locks a regular file that already exists at the lock path, including one anoth |
| filelock | 3.32.3 | CVE-2026-144383 | GHSA-8gxc-gmm5-cjc4 | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  An async lock can lose mutual exclusion after executor submission raises during release. A thread p |
| filelock | 3.32.3 | CVE-2026-144384 | GHSA-h4mc-mqxc-5vrm | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On Linux, a soft lock can mistake a live holder for a stale one when the locking processes see a `/ |
| filelock | 3.32.3 | CVE-2026-144389 | GHSA-6hxh-7x44-pwfg | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On Windows, a local account with read access to a stale soft-lock marker can delay recovery beyond  |
| filelock | 3.32.3 | CVE-2026-144392 | GHSA-f37p-fqrx-f498 | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On Windows, a local account with read access to an idle `StrictSoftFileLock` sentinel can delay acq |
| filelock | 3.32.3 | CVE-2026-144339 | GHSA-57mc-wxv7-332q | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On Windows, a local account with read access to a native lock file can delay a nonblocking or short |
| filelock | 3.32.3 | CVE-2026-144334 | GHSA-fmp2-7mgr-gp5h | MODERATE | 4.3.0 | not used by DPR Drishti | ## Impact  On Windows, a local account allowed to create drive-root directories can influence the owner identi |
| filelock | 3.32.3 | CVE-2026-144338 | GHSA-5qxg-3g64-7g62 | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On POSIX, another account with write access to the parent directory of a SQLite lock database can m |
| filelock | 3.32.3 | CVE-2026-144381 | GHSA-gqj6-5294-r46r | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  In a group-writable directory without the sticky bit, `StrictSoftFileLock` can mistake an unrelated |
| filelock | 3.32.3 | CVE-2026-144388 | GHSA-8f2v-28m2-26xx | LOW | 4.3.0 | not used by DPR Drishti | ## Impact  On Unix, temporary-directory exhaustion during filelock import can disable a safeguard in `StrictSo |
| mcp | 1.29.0 | CVE-2026-59951 | GHSA-84m7-p3x7-pcfv | MODERATE | 1.30.0, 2.2.0 | not used by DPR Drishti | ### Summary In affected versions, a Streamable HTTP server in stateful mode (the default) never reclaimed sess |
| mcp | 1.29.0 | CVE-2026-116685 | GHSA-5h93-6whr-6q8j | MODERATE | 1.30.0, 2.2.0 | not used by DPR Drishti | ### Summary In affected versions, the SDK's Streamable HTTP and SSE client transports followed HTTP redirects  |
| mcp | 1.29.0 | CVE-2026-116684 | GHSA-w4fh-qvv9-3v23 | MODERATE | 1.30.0, 2.2.0 | not used by DPR Drishti | ### Summary In affected versions, the SDK's server-side bearer authentication had no way to check that a token |
| mcp | 1.29.0 | CVE-2026-116686 | GHSA-rwrf-2pqf-9j8j | MODERATE | 1.30.0, 2.2.0 | not used by DPR Drishti | ### Summary In affected versions, when a connected MCP server declared an `outputSchema` for a tool, the SDK's |
| mcp | 1.29.0 | CVE-2026-115563 | GHSA-qx49-fqc8-xw99 | HIGH | 1.30.0, 2.2.0 | not used by DPR Drishti | ### Summary In affected versions, the SDK's OAuth client support (`mcp.client.auth`) let the MCP server a clie |
| pyasn1 | 0.6.4 | CVE-2026-119196 | GHSA-2qm8-x737-gmw5 | HIGH | 0.6.5 | not used by DPR Drishti | ## Summary  In pyasn1 through 0.6.4, decoding a constructed BIT STRING with many fragments repeatedly shifts a |
| pyasn1 | 0.6.4 | CVE-2026-119194 | GHSA-fm9c-5rcf-2q5p | HIGH | 0.6.5 | not used by DPR Drishti | ### Summary  When an application decodes attacker-controlled BER, CER, or DER data without an ASN.1 schema, a  |
| pyasn1 | 0.6.4 | CVE-2026-119197 | GHSA-mm57-4v3p-rchx | HIGH | 0.6.5 | not used by DPR Drishti | ## Summary  In pyasn1 0.6.4 and earlier, decoding a binary-encoded ASN.1 REAL with a large mantissa can consum |
| pyasn1 | 0.6.4 | CVE-2026-119195 | GHSA-9m75-vc3g-4x39 | HIGH | 0.6.5 | not used by DPR Drishti | ## Summary  In pyasn1 0.6.4 and earlier, decoding a constructed OCTET STRING or character string made of many  |
| pytest | 8.4.2 | CVE-2025-71176 | GHSA-6w46-j5rx-g56g | MODERATE | 9.0.3 | tests only | pytest through 9.0.2 on UNIX relies on directories with the `/tmp/pytest-of-{user}` name pattern, which allows |
| python-jose | 3.5.0 | CVE-2026-85394 | GHSA-3qf3-8w2g-rqmx | CRITICAL | no fix released | not used by DPR Drishti | python-jose through 3.5.0 fails to properly validate asymmetric keys in HMAC initialization, accepting DER-enc |
| soupsieve | 2.9.2 | CVE-2026-126192 | GHSA-4j63-6c4x-wfg4 | MODERATE | 2.10.0 | not used by DPR Drishti | ## Summary  Matching a selector that puts a general-sibling combinator inside `:has()`, such as `div:has(a ~ b |
| soupsieve | 2.9.2 | CVE-2026-126190 | GHSA-mmhr-3c5m-f64f | HIGH | 4.0.0 | not used by DPR Drishti | ## Summary  Matching a selector that uses the descendant combinator (`a b`) takes time that grows polynomially |
| soupsieve | 2.9.2 | CVE-2026-126193 | GHSA-7g44-g9rc-x53w | MODERATE | 3.0.2 | not used by DPR Drishti | ## Summary  The Soup Sieve CSS selector parser recurses once per level of nested pseudo-class selector (`:is() |
| soupsieve | 2.9.2 | CVE-2026-126191 | GHSA-6655-6qjp-jx7x | HIGH | 3.0.2 | not used by DPR Drishti | ### Summary The IDENTIFIER/CSS_ESCAPES regex (css_parser.py:119-124) exhibits exponential backtracking on a ru |
| twisted | 26.4.0 | CVE-2026-106454 | GHSA-8pqf-f4m5-798g | MODERATE | no fix released | not used by DPR Drishti | ### Summary `wildcardToRegexp()` in `twisted/mail/imap4.py` converts IMAP LIST/LSUB wildcard patterns to Pytho |
| twisted | 26.4.0 | CVE-2026-115778 | GHSA-cwm5-jh59-mwxr | HIGH | 26.10.0rc1 | not used by DPR Drishti | ## Summary  An allocation-without-limits vulnerability (CWE-770) in the Twisted conch telnet transport lets an |
| twisted | 26.4.0 | CVE-2026-115774 | GHSA-2qrf-pqgx-qh9v | MODERATE | 26.10.0rc1 | not used by DPR Drishti | ## Summary  An infinite-loop vulnerability (CWE-835) in the Twisted IMAP4 server lets an authenticated client  |
| twisted | 26.4.0 | CVE-2026-115775 | GHSA-3476-c5c2-fr73 | HIGH | 26.10.0rc1 | not used by DPR Drishti | ## Summary  An allocation-without-limits vulnerability in the Twisted XML element stream lets any unauthentica |
| twisted | 26.4.0 | CVE-2026-115776 | GHSA-53xc-49m8-p798 | HIGH | 26.10.0rc1 | not used by DPR Drishti | ## Summary  An unbounded-buffer vulnerability (CWE-770) in the Twisted words IRC server lets any unauthenticat |
| twisted | 26.4.0 | CVE-2026-115877 | GHSA-q7qq-6mhp-9rc4 | MODERATE | 26.10.0rc1 | not used by DPR Drishti | ## Summary  An incomplete header-value validation (CWE-444) in the Twisted HTTP server lets a bare carriage re |
| twisted | 26.4.0 | CVE-2026-83813 | GHSA-jj36-9pvh-vj5r | LOW | 26.10.0rc1 | not used by DPR Drishti | ### Summary  `twisted.names.dns.DNSDatagramProtocol`, the UDP transport used by twisted's DNS client (`twisted |
| twisted | 26.4.0 | GHSA-vpp8-g58w-m8mp | GHSA-vpp8-g58w-m8mp | HIGH | 26.10.0rc1 | not used by DPR Drishti | ## Summary  An uncontrolled-resource-consumption vulnerability (CWE-400) in the Twisted HTTP/2 server lets any |
| urllib3 | 2.7.0 | CVE-2026-97689 | GHSA-vxq7-64xx-v4gw | HIGH | 2.8.0 | not used by DPR Drishti | ## Impact  urllib3's [streaming API](https://urllib3.readthedocs.io/en/2.7.0/advanced-usage.html#streaming-and |
| urllib3 | 2.7.0 | CVE-2026-97688 | GHSA-gh4c-6fx4-qh6g | MODERATE | 2.8.0 | not used by DPR Drishti | ### Impact  urllib3's streaming API is designed for the efficient handling of large HTTP responses by reading  |
| urllib3 | 2.7.0 | CVE-2026-97687 | GHSA-8988-9cw3-xx77 | HIGH | 2.8.0 | not used by DPR Drishti | ## Impact  urllib3 supports configuring TLS independently for an HTTPS proxy and the target server.  `proxy_ss |
| wcmatch | 8.5.2 | CVE-2026-132276 | GHSA-53pm-wgxf-c6qf | MODERATE | 11.2 | not used by DPR Drishti | # Summary  With default flags, a pattern that contains several `*` wildcards takes polynomial time, O(n^k) for |
