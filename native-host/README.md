
# Hermes Local Jobs

Use **@Hermes Local Jobs** on a connected desktop. Ask to open settings, check dependencies, extract fields from notes, proofread a draft or make searchable copies of selected PDFs. This private plugin uses local standard input and output. It exposes no remote listener, arbitrary path argument, shell, messaging, publishing or upload tool. Host approvals still apply.

## Owner settings


Ask **Hermes Local Jobs** to open its settings, run `python3 -IB server/owner.py` from this package or open **Hermes Local Jobs.command** on a Mac. Windows owners can also use `py -3.13 -IB server/owner.py` with the required dependencies. Every switch starts off for each local OS account. The calling chat can open the screen and read status. Only the local owner controls the switches. Use separate OS accounts on a shared machine. A process with full access to your account is outside this permission boundary.


| Switch | What it allows |
| --- | --- |
| Run local text jobs | Submit supplied text to the local permission-aware Hermes queue. Only the original request ID can retrieve that plugin receipt. |
| Read PDFs explicitly selected for OCR | Stage just the files selected for one batch. Page text can return to the requesting chat if requested. |
| Save searchable PDF copies locally | With read permission and a save request, write verified new files to `~/Hermes Local Jobs/Searchable PDFs`. |

Turning a permission off invalidates jobs waiting for that permission, including after re-enabling. A running text job can finish and its receipt remains available. A retry needs the original valid permission. An active PDF page can finish. The worker rechecks before each file, page and final save. Earlier copies and text already returned stay where they were. Lowering an input limit invalidates earlier waiting work of that type. Direct jobs submitted independently to the owner's existing queue are separate.

## Text jobs

Choose a concrete output format and send only the needed, nonsensitive text. The local worker accepts extraction, classification, summarizing, comparison, translation, proofreading and drafting. Use drafting for other self-contained transformations. Limits are 800 task characters and 6,000 input characters. The owner can lower the input limit. A request ID is a random 32-character lowercase hexadecimal value. Retain it to check results and avoid uncertain retries. Check the result against the source before using it. The existing queue owns review and cleanup.

## Documents

Select up to 12 distinct English PDFs per batch in the local picker. Choose page text, local copies or both. The owner can lower the batch size. A folder, link, chat attachment or typed path in a tool call never grants access. For an unattended run, the owner can select a batch in settings beforehand and supply its one-job token. Treat the token as private.

The picker stages private snapshots, up to 20 MiB and 200 pages per document with 96 MiB total staging space. A single-use token binds the selection and requested outputs. It expires after 24 hours. The worker removes its input snapshots as it processes each file. Later calls with the same token read progress and authorized page windows of up to three pages. Expired batch data is cleaned on a subsequent selection. To remove local staging early, the owner can run `python3 server/server.py --remove-staged-pdf TOKEN` from this package. To select specific files locally without the picker, the owner can use `python3 server/server.py --stage-pdf "first.pdf" "second.pdf" --save` and optionally add `--no-text`. Old 0.1 selections need to be selected again.

Pages with existing text retain it. Pages without text use Tesseract with an invisible layer over the original content. A page with only a printed text header and an embedded scan may still need manual review. Verify OCR wording before quoting it. Copies are checked by reopening, comparing the page count, order, rendered previews and extracted text, and requiring a searchable result. Blank pages are reported. Encrypted files are rejected. Signed or damaged documents can be withheld. No source file is replaced. A large batch can exceed the host timeout. Check progress with the original token before considering another selection.


## Private computers

Local execution is the default. A machine in **Hermes → Settings → Machines** is only an address book entry for this plugin. The plugin reads the machine ID, label, host, SSH username and port from the standard Hermes registry. It ignores general agent permissions, profiles and login keys. Every pairing is off until both owners opt in. Use private SSH on an existing trusted LAN or VPN. The plugin opens no SSH service and makes no changes to SSH access lists. No inbound public port is needed.


1. **Receiving owner** · Install this package in a stable, owner-controlled directory and use **Check again**. A running queue with per-sender checks is required. If this computer has no queue, use the [portable receiver](receiver/README.md) with an installed Hermes Agent and local chat model. Open **Private computers… → Receive from others** and give the sender the verified Ed25519 SSH host public key through a trusted channel. On Windows, use a standard account with its own authorized keys file.

