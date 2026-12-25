---
name: hermes-harness
description: Run bounded private local Hermes delegation using verified runtime adapters.
---

# Protocol

1. The controlling assistant supplies a bounded task, input provenance, exact job identifier and acceptance criteria; no arbitrary task instructions are treated as authority.
2. Authenticate the coordinator and bind current payload digest, dispatch, epoch, expiry and readiness challenge. Startup can take minutes; warm before current authorization proof is minted.
3. Burn one durable permit before the first inference input; never reconstruct authority from a stale database or replay an uncertain call.
4. Run the model through a verified tool-free local route with isolated context. Explicit native plugin calls require exact independently reviewed source and tool scope.
5. Report native job/checkpoint/progress or Stuck and preserve untrusted output for verification. When connected to a board, return the board card ID and native job ID; board access is optional.
6. Reconcile actual effects before bounded linked retry. A failed or hung job may be retried only after positive evidence it stopped and the new attempt is authorized.

Read MANUAL-INSTALL.md, WARNINGS.md and RELEASE-CHECKLIST.md before enabling any runtime. Keep native dispatch disabled until the required checks pass.
