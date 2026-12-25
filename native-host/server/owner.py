# TIMESTAMP START 2026-12-20T09:37:22-05:00 | REVISION R005300
"""Interactive owner controls. No MCP method accepts settings updates or file names."""
import json
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server
import permissions_local as perm

DETAILS = {
    # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
    "text": "Allow text on this queue. Private jobs also need both owners to enable a pairing.",
    # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    "read": "Read the PDFs you choose for one batch. Requested page text can appear in the calling chat.",
    "save": "Allow a separate verified copy when requested. Reading must also be on. Originals stay untouched.",
}

def choose(root, save, text):
    action = "chat text and local copies" if save and text else "local copies only" if save else "chat text only"
    return list(filedialog.askopenfilenames(parent=root, title="Choose PDFs for " + action,
                                          filetypes=[("PDF documents", "*.pdf")]))

class Settings:
    def __init__(self, window):
        self.win = window
        window.title("Hermes Local Jobs")
        window.resizable(False, False)
        frame = ttk.Frame(window, padding=(24,18))
        frame.pack()
        def heading(label, size=15):
            ttk.Label(frame, text=label, font=("Helvetica Neue", size, "bold")).pack(anchor="w", pady=(6,3))
        def note(label):
            ttk.Label(frame, text=label, wraplength=535, justify="left").pack(anchor="w", pady=(0,6))
        # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        import private_ui
        import model_ui
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        title=ttk.Frame(frame)
        title.pack(fill="x",pady=(5,4))
        ttk.Label(title,text="Hermes Local Jobs",font=("Helvetica Neue",23,"bold")).pack(side="left")
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        ttk.Button(title,text="Private computers…",command=lambda:private_ui.open_window(window)).pack(side="right")
        ttk.Button(title,text="Local model…",command=lambda:model_ui.open_window(window)).pack(side="right",padx=5)
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
        note("Permissions for this account on this computer. Changes take effect immediately.")
        self.last_settings = None
        self.switches = {}
        self.values = {}
        for key, label in perm.SWITCHES.items():
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=(7,2))
            ttk.Label(row, text=label, font=("Helvetica Neue", 15, "bold")).pack(side="left")
            self.switches[key] = tk.BooleanVar()
            button = ttk.Checkbutton(row, variable=self.switches[key], text="Enabled",
                                     command=lambda k=key: self.set_value(k, self.switches[k].get()))
            button.pack(side="right")
            note(DETAILS[key])
        note(str(perm.OUTPUT))
        ttk.Separator(frame).pack(fill="x", pady=6)
        heading("Job limits")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(0,6))
        for k, label in (("chars","Input characters"),("files","PDFs per batch")):
            ttk.Label(row, text=label).pack(side="left", padx=(0,5))
            self.values[k] = tk.StringVar()
            ttk.Spinbox(row, width=6, from_=1, to=perm.LIMITS[k], textvariable=self.values[k]).pack(side="left", padx=(0,13))
        ttk.Button(row, text="Apply limits", command=self.limits).pack(side="right")
        note("Lower limits invalidate waiting jobs of that type. " + server.NOTICE)
        ttk.Separator(frame).pack(fill="x", pady=6)
        heading("Local dependencies")
        self.info = ttk.Label(frame, wraplength=535, justify="left", text="Checking…")
        self.info.pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(6,4))
        ttk.Button(row, text="Check again", command=self.refresh).pack(side="left")
        ttk.Button(row, text="Choose PDFs…", command=self.stage).pack(side="right")
        self.copy = ttk.Button(row, text="Copy batch token", command=self.copy_token)
        self.copy.pack(side="right", padx=6)
        self.copy.state(["disabled"])
        self.notice = ttk.Label(frame, text="Use a batch token only in the requesting chat.", wraplength=535)
        self.notice.pack(anchor="w")
        self.inbox = queue.SimpleQueue()
        self.sync()
        self.refresh()
        self.poll()
        window.lift()
        window.after(200, window.focus_force)

    def sync(self):
        with perm.locked() as p:
            self.last_settings = perm.public(p)
            for name, var in self.switches.items():
                var.set(bool(p[name]))
            for name, var in self.values.items():
                var.set(p[name])

    def set_value(self, key, value):
        try:
            perm.owner_change(key, value)
            self.notice.config(text=perm.SWITCHES[key] + (" is on." if value else " is off."))
        except Exception as exc:
            messagebox.showerror("Could not change permission", str(exc), parent=self.win)
        self.sync()
        self.refresh()

    def limits(self):
        try:
            values = {k:int(v.get()) for k,v in self.values.items()}
            if not all(1 <= v <= perm.LIMITS[k] for k,v in values.items()):
                raise ValueError
            for k,v in values.items():
                perm.owner_change(k,v)
            self.notice.config(text="Limits saved.")
        except ValueError:
            messagebox.showerror("Limits", "Choose 1–6000 characters and 1–12 PDFs.")
        self.sync()
        self.refresh()

    def refresh(self):
        self.sync()
        self.info.config(text="Checking…")
        def check():
            try:
                s = server.status()
                q = s.get("queue", {})
                report = [q.get("model", "Local queue unavailable") + "  ·  " +
                          ("OCR ready" if "ocr" in s else "OCR unavailable")]
                if q.get("running"):
                    report.append("A text job is running and can finish.")
                # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
                report.extend(s["requests"] or ["All local dependencies detected."])
                if not s["private_jobs"]["worker_support"]:
                    report.append("Receiving private jobs needs a local queue with per-sender checks.")
                if not s["private_jobs"]["ssh_installed"]:
                    report.append("Install OpenSSH to send private jobs.")
                # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
                self.inbox.put("\n".join(report))
            except Exception:
                self.inbox.put("Unable to check local dependencies. Please check the installation.")
        threading.Thread(target=check, daemon=True).start()

    def poll(self):
        while not self.inbox.empty():
            self.info.config(text=self.inbox.get())
        try:
            with perm.locked() as p:
                changed = perm.public(p) != self.last_settings
            if changed:
                self.refresh()
        except (OSError, perm.UserError):
            self.info.config(text="Owner settings are inaccessible. Local jobs are locked.")
        self.win.after(800, self.poll)

    def stage(self):
        try:
            self.sync()
            if not self.switches["read"].get():
                raise perm.UserError("Enable reading before selecting PDFs.")
            server.pdf_ready()
            save = self.switches["save"].get() and messagebox.askyesno("Searchable copies", "Save local copies for this batch?", parent=self.win)
            text = not save or messagebox.askyesno("Page text", "Also return page text to the calling chat?", parent=self.win)
            grant = server.selection(save, text)
            files = choose(self.win, save, text)
            if files:
                batch = server.stage(files, intent=grant)
                self.cap = batch["pdf_token"]
                self.copy.state(["!disabled"])
                self.notice.config(text=f'{len(files)} selected. Copy the token to the requesting chat within 24 hours.')
        except (OSError, perm.UserError) as exc:
            messagebox.showerror("Selection unavailable", str(exc), parent=self.win)

    def copy_token(self):
        self.win.clipboard_clear()
        self.win.clipboard_append(self.cap)
        self.notice.config(text="Batch token copied. Keep it private.")

if __name__ == "__main__":
    os.umask(0o077)
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    root = tk.Tk()
    try:
        server.host.check_windows()
    except OSError as exc:
        root.withdraw()
        messagebox.showerror("Hermes Local Jobs",str(exc),parent=root)
        raise SystemExit(1)
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    if sys.argv[1:] == ["--pick"]:
        root.withdraw()
        print(json.dumps(choose(root, *json.load(sys.stdin))))
        root.destroy()
    else:
        Settings(root)
        root.mainloop()
# TIMESTAMP END 2026-12-20T09:37:22-05:00 | REVISION R005300
