"""One local trust anchor for the managed Sendspin CLI 1.0.1 receiver."""
import base64
import json
import os
import re
import secrets
import tempfile


def atomic_write(path, text):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        tmp.write(text)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def valid_key(key):
    return isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9_-]{43}", key) and (
        base64.urlsafe_b64encode(base64.urlsafe_b64decode(key + "=")).decode().rstrip("=") == key)


class FamilyChange(RuntimeError):
    def __init__(self, previous, candidate, base):
        super().__init__("Confirm the new Music Assistant on this Mac")
        self.previous, self.candidate, self.base = previous, candidate, base

    @property
    def choice(self):
        return (self.previous, self.candidate, self.base)


class Family:
    def __init__(self, folder):
        self.folder = folder
        self.pin = folder / "family.json"
        self.native = folder / "state"
        self.locked_config = folder / "paired.conf"
        if not self.locked_config.exists():
            # Static-code pairing additionally requires an explicit local CLI confirmation.
            atomic_write(self.locked_config, f"pairing-code = {secrets.randbelow(100000000):08d}\n")
        self.key = None
        self.record = {}
        if self.pin.exists():
            self.record = json.loads(self.pin.read_text())
            self.key = self.record["server_id"]
            if self.key != "unknown" and not valid_key(self.key):
                raise ValueError("Invalid host speaker trust file")

    def remember(self, key, **fields):
        record = dict(server_id=key, **fields)
        atomic_write(self.pin, json.dumps(record))
        self.record = record
        self.key = key

    def slots(self):
        # In the pinned CLI version a live rec_N is long-term PSK || server public key.
        # Never log or write these secrets into the listening service's shared volume.
        rows = self.native.read_text().splitlines() if self.native.exists() else []
        keys = []
        for line in rows:
            name, _, value = line.partition("=")
            if not re.fullmatch(r"blob-rec_[0-9]+", name.strip()):
                continue
            raw = bytes.fromhex(value.strip())
            if not any(raw):
                continue
            if len(raw) != 64:
                raise ValueError("Invalid native pairing record")
            keys.append(base64.urlsafe_b64encode(raw[32:]).decode().rstrip("="))
        return keys

    def restrict_native_state(self, *, forget):
        """Called only with the receiver stopped. Keep device identity and audio settings."""
        if not self.native.exists():
            return
        rows = []
        for line in self.native.read_text().splitlines():
            key = line.partition("=")[0].strip()
            if key == "blob-pairing_psk" or (forget and
                    (key.startswith("blob-rec_") or key == "last-server")):
                continue
            rows.append(line)
        # The next startup generates a private onboarding PSK. No managed flow exports it.
        atomic_write(self.native, "\n".join(rows) + "\n")


def pair_family(family, base, endpoint, token, approved, receiver_only, run, stop, bind_player):
    def check(status):
        key = status.get("server_id")
        if not valid_key(key):
            raise RuntimeError("Missing Sendspin server identity")
        if approved and (approved[0][1] != key or approved[0][2] != base):
            raise RuntimeError("The Music Assistant changed during confirmation; retry on the receiver")
        if family.key is None:
            # The first installation explicitly chose this MA. Persist its public key
            # before releasing even a single session PIN, also across interrupted setup.
            if token is None:
                raise FamilyChange("unknown", key, base)
            family.remember(key, base=base)
        lost_pairing = locked and status.get("trust") != "paired"
        changed_origin = family.record.get("base", base) != base
        needs_login = token is None and not family.record.get("token")
        if key != family.key or changed_origin or needs_login or lost_pairing:
            raise FamilyChange(family.key, key, base)
        if status.get("trust") == "paired" and status.get("paired_servers") != "1":
            raise RuntimeError("Ambiguous native pairing records")

    def connect():
        return bind_player(check, family.record.get("token") or token)

    locked = bool(family.slots())
    run(locked)
    try:
        owner = connect()
    except FamilyChange as change:
        if not approved or approved[0] != change.choice or not approved[1]:
            previous_endpoint = family.record.get("endpoint")
            if previous_endpoint and previous_endpoint != endpoint:
                run(True, previous_endpoint)
            raise
        stop()
        family.restrict_native_state(forget=True)
        family.remember(change.candidate, base=base, endpoint=endpoint, **({} if receiver_only else {"token": approved[1]}))
        locked = False
        run(False)
        owner = connect()  # Checks the actual peer again after restart.
    if not locked:
        locked = True
        run(True)
        owner = connect()
    if family.record.get("endpoint") != endpoint or family.record.get("base") != base:
        family.remember(family.key, base=base, endpoint=endpoint,
                        **({"token": family.record["token"]} if family.record.get("token") else {}))
    return owner
