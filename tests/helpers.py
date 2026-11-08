import base64, http.client, json, os, shutil, struct, tempfile, threading, zlib

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 40


def tiny_png():
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = zlib.compress(b"\x00\xff\x00\x00")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


class Env:
    """A real server on a free port with its own empty data folder."""

    def __init__(self, password="", setup=False):
        self.tmp = tempfile.mkdtemp()
        self._old = {k: os.environ.get(k) for k in ("DATA_DIR", "VAULT_PASSWORD", "VAULT_ALLOW_UPDATE")}
        os.environ["DATA_DIR"] = self.tmp
        os.environ["VAULT_ALLOW_UPDATE"] = "1"
        if password:
            os.environ["VAULT_PASSWORD"] = password
        else:
            os.environ.pop("VAULT_PASSWORD", None)
        from smith_vault import server
        self.srv = server.make_server("127.0.0.1", 0)
        if not password and not setup:
            from smith_vault import auth
            auth.set_none()          # most tests are about something other than signing in
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.password = password

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def req(self, method, path, body=None, headers=None, raw=None, auth=True, sv=True):
        h = dict(headers or {})
        if getattr(self, "cookie", None):
            h["Cookie"] = self.cookie
        if sv and method != "GET":
            h["X-SV"] = "1"
        if auth and self.password:
            h["Authorization"] = "Basic " + base64.b64encode((":" + self.password).encode()).decode()
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = r.read()
        c.close()
        sc = r.getheader("Set-Cookie")
        if sc:
            self.cookie = sc.split(";")[0] if not sc.startswith("sv_session=;") else None
        try:
            j = json.loads(out)
        except ValueError:
            j = None
        return r.status, j, out, r
