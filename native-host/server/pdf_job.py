# TIMESTAMP START 2026-12-20T09:37:22-05:00 | REVISION R005300
"""Local worker. It consumes only a claimed batch and never opens the originals."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import permissions_local as perm
from permissions_local import UserError, locked, check_pdf, new_file, private_dir, read_file, token

def runtime():
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    if os.name=="nt":
        env=perm.STATE/"ocr-env"/"Scripts"
        exe=env/"tesseract.exe"
        if not exe.is_file():
            exe=Path(os.environ.get("ProgramFiles","C:/Program Files"))/"Tesseract-OCR/tesseract.exe"
        return env/"python.exe",exe
    env = perm.STATE / "ocr-env" / "bin"
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    return env / "python3", env / "tesseract"

def probe():
    import pymupdf
    _, tess = runtime()
    langs = subprocess.run([str(tess), "--list-langs"], capture_output=True, timeout=8, check=True)
    if b"eng" not in langs.stdout.splitlines():
        raise UserError("Install English language data for Tesseract.")
    return {"PyMuPDF": pymupdf.__version__, "Tesseract": "English installed"}

def fingerprint(page):
    scale = min(1, 900 / max(page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    return (page.rect, page.rotation, hashlib.sha256(pix.samples_mv).digest())

def recognized(page, save):
    # Use the displayed rotation for OCR. Map its invisible text back into the original page.
    r = page.rect
    if min(r.width, r.height) < 1 or max(r.width, r.height) > 18000:
        raise UserError("Page dimensions out of range.")
    scale = min(4, 2800 / max(r.width, r.height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, annots=False)
    cmd = [str(runtime()[1]), "stdin", "stdout", "-l", "eng", "--dpi", str(max(70, round(72*scale))),
           "-c", "textonly_pdf=1", "pdf"]
    rec = subprocess.run(cmd, input=pix.tobytes("png"), capture_output=True, timeout=50)
    if rec.returncode or not rec.stdout.startswith(b"%PDF-"):
        raise UserError("Tesseract failed. Check the English data and OCR installation.")
    with fitz.open(stream=rec.stdout, filetype="pdf") as layer:
        text = layer[0].get_text().strip()
        if save and text:
            rotation = page.rotation
            page.set_rotation(0)
            try:
                page.show_pdf_page(page.rect, layer, 0, rotate=rotation, keep_proportion=False, overlay=True)
            finally:
                page.set_rotation(rotation)
        return text

def normalized(s):
    return re.sub(r"\s+", "", s)

def verify(doc, expected, before):
    if not doc.is_pdf or doc.needs_pass or len(doc) != len(expected):
        raise UserError("Could not verify the reopened PDF or its page count.")
    found = 0
    for n, page in enumerate(doc):
        if fingerprint(page) != before[n]:
            raise UserError(f"Page {n+1} changed appearance. Copy withheld.")
        content = normalized(page.get_text())
        if content != normalized(expected[n]["text"]):
            raise UserError(f"Searchable text did not match on page {n+1}.")
        found += bool(content)
    if not found:
        raise UserError("No searchable text detected. No copy saved.")
    return found

def save_verified(source, doc, changed, expected, before, label, job, folder):
    # Stage privately, reopen from disk and link the verified file without clobbering.
    with locked() as p:
        check_pdf(p, job)
    data = doc.tobytes(garbage=0, deflate=False) if changed else source
    stage = folder / "candidate.pdf"
    new_file(stage, data)
    try:
        with fitz.open(stage) as reopened:
            count = verify(reopened, expected, before)
        with locked() as p:
            check_pdf(p, job)
            private_dir(perm.OUTPUT.parent)
            out = private_dir(perm.OUTPUT)
            stem = re.sub(r"[^\w .()-]", "_", Path(label).stem).strip(". ")[:48] or "Document"
            target = out / (stem + " – searchable " + os.urandom(8).hex() + ".pdf")
            # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
            if os.name=="nt":
                os.link(stage,target)
            else:
                os.link(stage,target,follow_symlinks=False)
            # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        return {"saved_to": str(target), "verified_pages": len(expected), "searchable_pages": count}
    finally:
        stage.unlink(missing_ok=True)

def document(source, label, job, folder, index):
    with fitz.open(stream=source, filetype="pdf") as doc:
        if doc.needs_pass or doc.is_encrypted or doc.xref_get_key(-1, "Encrypt")[0] != "null":
            raise UserError("Encrypted PDFs are unsupported.")
        if not doc.is_pdf or not 1 <= len(doc) <= 200:
            raise UserError("Select a PDF with 1–200 pages.")
        if job["save"] and (doc.get_sigflags() > 0 or doc.is_repaired):
            raise UserError("Signed or damaged PDF. Searchable copy withheld.")
        records, before = [], []
        changes = False
        for n, page in enumerate(doc, 1):
            with locked() as p:
                check_pdf(p, job)
            if job["save"]:
                before.append(fingerprint(page))
            text = page.get_text().strip()
            origin = "embedded"
            if not text:
                text = recognized(page, job["save"])
                changes |= bool(text)
                origin = "ocr" if text else "no text detected"
            if len(text) > 100000:
                raise UserError(f"Text limit exceeded on page {n}.")
            records.append({"page": n, "source": origin, "text": text})
        result = {"file": index, "name": label, "total_pages": len(doc),
                  "ocr_pages": [r["page"] for r in records if r["source"] == "ocr"],
                  "no_text_pages": [r["page"] for r in records if not r["text"]]}
        if job["save"]:
            try:
                result.update(save_verified(source, doc, changes, records, before, label, job, folder))
            except UserError as exc:
                if not job["return_text"]:
                    raise
                result["save_error"] = str(exc)
        if job["return_text"]:
            with locked() as p:
                check_pdf(p, job)
                for rec in records:
                    new_file(folder / f'{index}-{rec["page"]}.json', json.dumps(rec, ensure_ascii=False).encode())
        return result

def process(cap):
    folder = perm.STATE / "batches" / token(cap)
    with locked() as p:
        private_dir(perm.STATE / "batches")
        private_dir(folder)
        job = json.loads(read_file(folder / "claimed.json", 32768))
        check_pdf(p, job)
        new_file(folder / "started", b"1")
    results = []
    for i, item in enumerate(job["files"], 1):
        path = folder / f"{i}.pdf"
        try:
            with locked() as p:
                check_pdf(p, job)
                if time.time() >= job["expires"]:
                    raise UserError("Selection expired.")
                data = read_file(path, 20*1024*1024)
                if hashlib.sha256(data).hexdigest() != item["hash"]:
                    raise UserError("Selected file changed.")
            results.append(document(data, item["name"], job, folder, i))
        except UserError as exc:
            results.append({"file": i, "error": str(exc)})
        except Exception:
            results.append({"file": i, "error": "Failed to read, process or verify this PDF locally."})
        finally:
            path.unlink(missing_ok=True)
        perm.atomic_json(folder / "progress.json", results)
    return results

if __name__ == "__main__":
    try:
        import pymupdf as fitz
        if sys.argv[1:] == ["--check"]:
            reply = probe()
        else:
            reply = process(sys.stdin.read(33))
        print(json.dumps(reply))
    except ModuleNotFoundError:
        print(json.dumps({"error": "Please install PyMuPDF in the local OCR environment."}))
    except UserError as exc:
        print(json.dumps({"error": str(exc)}))
    except Exception:
        print(json.dumps({"error": "Local PDF worker unavailable. Check the OCR environment and Tesseract."}))
# TIMESTAMP END 2026-12-20T09:37:22-05:00 | REVISION R005300
