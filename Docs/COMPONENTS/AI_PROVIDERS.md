# Native AI providers and independent cloud execution

Introduced 2026-10-16 for the approved Zet unification plan. Subscriber task prompts,
reference preparation, graph compilation, result application and retries remain
subscriber-owned. This repository owns reusable provider execution and scheduling.

## Worker/request interface

### ComfyUI temporary capture

New Zet graphs use `PreviewImage` and the native worker retrieves the `temp`
artifact through `/history` and `/view`. It fsyncs and atomically replaces the
result image, then writes successful result manifests before cleaning the one
temporary file it captured. Other output images are not deleted without capture.
Capture/publication failures retain originals; cleanup failures retain a saved
success. Prompt identity, submission guards and immutable envelopes are unchanged.

The scheduler supplies `AI_PROXY_COMFYUI_TEMP_DIR` only to admitted file work
using its owned managed ComfyUI. It resolves this root from trusted runtime
configuration and clears inherited values for other workers. The retained Zet
file worker also uses this root for its HTTP capture. The shared
[artifact helper](../../file_proxy/comfyui_artifacts.py) checks containment,
non-link paths and captured bytes; HTTP archival uses the same proxy helper.
Unowned backends and `once` do not get managed filesystem cleanup.

Configure managed ComfyUI with `--force-output-rerun` before cleanup is enabled,
so repeated cached graphs regenerate their output files. Restart the proxy and
its owned ComfyUI after active work settles to load code and arguments. See
[HTTP archival](HTTP_TRANSPORT.md#archival-and-restart) and
[ADR 0008](../DECISIONS/0008-comfyui-temporary-output.md).

### Request payload

[ai_worker.py](../../file_proxy/ai_worker.py) is a one-job CLI:
`python3 -m file_proxy.ai_worker --provider codex|ollama|comfyui --job-dir <folder>`.
Registrations are trusted local argv, with `shell=False`; jobs cannot choose commands
or a scheduling lane. `ai_request.json` version 1 is an inventoried payload inside
the unchanged File Proxy protocol-v1 envelope. It contains provider/model, frozen
prompt/system or graph/bindings, ordered images, output/schema, execution options
and opaque owner metadata. No subscriber modules are imported by native providers.

Codex uses the installed authenticated CLI with read-only sandbox, no approvals,
ephemeral execution, explicit model, images and optional output schema. Its bounded
noninteractive interface follows the [official documentation](https://learn.chatgpt.com/docs/non-interactive-mode).
Ollama supports chat/generate with schema and ordered image bytes, preserving the
request's system/task wording. It does not rewrite prompts or select another model.
ComfyUI validates required graph nodes after backend preparation, materializes input
bindings through upload responses, journals submission identity, waits for keyed
terminal history and copies the output into the envelope before terminal publication.
Native worker JSON replacements and settled guard deletion retry permission failures
for up to 15 seconds with exponential backoff. The durable `DISPATCHING` guard is
written before `/prompt`; retry exhaustion fails the attempt and never repeats POST.

Workers write `answer_manifest.json` and `ai_result.json` with success/failure,
runtime/model evidence, timestamps and bounded error text. Proxy transport results
and inventories remain engine-owned. Subscriber-side application must check both
the transport result and application result.

Native Ollama performance evidence is also recorded locally in
`ollama_stats.sqlite3`. Export with `python -m file_proxy.ollama_stats
--runtime-dir PATH`. The CSV excludes prompts and answers. Compare rows with the
same model digest, quantization, context and thinking settings. Backend load and
generation durations are nanoseconds; queue wait is separate from generation.

## Scheduling and failure ownership

Trusted registry `backend=codex` selects the independent cloud dispatcher.
`RuntimeConfig.cloud_concurrency` defaults to two positive integer slots. It keeps
scanning while a local file worker or HTTP generation occupies the local slot.
Cloud execution never calls BackendManager or updates local resource affinity.
Filesystem-only, HTTP/managed and TUI runtimes host the same cloud dispatcher;
`once` still executes just one selected job. Shutdown waits for admitted workers.
Restart publishes interrupted attempts as failures without replay.

Local Ollama/ComfyUI ordering, affinity, ownership and non-preemption remain intact.
An ambiguous native ComfyUI submission saves `unsettled_comfyui.json` in local runtime
state, blocking subsequent local admission across restart while cloud work can
continue. In managed mode the local scheduler automatically stops its owned
ComfyUI backend and verifies the endpoint is gone before archiving the guard as
`unsettled_comfyui.recovered-<timestamp>.json` and resuming admission. The original
failed/interrupted attempt remains terminal; no saved workflow is resubmitted.
External mode or an unowned reachable backend retains the guard for intervention.
The one-shot command applies the same local admission fence but does not own a
backend manager, so ambiguous state remains blocked there. An unreadable or
link-like guard is also held for operator recovery rather than automatically cleared.
See [recovery ADR](../DECISIONS/0005-managed-native-comfyui-recovery.md).

## Capability metadata

[model_catalog.py](../../file_proxy/model_catalog.py) publishes
`Control/model_catalog.json` atomically. Native runtimes refresh on startup and
every five minutes, independently of GPU admission. `Control/refresh-models.json`
requests an earlier refresh; configured HTTP listeners expose GET/POST
`/_proxy/models`. Metadata-only requests are not inference jobs.

Codex model names have one configured owner: `RuntimeConfig.codex_models` (bare
names in runtime JSON). Ollama capabilities come from tags/show metadata, never
model-name guessing. ComfyUI node/model options come from object-info metadata.
Provider discovery errors retain that provider's last-known-good entries and are
reported to subscribers. ComfyUI can remain stopped until admission: registered
graphs may compile offline, but execution validates actual nodes after startup.

## Compatibility and validation

[registries/zet.json](../../registries/zet.json) adds `ai_codex`, `ai_ollama` and
`ai_comfyui` for new envelopes. Existing `ollama`/`local_image` registrations remain
only to settle immutable legacy asks that still require their old app-owned adapter.
Upgrade the proxy before submitting native envelopes; do not rewrite live asks.

The approved sixth isolated E2E scenario uses a controlled Codex executable and
workers to verify the frozen text/image/schema interface, cloud/local overlap,
two-slot admission, third-job deferral, terminal publication and interrupted recovery.
Existing ComfyUI HTTP settlement/cache and non-preemption scenarios remain intact.
No live provider access or production rollout is established by these scenarios.

### Terminal outcomes and prompt identity

Native worker CLI failure exits nonzero after writing its structured failed
answer; the engine consequently publishes a failed transport outcome as well.
Subscribers must independently require successful transport and worker outcomes.
Codex quota errors use `PROVIDER_QUOTA_EXCEEDED` and other CLI failures use
`CODEX_EXECUTION_FAILED`, with a concise diagnostic instead of echoed prompt text.
ComfyUI terminal errors use `COMFYUI_EXECUTION_FAILED` with node/type diagnostics;
the retained keyed history owns detailed execution evidence.
No execution is automatically retried. ComfyUI's actual accepted prompt ID is
journaled before keyed history polling; ambiguity retains the local unresolved
submission guard. Local/cloud scheduling capacity is unchanged.

2026-10-16 validation: all six existing isolated E2E scenarios passed in 8.80 seconds;
no scenario was added or expanded. Live quota exhaustion, provider responses and
installed ComfyUI execution were not exercised.


## Native worker launch environment

Native Zet registrations use `${AI_PROXY_PYTHON}` and
`${AI_PROXY_PROJECT_ROOT}`. Registry expansion resolves these reserved values to
the running proxy's `sys.executable` and installed package root, independent of
PATH, environment overrides or the launcher's current directory. Legacy app
registrations retain their original subscriber environment. Restart the proxy to
load changed registrations; a failed execution remains terminal and an explicit
workflow retry creates a new attempt. Native registration smoke checks may use
`--help` without invoking any provider.

## Native storage evidence (2026-10-17)
Native workers save bounded results locally before shared result publication, including failures while reading their initial envelope. ComfyUI identity/phase is durable locally before POST and settlement remains recorded if shared writes fail. PREPARED proves no POST was sent; DISPATCHING/ACCEPTED retain the existing managed verified-stop/external-held boundary. No task prompts or graphs are copied into local submission metadata. Subscriber-owned fresh attempts are distinct from proxy replay. See [ADR 0006](../DECISIONS/0006-storage-outage-recovery.md).
