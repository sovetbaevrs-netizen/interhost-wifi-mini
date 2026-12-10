import socket,threading,unittest
from lan_speed import recv_exact,send_exact,ack

class LanTests(unittest.TestCase):
    def test_transfer(self):
        a,b=socket.socketpair()
        try:
            t=threading.Thread(target=lambda:send_exact(a,b'x'*1024,65536));t.start()
            self.assertEqual(recv_exact(b,65536),65536);t.join(2)
            self.assertFalse(t.is_alive())
        finally:a.close();b.close()
    def test_short_transfer(self):
        a,b=socket.socketpair()
        try:
            a.sendall(b'xx');a.close()
            with self.assertRaises(ConnectionError):recv_exact(b,3)
        finally:b.close()
