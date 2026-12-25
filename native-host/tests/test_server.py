# TIMESTAMP START 2026-12-20T09:37:22-05:00 | REVISION R005300
"""Tests use a disposable owner directory, synthetic documents and a disconnected queue."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas
from pypdf import PdfReader

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/"server"))
import server as g
import permissions_local as perm

def fixtures(root):
    scanned = root/"Field notes.pdf"
    native = root/"Index.pdf"
    images=[]
    for label in ["ORCHARD APPLES 483", "WILLOW RIVER 726"]:
        image=Image.new("RGB",(1400,700),"white")
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        font=ImageFont.truetype(next((path for path in (
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "C:/Windows/Fonts/arial.ttf","/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        ) if Path(path).is_file()),"DejaVuSans.ttf"),74)
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        draw=ImageDraw.Draw(image)
        draw.rectangle((40,50,1350,660),outline="#517e70",width=7)
        draw.text((140,245),label,fill="black",font=font)
        images.append(image)
    images[0].save(scanned,"PDF",resolution=144,save_all=True,append_images=images[1:])
    pdf=canvas.Canvas(str(native))
    for label in ("Existing text 147","Final entry 258"):
        pdf.setFont("Helvetica",24)
        pdf.drawString(60,650,label)
        pdf.showPage()
    pdf.save()
    return [scanned,native]

def rpc(name, **kw):
    return g.message({"method":"tools/call","params":{"name":name,"arguments":kw}})

class TestPlugin(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        state=self.home/".local/share/hermes-local-jobs"
        state.mkdir(mode=0o700,parents=True)
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        try:
            (state/"ocr-env").symlink_to(perm.STATE/"ocr-env",target_is_directory=True)
        except OSError:
            if os.name!="nt":
                raise
            if self._testMethodName in ("test_batch","test_output_modes","test_encrypted_invalid_blank","test_file_boundary"):
                self.skipTest("Test account cannot create a disposable simulation link.")
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        prefs=patch.multiple(perm,STATE=state, HOME=self.home, HELPER=self.home/"missing",
                             OUTPUT=self.home/"Hermes Local Jobs/Searchable PDFs")
        prefs.start()
        self.addCleanup(prefs.stop)
        self.source=self.home/"test.pdf"
        self.source.write_bytes(b"%PDF-1.3\nsample")
        self.text={"request_id":"a"*32,"kind":"classify","task":"Name the color","text":"blue sky"}

    def test_default_closed(self):
        self.assertEqual(g.status()["permissions"],dict(text=False,read=False,save=False,files=12,chars=6000))
        self.assertTrue(any("Hermes Agent" in req for req in g.status()["requests"]))
        with patch.object(g,"queue") as q, patch.object(g,"read_file") as read:
            with self.assertRaisesRegex(perm.UserError,"Blocked"):g.submit(**self.text)
            with self.assertRaisesRegex(perm.UserError,"Blocked"):g.stage([self.source])
            q.assert_not_called()
            read.assert_not_called()

    def test_no_undeclared_tools(self):
        for name,args in (("shell",{}),("hermes_open_settings",{"text":True}),
                          ("hermes_select_pdfs",{"path":"/tmp/x"}),("hermes_ocr_batch",{"pdf_token":"../x"}),
                          ("hermes_ocr_pdf",{"pdf_token":"a"*32,"first_page":1,"page_count":3}),
                          ("hermes_select_pdfs",{"return_text":True,"save":"false"})):
            self.assertTrue(rpc(name,**args)["isError"])
        # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
        self.assertEqual(len(g.TOOLS),13)
        # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302

    def test_wire_discovery(self):
        messages=[dict(id=1,method="initialize",params={"protocolVersion":"2025-06-18"}),
                  dict(method="notifications/initialized"),dict(id=2,method="tools/list")]
        wire="".join(json.dumps(m)+"\n" for m in messages)
        proc=subprocess.run([sys.executable,"-IB",str(HERE/"server/server.py")],input=wire,
                            text=True,capture_output=True,timeout=10,check=True)
        rows=[json.loads(x) for x in proc.stdout.splitlines()]
        self.assertEqual([x["id"] for x in rows],[1,2])
        self.assertEqual([x["name"] for x in rows[1]["result"]["tools"]],list(g.TOOLS))

    def test_independent_settings_and_limits(self):
        perm.owner_change("save",True)
        with self.assertRaisesRegex(perm.UserError,"Read PDFs"):g.stage([self.source],True)
        perm.owner_change("read",True)
        perm.owner_change("files",1)
        with self.assertRaises(perm.UserError):g.stage([self.source,self.home/"two.pdf"])
        perm.owner_change("text",True)
        perm.owner_change("chars",2)
        with self.assertRaisesRegex(perm.UserError,"2 characters"):g.submit(**self.text)
        perm.owner_change("save",False)
        with self.assertRaisesRegex(perm.UserError,"Save searchable"):g.stage([self.source],True)
        self.assertTrue(g.stage([self.source])["pdf_token"])

    def test_receipt(self):
        perm.owner_change("text",True)
        with patch.object(g,"queue",return_value={"paused":False,"worker":True}), patch.object(
                g,"helper",side_effect=[[{"id":"b"*20,"state":"queued"}],{"id":"b"*20,"state":"review"}]) as h:
            self.assertEqual(g.submit(**self.text)["state"],"queued")
            self.assertEqual(g.submit(**self.text)["state"],"submitted")
            self.assertEqual(h.call_count,1)
            self.assertEqual(g.result("a"*32)["state"],"review")
            with self.assertRaises(perm.UserError):g.result("c"*32)
            with self.assertRaises(perm.UserError):g.submit(**dict(self.text,text="different"))

    def test_uncertain_does_not_repeat(self):
        perm.owner_change("text",True)
        with patch.object(g,"queue",return_value={"paused":False,"worker":True}), patch.object(
                g,"helper",side_effect=perm.UserError("offline")) as h:
            with self.assertRaises(perm.UserError):g.submit(**self.text)
            self.assertEqual(g.submit(**self.text)["state"],"submission_unconfirmed")
            h.assert_called_once()

    def test_no_fallback(self):
        perm.owner_change("text",True)
        with self.assertRaisesRegex(perm.UserError,"install Hermes"):g.submit(**self.text)
        with patch.object(g,"queue",return_value={"paused":True,"worker":True}):
            with self.assertRaisesRegex(perm.UserError,"paused"):g.submit(**self.text)

    def test_changed_grants(self):
        for key in ["read","save"]:
            perm.owner_change("read",True)
            perm.owner_change("save",True)
            cap=g.stage([self.source],True)["pdf_token"]
            perm.owner_change(key,False)
            with self.assertRaisesRegex(perm.UserError,"Blocked"):g.batch(cap)
            perm.owner_change(key,True)
            with self.assertRaisesRegex(perm.UserError,"Blocked"):g.batch(cap)

    def test_file_boundary(self):
        perm.owner_change("read",True)
        link=self.home/"link.pdf"
        link.symlink_to(self.source)
        with self.assertRaises(perm.UserError):g.stage([link])
        for val in ("../test.pdf","https://example.org/test.pdf","A"*32,"/tmp/x"):
            with self.assertRaises(perm.UserError):g.batch(val)
        cap=g.stage([self.source])["pdf_token"]
        path=g.batch_path(cap)/"1.pdf"
        path.unlink()
        path.symlink_to(self.source)
        self.assertIn("error",g.batch(cap)["files"][0])
        self.assertTrue(self.source.exists())
        g.forget_pdf(cap)
        self.assertTrue(self.source.exists())

    def test_expiry_and_malformed_preferences(self):
        perm.owner_change("read",True)
        cap=g.stage([self.source])["pdf_token"]
        with patch.object(time,"time",return_value=time.time()+86401):
            with self.assertRaisesRegex(perm.UserError,"expired"):g.batch(cap)
        (perm.STATE/"permissions.json").write_text('{"text":true}')
        with self.assertRaises(perm.UserError):g.submit(**self.text)

    def test_batch(self):
        docs=fixtures(self.home)
        before=[f.read_bytes() for f in docs]
        self.assertFalse(PdfReader(docs[0]).pages[0].extract_text().strip())
        for key in ("read","save"):perm.owner_change(key,True)
        cap=g.stage(docs,True,True)["pdf_token"]
        result=g.batch(cap)
        self.assertEqual(result["state"],"complete",result)
        self.assertEqual(result,g.batch(cap))
        self.assertEqual([r["ocr_pages"] for r in result["files"]],[[1,2],[]])
        self.assertEqual([f.read_bytes() for f in docs],before)
        self.assertEqual(len(list(perm.OUTPUT.iterdir())),2)
        for i,row in enumerate(result["files"]):
            out=Path(row["saved_to"])
            self.assertEqual(out.parent,perm.OUTPUT)
            self.assertEqual(out.stat().st_mode & 0o777,0o600)
            doc=PdfReader(out)
            self.assertEqual(len(doc.pages),2)
            for page,word in zip(doc.pages,[["APPLES","WILLOW"],["Existing","Final"]][i]):
                self.assertIn(word,page.extract_text())
            self.assertEqual([r["page"] for r in g.pages(cap,i+1,1,3)["pages"]],[1,2])
        self.assertEqual(Path(result["files"][1]["saved_to"]).read_bytes(),before[1])
        perm.owner_change("read",False)
        with self.assertRaises(perm.UserError):g.pages(cap,1,1,1)

    def test_output_modes(self):
        doc=fixtures(self.home)[1]
        perm.owner_change("read",True)
        cap=g.stage([doc])["pdf_token"]
        self.assertIn("Existing",g.ocr(cap,1,1)["pages"][0]["text"])
        self.assertFalse(perm.OUTPUT.exists())
        perm.owner_change("save",True)
        cap=g.stage([doc],True,False)["pdf_token"]
        self.assertNotIn("pages",g.batch(cap)["files"][0])
        with self.assertRaises(perm.UserError):g.pages(cap,1,1,1)

    def test_encrypted_invalid_blank(self):
        for key in ("read","save"):perm.owner_change(key,True)
        encrypted=self.home/"encrypted.pdf"
        blank=self.home/"blank.pdf"
        for path,pw in [(encrypted,"test"),(blank,None)]:
            pdf=canvas.Canvas(str(path),encrypt=pw)
            pdf.showPage()
            pdf.save()
        cap=g.stage([encrypted,blank,self.source],True,False)["pdf_token"]
        result=g.batch(cap)
        self.assertEqual(result["state"],"with_errors")
        self.assertIn("Encrypted",result["files"][0]["error"])
        self.assertIn("No searchable",result["files"][1]["error"])
        self.assertFalse(perm.OUTPUT.exists())

if __name__=="__main__":
    unittest.main()
# TIMESTAMP END 2026-12-20T09:37:22-05:00 | REVISION R005300
