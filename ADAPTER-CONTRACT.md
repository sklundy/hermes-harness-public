# Developer backend contract

This package provides reference code, not a native installer. A host integration must verify the selected local model, tools, process ownership and runtime before using the bound worker. Do not expose the Python callable as an unauthenticated network service.

## Input, readiness and output
`core/backend_contract.py` defines the exact bounded frame and permit. The frame contains the task kind, exact template, text, port and standing metadata. Standing metadata binds the dispatch and payload SHA-256, epoch and expiry. Only the listed templates and bounded text are accepted; extra fields, malformed hashes and duplicate JSON keys are rejected.

`core/local_worker.py` provides the injected `prepare_local` and `invoke_local` boundary. Preparing the local model must not pass the input prompt or cause paid inference. The readiness challenge is emitted after preparation; the parent must verify and send a fresh exact one-use permit before the invoke callback can receive the task. The result is bounded text, not authority.

`core/hermes_bound_bridge.py` and `core/standing_queue_gate.py` implement a durable single-attempt gate and the private child process protocol. The public native pipe transport is POSIX-only and bounds bytes while reading both readiness and results; incomplete frames expire, and duplicate JSON keys or unexpected result fields are rejected. Portable queue and injected-permit tests do not require POSIX. A Windows host needs a separately verified native process-tree and permit adapter; no native Windows dispatch is enabled. The POSIX process fence retains the direct child unreaped until cleanup, preventing PID reuse. On Darwin, a successful natural exit may be confirmed without a signal: at readiness, require an exact independent session and singleton kernel process-group census; after a complete valid result and exit zero, repeat that census while the original child is still unreaped, reconfirm exit and scope, reap and close the pipes. The Darwin libproc wrapper returns a PID count; zero, errors, extra members, or truncation are refused. Cancellation, timeout, nonzero exit and failed census retain the bounded signal cleanup and hold on any denied or uncertain operation. A child exit alone does not prove shared model server activity has stopped. Process groups, including the Darwin census, do not contain hostile native code or processes that escape their group. Use the natural-success route only with a pinned, trusted tool-free runtime, never arbitrary plugins or subprocesses. A verified integration must pin the executable and model, scope the worker's environment, protect the coordinator proof key, isolate sessions and preserve STOP/reconciliation. A loopback URL alone does not prove local execution.

## Acceptance checklist
- Synthetic text, exact input digest, verified coordinator and one-use challenge.
- One positive invocation; zero permit bytes for a pre-egress STOP.
- Post-permit interruption remains ambiguous until the actual process/model state and output are reconciled.
- Plugin operations require separately reviewed capability and source scope, with no access widening.
- Report native job ID and verified result to the caller; do not silently rerun an uncertain job.

Use [Manual install](MANUAL-INSTALL.md), [Protocol](PROTOCOL.md), and [Warnings](WARNINGS.md).


The Windows process-tree probe in `core/windows_job.py` is a disabled-dispatch test fixture, not a provider adapter. It enrolls a suspended synthetic child atomically in a private, noninheritable Job Object, checks membership before resume, disables breakaway, and verifies zero active processes on STOP. The crash canary requires a real Windows 11 x64 standard-user host. Job Objects are not a network or filesystem sandbox and cannot prevent out-of-process service requests. A failed or skipped native test never enables dispatch.



The mocked Win32 test suite checks the Python call order, ABI structure sizes and modeled error cleanup on other 64-bit platforms. Its fake handles never access an operating-system process. It does not establish kernel cancellation, actual Windows Unicode handling, NTFS protection, or permissions; those require native evidence.



### Warm an existing local router

`core/warm_router.py` checks the exact registered, authenticated loopback runtime and its model and idle slots. It can request loading only the already installed model, with a one-attempt durable intent, independently verified authority, a final STOP/expiry guard and sufficient memory. One ledger owns one physical router across restart generations; an old uncertain load blocks new requests until the host proves the old runtime stopped. Socket reads and sends have an absolute monotonic deadline. A busy or unrelated model is left alone. A slow or uncertain load is monitored; it is not sent twice, even after restart. A conflict is held, not retried or used to kill a shared server. Warm readiness is distinct from inference authorization. This adapter supports no completion endpoint, remote service, model download, or paid fallback. The host supplies actual runtime provenance and secret access, not board prose or model assertions. It must protect the warm-intent ledger and reconcile it with the coordinator after a restore; the warm adapter itself does not provide the separate inference authority or independent anchor.



### Reuse Hermes Local Jobs

The optional existing-queue adapter uses the installed Hermes Local Jobs connector's documented `hermes_queue_status`, `hermes_submit_text` and `hermes_job_result` tools. No second model, daemon or queue is installed. The owner must enable local text jobs in the connector settings. A disabled or changed model, permission or offline queue holds work. Each ordinary finite text request uses one durable random request ID bound to scope and input digest, an independently verified native job ID, and readback after uncertain submission rather than sending again. Native ordinary jobs can retry internally; this adapter cannot satisfy strict standing single-attempt permits. A fresh permission and scope check is required before and after result readback. A late or revoked result is held, not promoted. The receipt records the ordinary native retry policy and actual attempt count when available. Independently review the result before treating it as complete. No remote pairing, OCR, native acknowledgment tool, billing or permission changes are inferred. The controlling host verifies its installed connector and the original job authority and handles board delivery.



## Managed local host components

The full repository contains the contained POSIX runner `native-host/receiver/standing_host.py` and Windows x64 runner `native-host/receiver/windows_standing_host.py`. The Windows process-bound message pipe uses the actual parent and contained child process identities; the parent proves Job Object membership, limits frames and cancels the owned child. A local key crosses only the verified child pipe. The POSIX runner instead consumes its one-shot protected configuration and uses a contained process group. Both recheck the exact local managed runtime, active scope and lease before the durable burn, before sending the permit and before accepting a result. Neither component creates an owner grant, scheduler, worker, model installation, network service or dispatch endpoint.

Call the applicable component only inside the existing verified exclusive worker loop, using an independently verified exact owner-authorized model spec, current per-dispatch scope and coordinator proofs. A boolean, a successful previous test, or a card comment is not an owner grant. Keep the full repository layout: these managed components intentionally rely on the shared `core/` bridge and contracts. The separate ordinary connector installation is not a standalone managed-mode installation. The pinned official-agent tests exercised synthetic requests, not the user’s live model. An actual local model check plus an owner-authorized finite end-to-end pilot and explicit STOP/replay verification are still required before unattended use. Unsupported installations or invalid scope fail closed; no fallback, auto-retry or paid model is enabled.



The in-process managed tick is only admitted with a verified independent host watchdog, current lease and exact owner callback. Its local callback and readiness observations have finite elapsed budgets; a late returned observation is refused before any new permit. This is not a hard interrupt of hung Python or a second worker: an actual existing supervisor must recognize a stalled host, stop authorizing requests and hold reconciliation. Ordinary pending jobs take priority before a native attempt; an in-flight request is not silently preempted or duplicated by new ordinary work. Native startup/inference have their separate bounded deadlines, not the short observation budget. The durable in-flight record precedes any possible spawn; only an independently verified cleanup callback and final scope check can make a staged receipt visible. A crash, uncertain construction or cleanup leaves both routes held until the owner proves cessation and reconciles exact durable evidence.

