"""Own minimal WebSocket JSON-RPC client for the Codex app-server control socket (stdlib only)."""
import base64, json, os, socket, struct


class Ws:
    def __init__(self, path, name="vx-ctl"):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(path)
        k = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(("GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % k).encode())
        b = b""
        while b"\r\n\r\n" not in b:
            c = self.s.recv(4096)
            if not c:
                raise EOFError("handshake eof")
            b += c
        h, self.buf = b.split(b"\r\n\r\n", 1)
        assert b" 101 " in h.split(b"\r\n")[0], h
        self.i = 0
        self.events = []
        self.call("initialize", {"clientInfo": {"name": name, "version": "1"}, "capabilities": {"experimentalApi": True}})
        self.send({"method": "initialized", "params": {}})

    def _n(self, n):
        while len(self.buf) < n:
            c = self.s.recv(65536)
            if not c:
                raise EOFError
            self.buf += c
        o, self.buf = self.buf[:n], self.buf[n:]
        return o

    def recv(self, timeout=None):
        self.s.settimeout(timeout)
        data = b""
        while True:
            b1, b2 = self._n(2)
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._n(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._n(8))[0]
            mk = self._n(4) if b2 & 0x80 else None
            d = self._n(ln)
            if mk:
                d = bytes(x ^ mk[i % 4] for i, x in enumerate(d))
            op = b1 & 0x0F
            if op == 9:
                self._frame(0xA, d)
                continue
            if op == 8:
                raise EOFError("close")
            data += d
            if b1 & 0x80:
                return json.loads(data)

    def _frame(self, op, p):
        mk = os.urandom(4)
        n = len(p)
        h = bytes([0x80 | op])
        h += bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536
                                               else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.s.sendall(h + mk + bytes(x ^ mk[i % 4] for i, x in enumerate(p)))

    def send(self, o):
        self._frame(1, json.dumps(o).encode())

    def call(self, method, params, timeout=30):
        self.i += 1
        me = self.i
        self.send({"id": me, "method": method, "params": params})
        while True:
            m = self.recv(timeout)
            if m.get("id") == me and "method" not in m:
                if "error" in m:
                    raise RuntimeError(json.dumps(m["error"]))
                return m.get("result")
            self.events.append(m)

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass
