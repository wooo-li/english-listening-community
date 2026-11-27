"""Short-lived grants issued from the standalone server's container terminal."""
import base64
import hashlib
import hmac
import json
import secrets
import time

ACCOUNT_KEY = "local-auth/account"
SESSION_PREFIX = "local-auth/session:"
RESET_KEY = "local-auth/password-reset"
TTL = 15 * 60


def _digest(code):
    if not isinstance(code, str) or not code.isascii() or len(code) > 64:
        return ""
    compact = code.upper().replace("-", "").replace(" ", "")
    if len(compact) != 16 or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567" for c in compact):
        return ""
    return hashlib.sha256(compact.encode("ascii")).hexdigest()


def issue_code(store, now=time.time):
    account = store.get(ACCOUNT_KEY)
    if not account:
        raise ValueError("Create the household account before issuing a password reset code.")
    code = base64.b32encode(secrets.token_bytes(10)).decode("ascii")
    store.set(RESET_KEY, {"account": account["id"], "digest": _digest(code), "expires": now() + TTL})
    return "-".join(code[i:i+4] for i in range(0, len(code), 4))


def valid(grant, code, now):
    return bool(grant and now < grant["expires"] and hmac.compare_digest(grant["digest"], _digest(code)))


def redeem(store, code, password_record, now):
    # Serialize redemption with both other requests and the CLI on a separate connection.
    with store.write_transaction() as db:
        row = db.execute("SELECT value FROM state WHERE key=?", (RESET_KEY,)).fetchone()
        grant = json.loads(row[0]) if row else None
        if not valid(grant, code, now()):
            return None
        row = db.execute("SELECT value FROM state WHERE key=?", (ACCOUNT_KEY,)).fetchone()
        account = json.loads(row[0]) if row else None
        if not account or account["id"] != grant["account"]:
            return None
        account["password"] = password_record
        db.execute("UPDATE state SET value=? WHERE key=?", (json.dumps(account), ACCOUNT_KEY))
        sessions = [row[0] for row in db.execute("SELECT key FROM state WHERE key GLOB ?", (SESSION_PREFIX+"*",))]
        db.execute("DELETE FROM state WHERE key=? OR key GLOB ?", (RESET_KEY, SESSION_PREFIX+"*"))
        return sessions
