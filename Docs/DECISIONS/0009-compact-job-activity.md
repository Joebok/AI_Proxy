# 0009: Publish compact global job activity

Accepted: 2026-12-03.

## Context and decision

Subscribers need a low-cost signal for opportunistic work after an idle interval.
Empty status snapshots cannot detect short intervening jobs, and execution logs
are not a scheduling interface. Add global busy/idle evidence to the existing
`File_Proxy/Control/execution_status.json` publication.

`JobActivity` owns a synchronized process-wide clock. File discovery, local/cloud
worker boundaries, and HTTP enqueue/finish/cancel update that clock. Pending work,
backend preparation, and prompt settlement remain busy. Bypass metadata requests
and status reads do not reset it. Unknown storage/recovery or unresolved ownership
has no usable idle timestamp; restart establishes a new interval after discovery.

The existing publisher writes on activity changes and retains its 30-second
heartbeat. The additive data contract is in [Data model](../DATA_MODEL.md).
This evidence does not reserve capacity, change priority, preempt work, or grant
permission to replay jobs. Subscribers retain their own domain and render lifecycle.

## Verification

The existing seven isolated scenarios passed. A disposable private-queue fixture
also checked global publication, short HTTP jobs, cancellation, other-subscriber
activity, unknown startup, and status-only reads. No live backend calls were made.
