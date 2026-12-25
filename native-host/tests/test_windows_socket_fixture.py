# TIMESTAMP START 2026-12-24T19:43:11-05:00 | REVISION R000139
"""Actual Windows synthetic authenticated IPC and Job Object STOP. No model."""
import json,os,secrets,socket,sys,tempfile,time,unittest
from pathlib import Path
HOST=Path(__file__).resolve().parents[1];CORE=HOST.parent/"core"
sys.path[:0]=[str(CORE),str(HOST/"server")]
import permissions_local as perm
import host
from socket_frames import send_frame,receive_frame,authenticate_ready
from windows_job import _Job,_supported
CHILD=r"""import json,pathlib,secrets,socket,sys,time
root=pathlib.Path(sys.argv[1]); config=json.loads((root/'fixture.json').read_bytes()); sys.path.insert(0,config['core'])
from socket_frames import send_frame,receive_frame
nonce=secrets.token_hex(32)
with socket.create_connection(('127.0.0.1',config['port']),timeout=5) as sock:
    send_frame(sock,dict(ready=True,token=config['token'],nonce=nonce),time.monotonic()+5)
    permit=receive_frame(sock,time.monotonic()+20)
    if permit!={'permit':'invoke','nonce':nonce}:raise ValueError('wrong fixture permit')
    with (root/'effect').open('xb') as f:f.write(b'synthetic effect')
    send_frame(sock,dict(status='done',nonce=nonce),time.monotonic()+5)
"""
@unittest.skipUnless(_supported(),"Native Windows x64 fixture only")
class WindowsSocketFixture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=perm.private_dir(Path(self.tmp.name)/"owner-only")
        self.assertTrue(host.protected(self.root,self.root.lstat()))
        self.listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM);self.addCleanup(self.listener.close)
        self.listener.bind(("127.0.0.1",0));self.listener.listen(1);self.listener.settimeout(8)
        self.token=secrets.token_hex(32)
        perm.new_file(self.root/"fixture.json",json.dumps(dict(core=str(CORE),port=self.listener.getsockname()[1],token=self.token)).encode())
        self.job=_Job(self.root,CHILD);self.addCleanup(self.job.close)
        self.conn,_=self.listener.accept();self.addCleanup(self.conn.close)
        self.frame=receive_frame(self.conn,time.monotonic()+5)
    def test_positive_exact_permit(self):
        nonce=authenticate_ready(self.frame,self.token)
        send_frame(self.conn,dict(permit="invoke",nonce=nonce),time.monotonic()+3)
        self.assertEqual(receive_frame(self.conn,time.monotonic()+5),dict(status="done",nonce=nonce))
        self.job.await_empty(5);self.assertEqual(self.job.exit_code(),0)
        self.assertEqual((self.root/"effect").read_bytes(),b"synthetic effect")
    def test_pre_permit_stop(self):
        authenticate_ready(self.frame,self.token);self.assertFalse((self.root/"effect").exists())
        self.job.close();self.assertTrue(self.job.closed);self.assertFalse((self.root/"effect").exists())
    def test_wrong_auth_no_permit(self):
        with self.assertRaises(ValueError):authenticate_ready(self.frame,"0"*64)
        self.job.close();self.assertFalse((self.root/"effect").exists())
if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T19:43:11-05:00 | REVISION R000139
