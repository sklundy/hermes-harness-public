# Install and verify Hermes Harness

The harness provides a bounded worker contract, queue primitives and tested contained native integration. Install Hermes Agent and the model separately. Keep this checkout separate from your existing Hermes installation.

## 1. Check the source package
Open a terminal in the extracted repository root (the folder containing `plugin.json`). Use Python 3.11 or newer. Run one line at a time and stop at the first nonzero exit. No AI subscription or network access is needed for these checks.

macOS or Linux:
```sh
python3 -B verify_package.py
cd core
python3 -B doctor.py
python3 -B -m unittest discover -q
```

Windows PowerShell:
```powershell
py -3 -B verify_package.py
Set-Location core
py -3 -B doctor.py
py -3 -B -m unittest discover -q
```

Expected: the layout checker reports verified documentation links, the doctor reports `native_dispatch_enabled: false`, and all supported tests pass. This does not activate any worker. Stop if a check fails. 
Native Windows process and protected-storage fixtures have passed on a hosted Windows runner; skipped or locally unsupported cases are not a pass.
 A failed or interrupted test does not authorize a model retry.

### If a check fails
- A syntax or missing-module error: check `python3 --version` or `py -3 --version`; use Python 3.11 or newer.
- Missing `plugin.json` or `core/`: return to the extracted repository root and verify the complete package.
- Failing tests or any enabled dispatch report: stop. Do not bypass checks or connect a live provider. Preserve a sanitized error message for diagnosis.

After working inside `core/`, use `cd ..` (or `Set-Location ..`) before running root-level commands.

## 2. Prepare the local runtime

