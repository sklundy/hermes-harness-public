# Release verification checklist


- [ ] Verify the exact clean release candidate on macOS, Windows and Linux. Native Windows/Linux software fixtures and installed official-agent compatibility with simulated inference have passed, as has the prior Mac installed-agent fixture. Recheck the exact release build, actual local-model access on the user’s installation and any advertised live transport; do not count skipped cases as passes.


- [x] Verify the contained managed-host integration with the actual existing exclusive worker and independently confirmed owner model scope. The real local-model confirmation, STOP before inference, board and coordinator acknowledgment, interrupted delivery recovery, and revocation passed on macOS. Linux and Windows official-agent fixtures used simulated local inference; unattended standing authorization remains a per-installation decision.

- [x] Verify the advertised contained local worker and one-use authorization path, result, STOP, and board/coordinator receipts on the configured host. Each additional provider and standing permission remains a per-installation verification.
- [x] Verify synthetic crash, cancellation, replay and result-hold regressions and live interrupted receipt recovery without duplicate inference.
- [ ] Gemini red-team the code and final README, manual installation, warnings and capability claims.
- [ ] Run pinned Unslop on the actual rendered public-facing documentation and any public user interface; verify navigation, readable instructions, links, contrast, keyboard, responsive layout and truthful states. Python backend and CLI receive functional/security testing instead. Do not report an empty scanner result as 24/24.
- [ ] Scan the exact clean release, including history, credentials, private identifiers and machine paths. MIT license is included; review the dependency notice before publication.
- [ ] Obtain review of material changes, publish only verified scope, and independently verify the exact public release.
