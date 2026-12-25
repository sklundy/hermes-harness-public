# Hermes Harness

Assign suitable private, repetitive text work to a capable local Hermes model while keeping your controlling assistant responsible for scope, verification and approvals. Hermes Harness does not require AI Delegation Kanban. It still requires a trusted controlling assistant or host, which may use its own task tracker.


**Verification:** The contained local worker and finite authorization protocol have passed real end-to-end testing on a Mac, including a returned and reviewed local-model result, Trello and coordinator acknowledgment, interruption recovery without another inference, and STOP before inference. Native Linux and Windows compatibility tests use a simulated local completion. The package does not automatically grant unattended authority or install a live provider connection.


## Try the offline checks
Use Python 3.11 or newer. From the repository root, run one line at a time and stop at the first failed command:

```sh
python3 -B verify_package.py
cd core
python3 -B doctor.py
python3 -B -m unittest discover -q
```

On Windows use `py -3` instead of `python3`. Return to the repository root with `cd ..` when finished. These tests require no AI subscription, model download, credentials or inference.

## What the harness provides
The bounded queue gate, private pipe bridge and plugin-scope helpers are included. The worker authenticates readiness and receives a fresh one-use permit before inference. Only the scoped local payload is accepted. A warm worker and tool-scoped plugins may be integrated through reviewed adapters. Hermes Agent and model weights are installed separately. The included managed-host integration requires the controlling host to verify its existing exclusive worker, selected local runtime, and owner scope.

The caller must provide a trusted local backend with runtime identity and authenticated scope. No arbitrary command execution, external model fallback, or automatic permission changes are enabled.

## Documentation
- [Manual installation and verification](MANUAL-INSTALL.md)
- [Worker protocol](PROTOCOL.md)
- [Warnings and limits](WARNINGS.md)
- [Adapter contract](ADAPTER-CONTRACT.md)
- [Security and reporting](SECURITY.md)
- [Attribution and dependencies](THIRD-PARTY.md)
- [Release checklist](RELEASE-CHECKLIST.md)


If Hermes Local Jobs is already installed, reuse its owner-enabled text queue through the [existing connector adapter](ADAPTER-CONTRACT.md). Do not start a competing worker. The stricter standing-permit flow uses its separate reviewed host integration.

### Verification status

- macOS: the existing owner-enabled worker completed both ordinary finite text jobs and the contained, one-use managed-host path using a real local model. A real result was independently verified, the exact board and coordinator receipts were recovered after a connection interruption without re-running inference, and temporary authority was revoked. A separate STOP test produced no inference.

- Linux: native core, protected-storage and SSH software fixtures pass on a hosted Linux runner. The installed official Hermes Agent v1.1.1 compatibility fixture uses a simulated local completion; live model inference and live provider transport remain unverified.
- Windows: tests executed on an actual hosted Windows runner, including the x64 process fence, protected NTFS storage, host-key/authentication refusal, SSH roundtrip, and installed official Hermes Agent v1.1.1 compatibility with a simulated local completion. This does not establish live model inference, every hardware configuration, or general unattended dispatch.


- On native Linux and Windows, the managed-host components also passed the actual pinned official-agent tests using an isolated synthetic local HTTP endpoint: one request with replay refusal, STOP before permit, runtime identity change after burn with no request, and a 503 with no retry. These tests exercise the exact process-bound transport and do not require a real model or establish unattended authority.

- Standing grants are not automatically activated by installation. A controlling host must authenticate the owner, configure the exact permission and independently verify its own transport, quota and recovery. The tested existing-queue adapter uses no new provider credentials or paid fallback.



## Optional local host

The existing Hermes Local Jobs 0.4.0 connector and portable receiver source are included under [native-host](native-host/README.md). The included source is derived from the 0.4.0 connector, with its original author email omitted from metadata and cross-platform portability fixes applied. It does not include Hermes Agent, a model, or installation state. Install or update Hermes from the [official latest stable release](https://github.com/NousResearch/hermes-agent/releases/latest). If you already have Hermes Local Jobs, use that installation instead. The optional source is a separate local plugin, not an automatically loaded component of Hermes Harness. Its owner settings still govern text jobs. 
The separate installed-agent fixture passed on macOS and native Windows and Linux runners using the official Hermes v1.1.1 release checkout (December 24, 2026), with a simulated local completion and no tools. Native Windows and Linux protected storage and SSH fixtures also passed; skipped platform-specific cases are not counted as passes. The generic standing-permit adapter is not enabled.
 No live Linux or Windows model inference is claimed. The ordinary finite text path was tested with the existing installation on a Mac; the packaged source is not an automatic model installer or proof of unattended permission. See the [manual](MANUAL-INSTALL.md).


A new upstream version is a dependency change: recheck the exact installed agent and local-model boundary before enabling jobs.

