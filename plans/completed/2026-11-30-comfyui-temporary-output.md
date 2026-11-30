# ComfyUI temporary output cleanup
Status: complete

## Goal and current behavior
Joe requested all Zet ComfyUI jobs use temporary output with cleanup. Zet's
compilers are being updated in the sibling checkout. Native workers currently
retain originals; HTTP archival cleans managed output artifacts but excludes temp.

## Impact and constraints
Keep immutable envelopes, single execution, attempt fencing, process ownership,
cache-before-history publication and recovery intact. No dependencies, new
maintained scenarios, real queue operations, live backend tests or directory sweeps.
Only an owned managed runtime supplies a trusted temp root to workers. Failed
capture/publication retains originals. Cleanup checks containment, link paths and
captured bytes, and deletes only individual captured files.

## Luna sized work packets
1. **Artifact helper and file capture**: comfyui_artifacts.py, engine.py,
   ai_worker.py. Resolve trusted managed temp roots, pass to file workers, save
   images atomically and clean after durable successful completion. Dependencies:
   none. Acceptance: safe captured temp deletion, preserved unsafe/failed capture.
   Validation: disposable isolated checks and existing native ComfyUI scenario.
2. **HTTP archival and runtime configuration**: http_proxy.py, runtime example,
   ignored local runtime configuration and existing HTTP lifecycle fixture.
   Depends on helper. Archive and publish history before cleanup, retain cached
   retrieval, enable --force-output-rerun in runtime configuration. Acceptance:
   deleted temp original with durable retrieval after restart. Validation: existing
   HTTP ComfyUI lifecycle scenario with temp fixture.
3. **Documentation and verification**: AI_PROVIDERS.md, HTTP_TRANSPORT.md,
   INVARIANTS.md, CODE_MAP.md and relevant runtime guidance. Depends on 1-2.
   Acceptance: documented ownership/rollout limitations, reviewed diff. Validation:
   selected isolated scenarios, git diff --check and documentation links.

## Progress and decisions
Packets 1-3 implemented. Coordinated Zet plan:
../../../Zet/plans/completed/comfyui-temporary-output.md.
Old queued graphs stay immutable; no bulk deletion of existing output files.
Runtime restart is a rollout step, not authorization to interrupt active jobs.

## Validation and observations
- Targeted existing ComfyUI lifecycle and native guard scenarios passed (2 tests).
- Updated HTTP fixture uses temp output; cached view/history survive restart.
- Full `.venv/Scripts/python.exe -m pytest -q`: first run had one cloud-worker
  counter assertion failure (6 passed, 1 failed); isolated rerun passed, then
  full rerun passed all 7 with the live scenario deselected (15.06 seconds).
  No unrelated fixture or concurrency code was changed.
- Disposable fake-server checks passed native capture/deletion, atomic capture
  and publication failure retention, unowned retention, root resolution,
  containment and byte-mismatch protection.
- Disposable private file queue exercised the real native subprocess through
  scheduler admission, trusted environment, successful Answer and source deletion.
- Installed PreviewImage/output-rerun code was checked in an isolated filesystem
  without starting a backend: full PNG dimensions and prompt metadata retained,
  repeated output after cleanup worked, and local runtime contains the flag.
- Initial disposable fixture issues (invalid PNG CRC, incomplete tensor stub and
  missing optional inventory list) were corrected; all final disposable checks
  above passed. No permanent scenarios were added.

## Final results
Implementation and documentation complete. Final diff checks passed, all 101
local links in affected proxy Markdown files resolved, and five changed Python
files parsed successfully. Final targeted ComfyUI checks passed (2 tests, 4.10s).
Modified generic artifact helper, native capture, scheduler environment, HTTP
archival, runtime example and the existing HTTP fixture. Joe's ignored local
runtime config also contains --force-output-rerun. Restart Zet and AI_Proxy after
active work settles; no live queue, runtime process or existing output collection
was modified during validation.

Additional verification notes: Windows symbolic-link creation was unavailable,
so that optional disposable check remained unverified. An initial cross-runtime
check used Zet's environment without aiohttp; it was rerun using the required
proxy environment without changing dependencies. A broad Zet documentation audit
found a pre-existing CODE_MAP link to missing Scripts/Investigate_Head_Views.py;
newly added links passed and the unrelated stale link was left unchanged.
The Zet implementation was committed as 28a4285 by another workspace actor during
this task; those changes were preserved. The selected runtime configuration
environment points to the updated ignored runtime-config.local.json.
