"""Short-lived, origin-bound first-account grant for the desktop installer."""
import hashlib
import hmac
import re
import secrets

TTL = 600
FORMAT = re.compile(r"el1\.([0-9]{1,12})\.([a-zA-Z0-9_-]{22})\.([0-9a-f]{64})")


def _signature(code_hash, origin, payload):
    return hmac.new(bytes.fromhex(code_hash), (origin + "\n" + payload).encode(),
                    hashlib.sha256).hexdigest()


def issue(code, origin, now):
    payload = f"el1.{int(now) + TTL}.{secrets.token_urlsafe(16)}"
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    return payload + "." + _signature(code_hash, origin, payload)


def valid(grant, code_hash, origin, now):
    match = FORMAT.fullmatch(grant)
    if not match or not now < int(match[1]) <= now + TTL:
        return False
    return hmac.compare_digest(match[3], _signature(code_hash, origin, grant.rsplit(".", 1)[0]))
