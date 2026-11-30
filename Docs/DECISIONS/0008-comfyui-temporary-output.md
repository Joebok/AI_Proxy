# 0008 - Clean temporary ComfyUI output after durable capture

Date: 2026-11-30
Status: accepted locally

## Context
Joe requested temporary output and cleanup for all Zet file and HTTP renders.
Native workers copied images without removing originals. HTTP archival already
cleaned managed output duplicates but excluded temporary artifacts.

## Decision
Zet owns PreviewImage graph construction. AI_Proxy owns trusted managed directory
resolution and cleanup after successful file-result or HTTP cache/history
publication. File workers receive a scheduler-controlled temp root only while
using the proxy-owned managed backend. Containment, non-link paths and identical
captured bytes are required before an individual source is deleted. Failures
retain originals; cleanup never discards a captured success or sweeps directories.

Configure ComfyUI with --force-output-rerun so cached inference can be reused
while regenerating deleted output artifacts. The runtime example and Joe's local
configuration include the flag. No published workflows are rewritten, no requests
are replayed and no unowned external filesystem is cleaned.

## Consequences and verification
Native queue images and HTTP cache artifacts keep their existing ownership and
retention. HTTP cached history/view survive original deletion and backend restart.
A failed delete can leave a temporary file. Both applications require a restart
after active work settles; installed-model rendering was not exercised.
The existing HTTP lifecycle scenario now uses a temporary artifact. Disposable
checks exercise native capture, failure retention, root resolution and path guards.
The owners are [native providers](../COMPONENTS/AI_PROVIDERS.md#comfyui-temporary-capture)
and [HTTP archival](../COMPONENTS/HTTP_TRANSPORT.md#archival-and-restart).
