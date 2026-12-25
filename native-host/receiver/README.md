
# Use this computer’s own Hermes model

The receiving computer runs Hermes Agent and a local text-generation server. Its owner controls the model, accepted senders, permitted tasks and input size. The sending computer needs no access to its files. Pairing is optional. The same worker can run jobs for the local plugin alone.

## Before setup

Keep the extracted package in a stable directory writable only by the owner. If there is already a `hermes-handoff` helper or local queue socket, that queue stays in control. The portable worker refuses to compete with it. Use the existing queue’s configuration for model changes. The older Apple silicon starter remains available separately with `--inkling --start` for the specific Inkling 2 Mini GGUF and Metal engine it supports.

| Computer | Plugin and receiver prerequisites |
| --- | --- |
| macOS or Linux | Python 3.10 or newer with SQLite. Install Tk for the settings screen. Use a regular user account. |
| Windows | Python 3.13 or newer with SQLite, Tk for the screen, and pywin32 in the same interpreter. Use a standard account and a private directory on a fixed local NTFS drive. The worker rejects reparse points and broadly readable private state. |
| All | A trusted Hermes Agent installation with its Python environment and compatible AIAgent API. Start your local model server on 127.0.0.1. OpenSSH is required only for private pairing. The Hermes-managed llama.cpp option additionally requires psutil in the plugin Python. |

Use `python3 -IB receiver/setup.py` to check prerequisites. On Windows, substitute `py -3.13` for `python3` in these examples if needed. Test imports with `py -3.13 -IB -c "import tkinter, win32security, win32file, win32api"`. Install missing components only with the owner’s consent, in an environment accessible under isolated Python mode. A chat host using this plugin’s bundled manifest also needs `python3` on its own PATH. A receiver alone does not need Codex or a second plugin installation.

## Select a local model

1. Open **Hermes Local Jobs → Local model…** or run `python3 -IB server/owner.py`. Check the detected folder. Use **Locate…** to choose the installed Hermes Agent folder, desktop agent-payload directory or packaged Python environment. It must contain the installed agent code and its venv. Choose only a trusted installation because the worker runs that copy of Hermes.
2. Choose a runtime, confirm the port, click **List models** and choose the exact model. Use a local chat model capable of following instructions. Embedding models and unserved weight files cannot run text jobs.
3. Confirm that this server runs locally without forwarding prompts and click **Save selection**. Saving a model turns off **Run local text jobs** and invalidates queued jobs. A running worker must be stopped first.
4. Click **Start worker**. Keep its worker window open. Turn on **Run local text jobs** when ready. Use **Check again** to see readiness. For remote use, complete [private pairing](../README.md#private-computers) independently on both computers. Disabling the receiving grant blocks new and waiting jobs. A running job may finish.
5. To test, ask for the identifier in “Lot A39.” Check that the result is A39, that the worker reports your chosen model and that no action tools ran. Review the output before use. To clear a reviewed portable local result, run `python3 -IB receiver/setup.py --review JOB_ID`. Private jobs use their own sender-bound review tool.

| Runtime | Discovery and selection |
| --- | --- |
| Hermes llama.cpp | Uses the active Hermes local runtime record and its own protected key after verifying the process and listening port. Available only with a supported native runtime layout. |
| Ollama | Port 11434 by default. Uses locally listed tags, artifact digests and model details. Enable [local-only mode](https://docs.ollama.com/faq) and use a downloaded completion model. |
| LM Studio | Start the [local server](https://lmstudio.ai/docs/developer/core/server) on port 1234 or your chosen local port. |
| llama.cpp | Use your local llama-server port, normally 8080. |
| Other local | Enter a port from 1024 to 65535 for a server with OpenAI-compatible model listing and chat completions. Examples include compatible vLLM and MLX servers. |

The worker sends model calls to numeric loopback only. Servers must expose `GET /v1/models` or the supported Ollama catalog, and `POST /v1/chat/completions` with JSON or server-sent events. Apart from the verified Hermes-managed runtime, servers must work without a private API token. Servers that need custom paths, cloud credentials or remote providers are unsupported. The plugin never downloads weights, starts a paid model or chooses an alternate provider. Missing models block work. Ollama digest changes also require reselection. Other servers can reuse a model ID for different weights. The plugin cannot verify what a third-party service does behind a local address. Use only trusted servers with cloud forwarding disabled.

## Headless receiver

Run the following from the extracted package as the receiving owner. For the third command replace MODEL_ID with the exact listed model and use the confirmation flag only after verifying local-only inference.

```text
python3 -IB receiver/setup.py
python3 -IB receiver/setup.py --engine Ollama --models
python3 -IB receiver/setup.py --engine Ollama --select MODEL_ID --confirm-local
python3 -IB receiver/setup.py --start
```

For a nonstandard installation add `--hermes-root` and the trusted installation folder to the check and selection commands. Use `--port` to override a runtime’s port. Leave the worker terminal open. In another owner terminal, use `python3 -IB receiver/setup.py --text on` when ready and `--text off` to revoke text jobs. Control-C stops the foreground worker. If interrupted, eligible unfinished work may be retried on restart.

For private reception only, obtain the dedicated sender public key and exact private source address through a trusted channel. Adapt this example before use.

```text
python3 -IB receiver/setup.py --receive studio --sender-ip 10.10.10.7 --job-public-key "ssh-ed25519 PUBLIC_KEY" --kinds extract proofread --characters 1500
```

Review the restricted line before adding it to the receiving account’s SSH authorized keys. Never add an unrestricted key. Use `--list-senders` to get the sender ID and `--disable-sender ID` to revoke access. Remove the restricted line to unpair. Changing a key requires disabling the old one. Keep SSH private to a trusted LAN or VPN. The plugin does not enable SSH or change firewall settings.

For Windows OpenSSH, use a [standard user’s authorized keys](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement), the default command shell and stable, simple paths for the Python executable and receiver. If short paths are unavailable, use paths without spaces. Do not use the shared administrator key file. If the host cannot enforce the restricted command, leave pairing disabled. Windows host public keys normally reside under ProgramData in the ssh folder.

## Verification

Run `python3 -IB tests/test_portable.py -v` for checks using a disposable queue and a loopback model simulator. Use `py -3.13 -IB tests/test_portable.py -v` on Windows. The optional installed-agent test additionally requires the HLJ_TEST_HERMES_ROOT environment variable pointing at the trusted Hermes installation. macOS testing included the actual Hermes API with simulated model responses. Native Windows, native Linux and physical two-computer operation still require validation on those systems.

