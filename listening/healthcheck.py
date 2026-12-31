"""Docker loopback check. Run by absolute path with python -IS, outside the app."""

import http.client
import json
import sys


def configured_port(path="/data/config.json"):
    with open(path, encoding="utf-8") as source:
        config = json.load(source)
    if not isinstance(config, dict):
        raise ValueError("Invalid configuration")
    port = config.get("port", 8098)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid control port")
    return port


def probe(port, *, wizard=False, timeout=3):
    # Contact only this container. Do not follow redirects or use proxy settings.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", "/health")
        with connection.getresponse() as response:
            if response.status != 200:
                return False
            length = response.length
            body = response.read(8193)
            if len(body) > 8192 or (length is not None and length != len(body)):
                return False
            payload = json.loads(body)
            if not isinstance(payload, dict):
                return False
            status = payload.get("status")
            return status == "ok" or (wizard and status == "setup")
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        connection.close()


def main(args):
    if args == ["--wizard"]:  # No config file yet on a fresh installation.
        return probe(19098, wizard=True)
    if args:
        return False
    try:
        return probe(configured_port())
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1:]) else 1)
