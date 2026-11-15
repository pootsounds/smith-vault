"""The company-logo finder for private stock: only https, only public addresses, redirects
followed by hand, only real pictures kept. No real network: httpc.get is replaced."""
import socket, struct, unittest, zlib

from smith_vault import httpc, logo, media
from tests.helpers import Env


def png(w, h):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = zlib.compress(b"".join(b"\x00" + b"\x10\x80\x60" * w for _ in range(h)))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def ico_with_png(p):
    return b"\x00\x00\x01\x00" + struct.pack("<H", 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(p), 22) + p


class Logo(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.old_get, self.old_allow = httpc.get, logo.ALLOW_PRIVATE
        logo.ALLOW_PRIVATE = True                  # the pretend sites below have no real addresses
        self.pages = {}
        self.urls = []

        def fake(url, headers=None, params=None, timeout=20, max_bytes=1_000_000):
            self.urls.append(url)
            r = self.pages.get(url)
            if r is None:
                return httpc.Resp(404, b"", "text/html")
            return r
        httpc.get = fake

    def tearDown(self):
        httpc.get, logo.ALLOW_PRIVATE = self.old_get, self.old_allow
        self.e.close()

    def test_site_addresses_are_cleaned(self):
        self.assertEqual(logo.site_url("fcbank.com"), "https://fcbank.com/")
        self.assertEqual(logo.site_url("http://www.fcbank.com/about"), "https://www.fcbank.com/about")
        for bad in ("", "localhost", "10.0.0.1", "javascript:alert(1)", "https://user:pw@fcbank.com", "fcbank.com:8443"):
            with self.assertRaises(logo.LogoError, msg=bad):
                logo.site_url(bad)

    def test_follows_redirect_and_takes_the_biggest_icon_skipping_svg(self):
        self.pages["https://fcbank.com/"] = httpc.Resp(301, b"", "", "https://www.fcbank.com/")
        self.pages["https://www.fcbank.com/"] = httpc.Resp(200, b"""<html><head>
            <link rel="icon" type="image/svg+xml" href="/logo.svg">
            <link rel="icon" sizes="32x32" href="/fav32.png">
            <link rel="apple-touch-icon" sizes="180x180" href="https://cdn.fcbank.com/touch.png">
            </head></html>""", "text/html; charset=utf-8")
        self.pages["https://cdn.fcbank.com/touch.png"] = httpc.Resp(200, png(180, 180), "image/png")
        self.pages["https://www.fcbank.com/fav32.png"] = httpc.Resp(200, png(32, 32), "image/png")
        r = logo.find("fcbank.com")
        self.assertEqual((r["w"], r["h"]), (180, 180))
        self.assertTrue(r["img"].startswith("/media/") and r["img"].endswith(".png"))
        self.assertNotIn("https://www.fcbank.com/logo.svg", self.urls)
        self.assertTrue(media.path_for(r["img"].split("/")[-1]))

    def test_png_inside_favicon_ico_is_used(self):
        self.pages["https://smallbank.com/"] = httpc.Resp(200, b"<html><head><title>x</title></head></html>", "text/html")
        self.pages["https://smallbank.com/favicon.ico"] = httpc.Resp(200, ico_with_png(png(48, 48)), "image/x-icon")
        self.assertEqual(logo.find("smallbank.com")["w"], 48)

    def test_nothing_usable_says_so(self):
        self.pages["https://plain.com/"] = httpc.Resp(200, b"<html></html>", "text/html")
        self.pages["https://plain.com/favicon.ico"] = httpc.Resp(200, b"<html>not a picture</html>", "text/html")
        with self.assertRaises(logo.LogoError):
            logo.find("plain.com")

    def test_redirect_to_plain_http_or_a_private_address_is_refused(self):
        self.pages["https://hop.com/"] = httpc.Resp(302, b"", "", "http://hop.com/")
        with self.assertRaises(logo.LogoError):
            logo.find("hop.com")
        logo.ALLOW_PRIVATE = False
        old = socket.getaddrinfo
        socket.getaddrinfo = lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.5", 443))]
        try:
            with self.assertRaises(logo.LogoError) as cm:
                logo.find("evil.com")
            self.assertIn("private", str(cm.exception))
        finally:
            socket.getaddrinfo = old
        self.assertNotIn("https://evil.com/", self.urls)

    def test_endpoint_returns_a_plain_message_on_failure(self):
        s, r, *_ = self.e.req("POST", "/api/logo", {"site": "localhost"})
        self.assertEqual(s, 400)
        self.assertIn("website", r["error"])


if __name__ == "__main__":
    unittest.main()