Install or update the [official latest stable Hermes Agent release](https://github.com/NousResearch/hermes-agent/releases/latest) using its published installation instructions. The package requires a separate compatible local model; neither Hermes nor model weights are bundled. 
The official v1.1.1 release passed installed-agent compatibility fixtures on macOS and native Windows and Linux runners using a simulated local completion. This does not prove live inference with your own model.
 Check the exact version and rerun the compatibility fixture after updates. On Windows, use a standard non-elevated account for the owner-only directory and keys. An elevated process can assign new objects to the Administrators group instead of the current user; this is intentionally refused. Existing keys are never silently changed.
 Make sure your model is genuinely local and accessible, and that its context and memory fit your hardware. Confirm the selected model is loaded and idle, not merely present in the server catalog. Finish authorized model startup before reserving a short-lived execution grant or registering a verification task. A cold or busy model is not an inference failure and does not justify another job. This package does not download models, start services, grant credentials, or invoke a paid provider.

The generic `core/local_worker.py` contract expects an independently verified tool-free local backend. Integrate it only through the existing verified host queue, with an authenticated coordinator, isolated context, and exact process and file ownership. No native wrapper is automatically enabled. See the [backend adapter contract](ADAPTER-CONTRACT.md) for implementation boundaries.

## 3. Verify a bounded job
From the repository root, run the relevant isolated tests. Both commands use synthetic data, not actual model credits.

macOS or Linux:
```sh
(cd core && python3 -B -m unittest test_hermes_bound_bridge.BridgeTests.test_synthetic_child_real_pipe_two_proofs test_hermes_bound_bridge.BridgeTests.test_cancel_during_first_proof_wait_does_not_issue_permit -v)
```

Windows (after preparing the optional native dependencies as described below):
```powershell
Push-Location native-host/tests
py -3 -B -m unittest test_windows_named_pipe_fixture.WindowsNamedPipeFixture.test_stop_before_permit -v
Pop-Location
```
The macOS core suite ran 103 tests, including six platform-specific skips; the supported tests passed. Windows and Linux suites also passed on native runners. The macOS positive synthetic pipe fixture must report a reviewed result, and STOP must send no permit. Any refused or skipped applicable verification remains a hold.

For ordinary non-Kanban use, open the existing Hermes Local Jobs connector settings using its `hermes_open_settings` tool, enable only text jobs as the owner, and check `hermes_queue_status`. In the controlling assistant, request exactly one synthetic `hermes_submit_text` call with kind `summarize`, task `Summarize the supplied sentence without adding information.`, text `A seed grows into a plant.`, and a new random 32-character lowercase hex request ID (generate one with `python3 -c "import secrets; print(secrets.token_hex(16))"`, or use `py -3` in Windows PowerShell). Save that request ID privately and call `hermes_job_result` with the same ID until a terminal response. Verify the returned text and terminal job state against the original; do not resubmit on a timeout. This ordinary queue can have its own permitted retry policy; it is not the stricter one-use standing route.

For the standing route, the existing controlling host integrates `native-host/receiver/managed_tick.py`, with the verified owner scope, an independent watchdog and the existing worker lease. Follow the adapter contract. Perform one finite real summary verification and a separate STOP-before-inference verification using exact receipts. No board is required for the ordinary standalone text flow. Do not activate standing permissions merely because standalone tests passed. No universal unattended installer is included.

## 4. Review before enabling
See the [protocol](PROTOCOL.md), [warnings](WARNINGS.md), and [release checklist](RELEASE-CHECKLIST.md). Use the host's supported local plugin install flow with the fixed `skills/` location when ready. This package does not publish an MCP endpoint or enable automatic dispatch.


### Windows process-fence verification

On Windows 11 x64, using a standard user in a disposable local NTFS directory, the synthetic tests are included in the ordinary test suite. They launch only short-lived Python fixtures, check STOP, attempted breakaway, failed membership and supervisor crash, and create disposable canary files. A positive control checks that the late canary occurs without cancellation. Run from a normal terminal and the intended supervisor context; an enclosing Job Object can reject nested enrollment. Record any failure as a hold. No paid or model requests are made. This does not verify filesystem isolation, provider integration, or permission handling, and does not enable Windows dispatch.



The portable suite also simulates the Windows API calls and x64 structure layout, including handle cleanup when enrollment, membership, resume, accounting or STOP fails. These simulation cases run on 64-bit macOS and Linux without launching Windows processes. Their success is not a native Windows pass; the Windows-specific tests remain separate and native dispatch remains disabled.



## Optional: install the existing local connector

If Hermes Local Jobs is already installed, open its owner settings and check that the local text queue is ready. Do not install or start a second receiver.

The separate Hermes Local Jobs host requires Python 3.10 or newer on macOS/Linux, or Python 3.13 or newer with pywin32 on Windows. Install Tk for owner settings. For the optional test suite, use an isolated environment with Pillow, reportlab, pypdf and asyncssh, plus PyMuPDF and Tesseract as described in the host setup guide. The core Hermes Harness itself requires Python 3.11 or newer.

For a new installation, review [the included Hermes Local Jobs setup guide](native-host/README.md) and [portable receiver requirements](native-host/receiver/README.md). Register the repository's complete native-host directory in place as the separate local plugin using your desktop host's supported local-plugin installation flow; retain its sibling core directory for managed-host verification. If the host requires a copied connector directory, use it only for ordinary connector operations and keep the full repository intact for the managed-host tests. It includes a local standard-I/O MCP configuration, not an externally hosted server. Start with owner settings and dependency checks; leave other permissions off. The harness and Kanban do not require PDF OCR or private-machine pairing. Do not configure them for the ordinary text-job verification.


For the full managed-host test suite, preserve the complete repository and its sibling `core/` directory. In an isolated test environment with the optional dependencies installed, from the full repository’s `native-host` directory run `python3 -B -m unittest discover -s tests -q`. On Windows use `py -3`; platform-specific compatibility tests require an actual native runner and the separately installed pinned upstream agent. The only tests that require that upstream dependency are optional and explicitly distinguish synthetic endpoint requests from actual model inference. Do not infer that skipped tests passed, copy the managed components into an isolated ordinary plugin, change an existing live installation or start a second receiver.
 
This exercises software fixtures only. Native Windows and Linux host fixtures, including protected storage and SSH, passed on hosted runners; the separately installed official agent passed a simulated local completion. A Windows simulation or a hosted runner result does not establish your own hardware, actual model inference or authorized unattended operation.