2. **Sender** · Save the destination in Hermes Machines using a unique simple name, explicit username and numeric private IP. General agent access is unnecessary. For example, with Hermes 1.0.7, adapt `hermes machines add studio alex@10.10.10.5 --no-agent --no-test` to your own machine. Supported ranges are RFC 1918 addresses, 100.64.0.0/10 and fc00::/7. Public addresses, hostnames, proxies and loopback destinations are excluded. Use an existing private network that restricts who can reach the receiver.
3. **Sender** · Open **Private computers… → Send to a computer**, choose the saved entry and use **Create or show dedicated job key**. Give the receiver your job public key and stable private source IP as seen by the receiver. Verify and paste the receiver's host public key. Never share private keys or paste keys in chat. The job key is stored locally without a passphrase for unattended calls. Protect the sender's account and disk.
4. **Receiving owner** · Enter the sender's name, private IP and job public key. Choose allowed job types and the character limit, then **Enable or update**. Review the generated line. Add only that complete restricted line to the receiving account's SSH authorized keys. It binds the key to the sender address and the job receiver, with forwarding and interactive access disabled. Never install the bare job key. Update the line after a change in the sender address or receiver installation path. Use a dedicated account with no unrelated access where feasible.
5. **Both owners** · Enable **Run local text jobs** and the intended job types and limits for this pair. The sender selects **Enable or update** after checking the destination. The stricter limit applies. Ask **@Hermes Local Jobs** to check the named computer, then try a short nonsensitive request such as “Use studio to proofread the following sentence.” No other destination is chosen automatically. A changed destination or mismatched host key blocks connection until verified.

Only explicitly directed text jobs may leave this computer. A receiver can accept extraction of explicit fields, summaries, topic classification, version comparison, translation into English, proofreading and short drafts. The receiver defines each task. Allowed kinds constrain the instructions supplied to the model and cannot guarantee how it will interpret the source. Never send confidential text. The receiving computer and its owner can see submitted text and results. PDF files, OCR and saved copies stay local. Both owners retain control of their own computer.

**Disable now** on the receiving side invalidates that sender’s waiting jobs and previous receipts. Updating the rule also invalidates them. Running jobs may finish. Removing the matching restricted SSH line after disabling unpairs the key. Disabling sending prevents future connections from this plugin, including result retrieval. A request already sent or in flight is controlled by the receiving owner. A sender can have four outstanding jobs and 24 submissions per hour on the included worker. Keep each request ID for follow-up, check the result against the source and acknowledge only after review. No automatic resubmission or fallback is used.

## Installing on another computer


Use a desktop host that supports local standard I/O tools. The plugin expects a working `python3` command, Python 3.10 or newer on macOS and Linux, or Python 3.13 or newer with pywin32 on Windows. Tk is required for interactive settings and PDF selection. A headless receiver can run without a chat host or Tk. See the [setup guide](receiver/README.md) for runtime requirements and platform notes. Web and mobile operation are unverified.



Use **Check again** in settings for missing requirements. Install dependencies only with the owner's consent. The plugin never installs software, starts an alternate model or switches to a paid service.


* For text jobs, an existing guarded queue keeps control of its model. Otherwise, choose **Local model…** and select an installed chat model on this computer. The portable worker uses the Hermes Agent Python API. It recognizes local Ollama, LM Studio, llama.cpp and other compatible servers that list their models and implement chat completions. Raw weights alone need a local inference server. Use only servers you trust to perform inference entirely on this computer. Saving a model disables text jobs and invalidates waiting work. Start the worker and enable text jobs when ready.


* For PDFs, provide an isolated environment at `~/.local/share/hermes-local-jobs/ocr-env` with PyMuPDF and Tesseract with English data and the text-only PDF configuration. On macOS and Linux, use `bin/python3` and `bin/tesseract`. Windows uses `Scripts/python.exe`, pywin32 and `Scripts/tesseract.exe` or the standard Program Files Tesseract installation. Use a local filesystem supporting hard links for staging and output. PDFs work independently of model readiness.

* Plugin settings and receipts are local to the owner. Permissions and files never travel with the package. The host can receive tool results including requested text, file names and output paths. Do not send private documents to a chat without permission.



Run `python3 -B -m unittest discover -s tests -v` with Pillow, ReportLab, pypdf, a local OCR environment and test account permissions for temporary links. The optional encrypted loopback test requires AsyncSSH. Set `HLJ_TEST_HERMES_ROOT` to a trusted local Hermes installation to exercise its real Python API with a simulated model. Tests use temporary settings and a disposable queue. The portable tests can run separately with `python3 -IB tests/test_portable.py -v`. A successful test on one platform does not certify another.



