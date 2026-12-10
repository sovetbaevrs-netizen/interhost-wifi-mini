"""Explicit local peer throughput test; no dependency or public listener."""
import ipaddress
import secrets
import socket
import threading
import time
import hmac

SIZE=16*1024*1024
CHUNK=128*1024
PORT=48721
from professional_core import local_net,target_ip

def own_address(host):
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.connect((host,80));return target_ip(host,s.getsockname()[0])

def recv_exact(conn,n):
    received=0
    while received<n:
        part=conn.recv(min(CHUNK,n-received))
        if not part:raise ConnectionError('Неполная передача')
        received+=len(part)
    return received

def send_exact(conn,payload,n):
    while n:
        block=payload[:min(n,len(payload))]
        conn.sendall(block);n-=len(block)

class Peer:
    def __init__(self,host,seconds=120):
        self.net=local_net(host);self.ip=own_address(host);self.token=secrets.token_hex(8);self.stop_event=threading.Event()
        self.sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            self.sock.bind((self.ip,PORT));self.sock.listen(2);self.sock.settimeout(.5)
        except Exception:
            self.sock.close();raise
        self.deadline=time.monotonic()+seconds
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def run(self):
        payload=secrets.token_bytes(CHUNK)
        try:
            while not self.stop_event.is_set() and time.monotonic()<self.deadline:
                try:conn,addr=self.sock.accept()
                except socket.timeout:continue
                except OSError:break
                with conn:
                    if ipaddress.IPv4Address(addr[0]) not in self.net:continue
                    conn.settimeout(5)
                    try:
                        header=bytearray()
                        while len(header)<64 and not header.endswith(b'\n'):
                            b=conn.recv(1)
                            if not b:break
                            header.extend(b)
                        mode,token=header.decode('ascii').strip().split()
                        if mode not in ('D','U') or not hmac.compare_digest(token,self.token):continue
                        conn.sendall(b'OK')
                        if mode=='D':send_exact(conn,payload,SIZE)
                        else:recv_exact(conn,SIZE);conn.sendall(b'OK')
                    except (OSError,ValueError,UnicodeError):pass
        finally:self.sock.close();self.stop_event.set()
    def stop(self):
        self.stop_event.set()
        try:self.sock.close()
        except OSError:pass

def ack(s):
    data=b''
    while len(data)<2:
        chunk=s.recv(2-len(data))
        if not chunk:raise ConnectionError('Сервер не ответил или неверный код')
        data+=chunk
    if data!=b'OK':raise ConnectionError('Неверный ответ LAN Speed')

def measure(host,ip,token):
    ip=target_ip(host,ip)
    if len(token)!=16 or any(c not in '0123456789abcdef' for c in token):raise ValueError('Введите код сервера (16 символов).')
    if ip==own_address(host):raise ValueError('Нужен второй компьютер, а не собственный адрес.')
    payload=secrets.token_bytes(CHUNK)
    def phase(mode):
        with socket.create_connection((ip,PORT),timeout=8) as s:
            s.settimeout(10);s.sendall((mode+' '+token+'\n').encode());ack(s)
            start=time.monotonic()
            if mode=='D':recv_exact(s,SIZE)
            else:send_exact(s,payload,SIZE);ack(s)
            return round(SIZE*8/max(.001,time.monotonic()-start)/1e6,2)
    return phase('D'),phase('U')
