# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
"""Local-only owner model panel and foreground worker. No settings method in MCP."""
from pathlib import Path
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog,ttk
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent/"receiver")]
import local_model as lm
import permissions_local as p

def note(frame,text):
    ttk.Label(frame,text=text,wraplength=550,justify="left").pack(anchor="w",pady=4)

def worker_window():
    import portable
    root=tk.Tk()
    root.title("Hermes Local Jobs · Worker")
    frame=ttk.Frame(root,padding=22)
    frame.pack()
    label=tk.StringVar(value="Checking Hermes and the selected local model…")
    ttk.Label(frame,textvariable=label,wraplength=460,justify="left").pack(anchor="w")
    note(frame,"Keep this window open for jobs. You can close the settings screen. A running job can finish after you press Stop.")
    messages=queue.SimpleQueue()
    def run():
        try:
            portable.serve()
            messages.put("Worker stopped.")
        except (OSError,p.UserError,ValueError) as exc:
            messages.put(str(exc))
        except Exception:
            messages.put("Worker could not start. Check the local installation and dependencies.")
    thread=threading.Thread(target=run)
    def stop():
        portable.w.STOP.set()
        button.state(["disabled"])
        label.set("Stopping after the current job…")
    button=ttk.Button(frame,text="Stop worker",command=stop)
    button.pack(anchor="w",pady=10)
    root.protocol("WM_DELETE_WINDOW",stop)
    def poll():
        if not messages.empty():
            label.set(messages.get())
            button.configure(text="Close",command=root.destroy)
            button.state(["!disabled"])
            root.protocol("WM_DELETE_WINDOW",root.destroy)
            return
        if not portable.w.STOP.is_set() and portable.w.DB is not None:
            label.set("Worker active  ·  "+portable.w.MODEL)
        root.after(600,poll)
    thread.start()
    poll()
    root.mainloop()

