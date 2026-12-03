"""Local setup page and Music Assistant address validation."""
from http.server import BaseHTTPRequestHandler
from ipaddress import ip_address
import re
from urllib.parse import urlsplit


def manual_base(address):
    """Accept an MA root URL or a bare host[:port] (default MA port 8095)."""
    raw = address.strip()
    bare = "://" not in raw
    if not raw or any(ord(c) < 33 or c == chr(92) for c in raw):
        raise ValueError("Invalid address")
    parsed = urlsplit(("http://" if bare else "") + raw)
    host = parsed.hostname
    if (parsed.scheme not in ("http", "https") or not host or parsed.username is not None
            or parsed.password is not None or parsed.path not in ("", "/") or parsed.query
            or "%" in host or parsed.netloc.endswith(":")):
        raise ValueError("Expected a Music Assistant address")
    try:
        address_ip = ip_address(host)
    except ValueError:
        host = host.encode("idna").decode("ascii")
        label = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
        if len(host) > 253 or not re.fullmatch(label + r"(?:\." + label + r")*\.?", host):
            raise ValueError("Invalid host")
    else:
        host = f"[{address_ip}]" if address_ip.version == 6 else str(address_ip)
    port = parsed.port
    if port == 0:
        raise ValueError("Invalid port")
    if bare and port is None:
        port = 8095
    return f"{parsed.scheme}://{host}" + (f":{port}" if port else "")


class WizardHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # The MA callback URL is private.

    def reply(self, status, body="", location=None):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; img-src data:; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">'
                          '<title>English Listening · Setup</title><style>body{font:17px/1.5 system-ui;margin:0}'
                          'main{max-width:34rem;margin:8vh auto;padding:1.5rem}button{font:inherit;padding:.4rem 1rem}'
                          '.primary{background:#006b87;border:1px solid #006b87;color:white;border-radius:.35rem} '
                          'input[name=address]{font:inherit;width:95%;padding:.45rem}input[type=checkbox]{width:1.1rem;height:1.1rem;vertical-align:middle}img{max-width:75%}</style><main>' + body + '</main>').encode())

    def tr(self, zh, en):
        return zh if self.headers.get("Accept-Language", "").lower().startswith("zh") else en
