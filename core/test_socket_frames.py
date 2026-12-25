# TIMESTAMP START 2026-12-24T19:43:11-05:00 | REVISION R000139
import socket,time,unittest
from socket_frames import send_frame,receive_frame,authenticate_ready,MAX_FRAME
class SocketFrames(unittest.TestCase):
    def setUp(self):
        listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM);self.addCleanup(listener.close);listener.bind(("127.0.0.1",0));listener.listen(1);listener.settimeout(2)
        self.client=socket.create_connection(listener.getsockname(),timeout=2);self.addCleanup(self.client.close)
        self.server,_=listener.accept();self.addCleanup(self.server.close)
    def test_bounded_exact_auth(self):
        send_frame(self.client,dict(ready=True,token="a"*64,nonce="b"*64),time.monotonic()+1)
        frame=receive_frame(self.server,time.monotonic()+1);self.assertEqual(authenticate_ready(frame,"a"*64),"b"*64)
        with self.assertRaises(ValueError):authenticate_ready(frame,"c"*64)
    def test_duplicate_and_pipeline_refused(self):
        self.client.sendall(b'{"a":1,"a":2}\n')
        with self.assertRaises(ValueError):receive_frame(self.server,time.monotonic()+1)
        self.client.sendall(b'{}\n{}\n')
        with self.assertRaises(ValueError):receive_frame(self.server,time.monotonic()+1)
    def test_deadline_and_incomplete(self):
        start=time.monotonic()
        with self.assertRaises(TimeoutError):receive_frame(self.server,start+.05)
        self.assertLess(time.monotonic()-start,1)
        self.client.sendall(b'{');self.client.shutdown(socket.SHUT_WR)
        with self.assertRaises(ConnectionError):receive_frame(self.server,time.monotonic()+1)
    def test_oversize_refused(self):
        with self.assertRaises(ValueError):send_frame(self.client,{"x":"a"*MAX_FRAME},time.monotonic()+1)
        self.client.sendall(b'x'*(MAX_FRAME+1))
        with self.assertRaises(ValueError):receive_frame(self.server,time.monotonic()+1)
if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T19:43:11-05:00 | REVISION R000139