def open_window(parent):
    win=tk.Toplevel(parent)
    win.title("Local model · Hermes Local Jobs")
    f=ttk.Frame(win,padding=20)
    f.pack(fill="both",expand=True)
    ttk.Label(f,text="Local model",font=("TkDefaultFont",19,"bold")).pack(anchor="w")
    if lm.existing():
        note(f,"Your existing Hermes queue controls its model. To protect pending work, this computer uses that queue and keeps its current setup.")
        note(f,"On a computer without a queue, open Local model to choose from its installed models and start a portable worker.")
        ttk.Button(f,text="Done",command=win.destroy).pack(anchor="e")
        return
    note(f,"Use this computer’s trusted Hermes installation. Only the selected model on 127.0.0.1 can receive jobs. If it stops, work waits or fails.")
    try:
        spec=lm.config()
    except p.UserError:
        spec={}
    try:
        initial=lm.installation(spec.get("root"))["root"]
    except p.UserError:
        initial=spec.get("root","")
    folder=tk.StringVar(value=initial)
    engine=tk.StringVar(value=spec.get("engine","Ollama"))
    port=tk.StringVar(value=str(spec.get("port",lm.ENGINES[engine.get()]) or ""))
    model=tk.StringVar(value=spec.get("model",""))
    confirmed=tk.BooleanVar(value=False)
    status=tk.StringVar(value="Saved model · "+model.get() if spec else "Select a runtime and list its local models.")
    def row(name):
        block=ttk.Frame(f)
        block.pack(fill="x",pady=5)
        ttk.Label(block,text=name,width=16).pack(side="left")
        return block
    block=row("Hermes folder")
    ttk.Entry(block,textvariable=folder,width=36,state="readonly").pack(side="left",expand=True,fill="x")
    def browse():
        path=filedialog.askdirectory(parent=win,title="Choose your trusted Hermes Agent installation or agent-payload folder")
        if path:
            folder.set(path)
            confirmed.set(False)
    ttk.Button(block,text="Locate…",command=browse).pack(side="right")
    block=row("Local runtime")
    choice=ttk.Combobox(block,values=list(lm.ENGINES),textvariable=engine,state="readonly",width=20)
    choice.pack(side="left")
    ttk.Label(block,text="Port").pack(side="left",padx=6)
    entry=ttk.Entry(block,textvariable=port,width=8)
    entry.pack(side="left")
    block=row("Model")
    models=ttk.Combobox(block,textvariable=model,state="readonly",width=34)
    models.pack(side="left",expand=True,fill="x")
    def changed(*_):
        confirmed.set(False)
        model.set("")
        models["values"]=[]
    def runtime(*_):
        port.set(str(lm.ENGINES[engine.get()] or ""))
        entry.config(state="normal" if port.get() else "disabled")
    port.trace_add("write",changed)
    choice.bind("<<ComboboxSelected>>",runtime)
    models.bind("<<ComboboxSelected>>",lambda *_:confirmed.set(False))
    if not port.get():
        entry.config(state="disabled")
    inbox=queue.SimpleQueue()
    def action(save):
        try:
            number=int(port.get() or 0)
        except ValueError:
            status.set("Enter a port number.")
            return
        args=(engine.get(),number,model.get(),folder.get(),confirmed.get())
        if save and (not args[2] or not args[3] or not args[4]):
            status.set("Choose your Hermes folder, select a model and confirm local operation first.")
            return
        for widget in (scan,apply,start):
            widget.state(["disabled"])
        status.set("Checking the local model and dependencies…")
        def run():
            try:
                if save:
                    lm.configure(*args)
                    inbox.put(("saved",args))
                else:
                    inbox.put(("list",(args,list(lm.catalog(*args[:2])))))
            except p.UserError as exc:
                inbox.put(("error",str(exc)))
            except Exception:
                inbox.put(("error","Check your local server, Hermes installation and file permissions."))
        threading.Thread(target=run,daemon=True).start()
    scan=ttk.Button(block,text="List models",command=lambda:action(False))
    scan.pack(side="right")
    note(f,"Only choose a server you trust. A local address alone cannot prove the server keeps text on this device. Disable any cloud forwarding in that server.")
    ttk.Checkbutton(f,text="I trust this installation and confirm the server runs locally without cloud forwarding.",variable=confirmed).pack(anchor="w",pady=5)
    note(f,"Stop the worker before saving. Saving turns off Run local text jobs and invalidates queued work. Turn it back on when ready. Start worker uses the saved selection.")
    bar=ttk.Frame(f)
    bar.pack(fill="x",pady=8)
    apply=ttk.Button(bar,text="Save selection",command=lambda:action(True))
    apply.pack(side="left")
    def launch():
        try:
            name=lm.config()["model"]
            subprocess.Popen([sys.executable,"-IB",str(Path(__file__).resolve()),"--worker"],
                             stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            status.set("Opening the worker window for "+name+". Check its startup status.")
        except (OSError,p.UserError) as exc:
            status.set(str(exc))
    start=ttk.Button(bar,text="Start worker",command=launch)
    start.pack(side="right")
    ttk.Label(f,textvariable=status,wraplength=540,justify="left").pack(anchor="w")
    def poll():
        if not inbox.empty():
            kind,result=inbox.get()
            for widget in (scan,apply,start):
                widget.state(["!disabled"])
            if kind=="list":
                args,names=result
                if (engine.get(),port.get())==(args[0],str(args[1] or "")):
                    models["values"]=names
                    model.set("")
                    confirmed.set(False)
                    status.set("Select one of the listed models.")
                else:
                    status.set("Runtime changed. List models again.")
            elif kind=="saved":
                status.set("Saved "+result[2]+". Start the worker, then enable Run local text jobs.")
            else:
                status.set(result)
        win.after(250,poll)
    poll()

if __name__=="__main__" and sys.argv[1:]==["--worker"]:
    os.umask(0o077)
    worker_window()
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
