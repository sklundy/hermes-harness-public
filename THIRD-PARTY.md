# Attribution and dependencies

The owner-authored Hermes Harness and the included Hermes Local Jobs 0.4.0-derived connector source are attributed to Stewart Lundy. The repository uses the included MIT license for the owner-authored package. Original attribution is preserved without a personal email address.

Hermes Agent is a separate installation from [Nous Research](https://github.com/NousResearch/hermes-agent/releases/latest), under its own upstream license; no upstream Hermes Agent implementation or model weights are bundled. Install the official latest stable release, verify its exact version, and repeat the compatibility checks before connecting it. A local model may have separate license conditions and hardware costs.

Optional native dependencies are installed separately by the user, not bundled as vendored packages: Python, psutil, pywin32 on Windows, Tk, asyncssh, Pillow, reportlab, pypdf, PyMuPDF and Tesseract where the associated feature needs them. Respect the licenses and distribution requirements of each exact installed version; PDF/OCR and private-machine permissions are not necessary for ordinary text jobs. The package does not upgrade or install these automatically.

The independent Kanban and Advisor packages are optional.
