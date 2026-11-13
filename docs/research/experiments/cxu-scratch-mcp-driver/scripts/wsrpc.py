"""Minimal WebSocket JSON-RPC client over a Unix socket or TCP (verification scratch; stdlib only).
usage as module: c = WsRpc(unix_path=...) or WsRpc(host=..., port=...); c.call(method, params); c.recv_until(pred, timeout)"""
import base64, json, os, socket, struct, time


class WsRpc:
    def __init__(self, unix_path=None, host=None, port=None, experimental=True, name="cxu-verify05-ws"):
        if unix_path:
            self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.s.connect(unix_path)
            hosthdr = "localhost"
        else:
            self.s = socket.create_connection((host, port))
            hosthdr = "%s:%d" % (host, port)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET / HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n") % (hosthdr, key)
        self.s.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        head, self.rest = buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise RuntimeError("handshake failed: %r" % head)
        self.next_id = 0
        self.notes = []
        self.init = self.call("initialize", {"clientInfo": {"name": name, "version": "0.0.1"},
                                             "capabilities": {"experimentalApi": experimental}})
        self.send({"method": "initialized", "params": {}})

    def _recv_exact(self, n):
        while len(self.rest) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise EOFError
            self.rest += chunk
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def _recv_frame(self):
        b1, b2 = self._recv_exact(2)
        op = b1 & 0x0F
        ln = b2 & 0x7F
        if ln == 126:
            ln = struct.unpack(">H", self._recv_exact(2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if b2 & 0x80 else None
        data = self._recv_exact(ln)
        if mask:
            data = bytes(c ^ mask[i % 4] for i, c in enumerate(data))
        return op, data, bool(b1 & 0x80)

    def recv(self, timeout=None):
        self.s.settimeout(timeout)
        msg = b""
        while True:
            op, data, fin = self._recv_frame()
            if op == 0x9:  # ping -> pong
                self._send_frame(0xA, data)
                continue
            if op == 0x8:
                raise EOFError("closed")
            msg += data
            if fin:
                return json.loads(msg)

    def _send_frame(self, op, payload):
        mask = os.urandom(4)
        n = len(payload)
        hdr = bytes([0x80 | op])
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.s.sendall(hdr + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload)))

    def send(self, obj):
        self._send_frame(0x1, json.dumps(obj).encode())

    def call(self, method, params, timeout=60):
        self.next_id += 1
        i = self.next_id
        self.send({"id": i, "method": method, "params": params})
        end = time.time() + timeout
        while True:
            m = self.recv(max(0.1, end - time.time()))
            if m.get("id") == i and "method" not in m:
                return m.get("result", {"__error__": m.get("error")})
            self.notes.append(m)

    def recv_until(self, pred, timeout=300):
        end = time.time() + timeout
        while time.time() < end:
            try:
                m = self.recv(max(0.1, end - time.time()))
            except socket.timeout:
                break
            self.notes.append(m)
            if pred(m):
                return m
        return None
