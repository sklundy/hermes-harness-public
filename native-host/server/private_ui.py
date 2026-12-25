# TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
"""Local-only pairing UI. Keys, addresses and policy changes are never MCP arguments."""
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk
import private_jobs as jobs
import permissions_local as perm

def note(parent, text):
    ttk.Label(parent,text=text,wraplength=560,justify="left").pack(anchor="w",pady=4)

def line(parent, caption, value, readonly=False):
    frame=ttk.Frame(parent)
    frame.pack(fill="x",pady=3)
    ttk.Label(frame,text=caption,width=20).pack(side="left")
    entry=ttk.Entry(frame,textvariable=value,width=40,state="readonly" if readonly else "normal")
    entry.pack(side="left",fill="x",expand=True)
    return entry

def guarded(win,fn):
    def run(*_):
        try:
            return fn()
        except perm.UserError as exc:
            messagebox.showerror("Private computers",str(exc),parent=win)
        except Exception:
            messagebox.showerror("Private computers","Could not read local dependencies or save pairing settings. Check permissions and OpenSSH.",parent=win)
    return run

class Pairing:
    def __init__(self, notebook, incoming):
        self.group="incoming" if incoming else "outgoing"
        self.inbound=incoming
        f=self.frame=ttk.Frame(notebook,padding=(16,12))
        notebook.add(f,text="Receive from others" if incoming else "Send to a computer")
        self.key=None
        self.target=None
        self.name=tk.StringVar()
        self.address=tk.StringVar()
        self.pub=tk.StringVar()
        self.host=tk.StringVar()
        self.chars=tk.StringVar(value="2000")
        self.grants={k:tk.BooleanVar() for k in jobs.TASKS}
        self.status=tk.StringVar()
        if incoming:
            note(f,"Pair each sender separately. Use an existing private SSH service. The sender needs a dedicated job key and a stable private IP.")
        else:
            note(f,"Choose an SSH entry saved in Hermes → Settings → Machines. Use a private IP and explicit username. No Hermes login key or general agent access is needed.")
        top=ttk.Frame(f)
        top.pack(fill="x",pady=4)
        self.combo=ttk.Combobox(top,state="readonly",width=46)
        self.combo.pack(side="left",fill="x",expand=True)
        self.combo.bind("<<ComboboxSelected>>",guarded(f,self.select))
        ttk.Button(top,text="Reload",command=guarded(f,self.reload)).pack(side="right")
        if incoming:
            line(f,"Sender name",self.name)
            line(f,"Sender private IP",self.address)
            line(f,"Sender public key",self.pub)
            note(f,"Give the sender this computer’s SSH host public key through a trusted channel. Never share the private key.")
            # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
            import os
            hostpath=(Path(os.environ.get("ProgramData","C:/ProgramData"))/"ssh/ssh_host_ed25519_key.pub"
                      if jobs.host.WIN else Path("/etc/ssh/ssh_host_ed25519_key.pub"))
            # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
            try:
                self.host.set(jobs.public_key(perm.read_file(hostpath,4096,False).decode()))
            except (perm.UserError,OSError,ValueError):
                self.host.set("Ask the SSH owner for the Ed25519 host public key.")
            line(f,"Host public key",self.host,True)
        else:
            line(f,"Destination",self.address,True)
            ttk.Button(f,text="Create or show dedicated job key",command=guarded(f,self.create)).pack(anchor="w")
            line(f,"My job public key",self.pub,True)
            note(f,"Give this job public key to the receiving owner. Paste their verified SSH host public key below. Keep keys out of chat.")
            line(f,"Host public key",self.host)
        ttk.Separator(f).pack(fill="x",pady=6)
        note(f,"Allowed text jobs for this computer only")
        checks=ttk.Frame(f)
        checks.pack(fill="x")
        for n,(k,var) in enumerate(self.grants.items()):
            ttk.Checkbutton(checks,text="Translate to English" if k=="translate" else k.title(),
                            variable=var).grid(row=n//4,column=n%4,sticky="w",padx=(0,14),pady=2)
        line(f,"Max characters",self.chars)
        control=ttk.Frame(f)
        control.pack(fill="x",pady=6)
        ttk.Button(control,text="Enable or update",command=guarded(f,self.enable)).pack(side="left")
        ttk.Button(control,text="Disable now",command=guarded(f,self.disable)).pack(side="left",padx=6)
        if incoming:
            ttk.Button(control,text="Show restricted SSH line",command=guarded(f,self.show_line)).pack(side="right")
        ttk.Label(f,textvariable=self.status,wraplength=555,justify="left").pack(anchor="w",pady=4)
        note(f,("Changing acceptance rules blocks this sender’s queued work and old receipts. Running jobs may finish. Remove the matching SSH line to unpair permanently."
                if incoming else "Turning sending off stops future connections here. The receiving owner controls work already delivered. No automatic retry, redirection or PDF transfer."))
        self.reload()

    def reload(self):
        with perm.locked():
            rules=jobs.read_rules(self.group)
            if self.inbound:
                self.options=[None]+list(rules)
                names=["Pair a new sender"]+[rules[k]["label"]+" · "+k[:8] for k in rules]
            else:
                self.targets=jobs.machines()
                self.options=list(dict.fromkeys([*self.targets,*rules]))
                names=[(self.targets[k]["label"] if k in self.targets else "Missing machine")+" · "+k[:8] for k in self.options]
        self.combo["values"]=names
        if names:
            self.combo.current(self.options.index(self.key) if self.key in self.options else 0)
        else:
            self.combo.set("")
        self.select()

    def select(self):
        index=self.combo.current()
        self.key=self.options[index] if index>=0 else None
        with perm.locked():
            r=jobs.read_rules(self.group).get(self.key,{})
        for k,v in self.grants.items():
            v.set(k in r.get("kinds",[]))
        self.chars.set(str(r.get("chars",2000)))
        self.pub.set(r.get("public",""))
        if self.inbound:
            self.name.set(r.get("label",""))
            self.address.set(r.get("source",""))
        else:
            self.target=self.targets.get(self.key)
            t=self.target or {}
            self.address.set(f'{t["user"]} @ {t["host"]} · port {t["port"]}' if t else "")
            self.host.set(r.get("host_key","") if self.target==r.get("target") else "")
            if not self.target:
                self.status.set("No matching private SSH machine. Add one in Hermes Machines, then reload.")
                return
            if r and r["target"]!=self.target:
                self.status.set("Destination changed. Disabled until you verify the new host key and update.")
                return
        self.status.set("Enabled for this pair. Both owners must also turn on Run local text jobs." if r.get("grant") else
                        "Off. Select allowed jobs and enable this pair. Both computers require Run local text jobs.")

    def create(self):
        if not self.key or not self.target:
            raise perm.UserError("Add a private SSH machine in Hermes first.")
        self.pub.set(jobs.make_identity(self.key))
        self.status.set("Job public key ready. Verify the host key with the receiver before enabling.")

    def enable(self):
        kinds=[k for k,v in self.grants.items() if v.get()]
        try:
            limit=int(self.chars.get())
        except ValueError:
            raise perm.UserError("Use a whole number of characters.")
        jobs.check_scope(kinds,limit)
        if self.inbound:
            import server
            if server.queue().get("peer_guard")!=1:
                raise perm.UserError("A receiver with per-sender permission checks is required. See receiver/README.md.")
            if self.key and jobs.digest(jobs.public_key(self.pub.get()))[:32]!=self.key:
                raise perm.UserError("To change keys, disable this pairing and choose Pair a new sender.")
            self.key=jobs.incoming(self.name.get(),self.pub.get(),self.address.get(),kinds,limit,True)
        else:
            if not self.target or not self.key:
                raise perm.UserError("Choose a saved Hermes computer first.")
            jobs.outgoing(self.key,self.target,self.host.get(),kinds,limit)
        self.reload()
        if self.inbound:
            self.show_line()

    def disable(self):
        if self.key:
            jobs.disable(self.group,self.key)
        self.reload()

    def show_line(self):
        if not self.key:
            raise perm.UserError("Select a paired sender first.")
        text=jobs.restricted_line(self.key)
        dialog=tk.Toplevel(self.frame)
        dialog.title("Job-only SSH access")
        f=ttk.Frame(dialog,padding=18)
        f.pack()
        note(f,"The receiving owner must add this complete line to their SSH authorized_keys file once. Keep all restrictions. Never install the bare job key. Review the sender’s public key and address first.")
        widget=tk.Text(f,width=64,height=7,wrap="char")
        widget.insert("1.0",text)
        widget.config(state="disabled")
        widget.pack()
        def copy():
            dialog.clipboard_clear()
            dialog.clipboard_append(text)
            button.configure(text="Restricted line copied")
        button=ttk.Button(f,text="Copy restricted line",command=copy)
        button.pack(anchor="w",pady=6)
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        note(f,"Use a stable installation path. Refresh this line after an installation path or sender address change. No SSH settings have been changed automatically.")
        if jobs.host.WIN:
            note(f,"Use a standard Windows account and its own authorized_keys. Do not use a shared administrators key file.")
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304

def open_window(root):
    win=tk.Toplevel(root)
    win.title("Private computers · Hermes Local Jobs")
    wrapper=ttk.Frame(win,padding=14)
    wrapper.pack(fill="both",expand=True)
    note(wrapper,"Private text jobs only. Adding a machine to Hermes does not authorize jobs. Each owner enables individual connections.")
    tabs=ttk.Notebook(wrapper)
    tabs.pack(fill="both",expand=True)
    for incoming in (False,True):
        guarded(win,lambda flag=incoming: Pairing(tabs,flag))()
    win.lift()
# TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
