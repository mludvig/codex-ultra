import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from .auth import user_for_token
from .models import Task, parse_due
from .storage import Store

STORE = Store()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _user(self):
        tok = self.headers.get("Authorization", "").replace("Bearer ", "")
        return user_for_token(STORE, tok)

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        user = self._user()
        if u.path == "/tasks":
            page = int(qs.get("page", ["1"])[0])
            self._send(200, [t.to_dict() for t in STORE.list(user, page)])
        elif u.path == "/search":
            self._send(200, [t.to_dict() for t in STORE.search(user, qs["q"][0])])
        elif u.path.startswith("/tasks/"):
            t = STORE.get(int(u.path.split("/")[2]))
            if t is None:
                self._send(404, {"error": "not found"})
            else:
                self._send(200, t.to_dict())
        else:
            self._send(404, {"error": "no route"})

    def do_POST(self):
        user = self._user()
        if user is None:
            return self._send(401, {"error": "auth"})
        n = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(n))
        if self.path == "/tasks":
            t = Task(None, data["title"], user, parse_due(data["due"]) if data.get("due") else None)
            self._send(201, {"id": STORE.add(t)})
        elif self.path.startswith("/tasks/") and self.path.endswith("/done"):
            ok = STORE.complete(int(self.path.split("/")[2]))
            self._send(200 if ok else 404, {"ok": ok})
        else:
            self._send(404, {"error": "no route"})

    def do_DELETE(self):
        if self.path.startswith("/tasks/"):
            STORE.delete(int(self.path.split("/")[2]))
            self._send(204, {})


def main():
    HTTPServer(("0.0.0.0", 8077), Handler).serve_forever()


if __name__ == "__main__":
    main()
