"""Talks to Immich, the program that keeps the phone's photos. It only ever asks; nothing here can change or delete a photo.

The address has to be on this computer or a private network, and the key is kept in a file of its own beside the database: it is
in no copy of the records and no answer of the app.
"""
import ipaddress
import json
import os
import socket
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from .db import Conflict

NEEDED = {"album.read": "see your albums", "asset.read": "see what is in them", "asset.view": "show small pictures", "asset.download": "copy a photo you take in"}
WAIT = 6                                        # seconds. It is on the same computer or next to it


class Refused(Conflict):
    """Immich answered, but not with what was asked for."""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **more):      # following one would hand the key to wherever it points
        return None


_open = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay).open


def clean(address):
    """The address without anything after the host, or Conflict when it is not near."""
    parts = urlsplit(address.strip() if "://" in address else f"http://{address.strip()}")
    try:
        port = parts.port
    except ValueError:
        port = -1
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or port == -1:
        raise Conflict("Write the address like http://127.0.0.1:2283.")
    try:
        found = {ipaddress.ip_address(x[4][0].split("%")[0]) for x in socket.getaddrinfo(parts.hostname, port or 80, type=socket.SOCK_STREAM)}
    except OSError:
        raise Conflict("No computer answers to that name.")
    if any(ip.is_global for ip in found):
        raise Conflict("That address is on the internet. Use the one on this computer or your own network.")
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    return f"{parts.scheme}://{host}" + (f":{port}" if port else "")


def _file(settings):
    return settings.data_dir / "immich.json"


def saved(settings):
    """{address, key} or None."""
    try:
        found = json.loads(_file(settings).read_text())
        return {"address": str(found["address"]), "key": str(found["key"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(settings, address, key):
    path = _file(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name("immich.json.new")
    fresh.unlink(missing_ok=True)
    with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:       # never readable by others, not even for a moment
        json.dump({"address": address, "key": key}, f)
    fresh.replace(path)


def forget(settings):
    _file(settings).unlink(missing_ok=True)


class Immich:
    def __init__(self, address, key):
        self.address, self.key = clean(address), key        # checked each time: a name can point elsewhere later

    def _ask(self, path, body=None, most=20_000_000):
        request = urllib.request.Request(f"{self.address}/api{path}", data=None if body is None else json.dumps(body).encode(), headers={"x-api-key": self.key, "Accept": "*/*", "User-Agent": "mono-no-aware"} | ({"Content-Type": "application/json"} if body is not None else {}))
        try:
            with _open(request, timeout=WAIT) as r:
                data = r.read(most + 1)
                if len(data) > most:
                    raise Refused("That photo is larger than the app takes.")
                return data, r.headers.get_content_type()
        except urllib.error.HTTPError as e:
            e.close()
            raise Refused({401: "Immich doesn't know this key. Make a new one there and enter it in Settings.", 403: "The key isn't allowed to do this. It needs " + ", ".join(NEEDED) + ".",
                           404: "Immich doesn't have that any more."}.get(e.code, f"Immich answered with error {e.code}."))
        except (OSError, ValueError) as e:
            raise Conflict("Immich doesn't answer. Check that it is running.") from e

    def _json(self, path, body=None):
        try:
            return json.loads(self._ask(path, body)[0])
        except ValueError:
            raise Refused("What answers at that address isn't Immich.")

    def may(self):
        """What the key is allowed to do."""
        found = self._json("/api-keys/me")
        if not isinstance(found, dict) or not isinstance(found.get("permissions"), list):
            raise Refused("What answers at that address isn't Immich.")
        return {str(p) for p in found["permissions"]}

    def albums(self):
        return [{"ref": a["id"], "name": a["albumName"] or "Without a name", "count": a["assetCount"]} for a in self._json("/albums")]

    def photos(self, album):
        """Every picture in an album, in pages."""
        cursor = None
        for _ in range(400):
            found = self._json("/search/metadata", {"filter": {"albumIds": {"any": [album]}, "type": {"eq": "IMAGE"}}, "size": 250, "withExif": True} | ({"cursor": cursor} if cursor else {}))["assets"]
            yield from found["items"]
            cursor = found.get("nextCursor")
            if not cursor:
                return

    def words(self, photo):
        """[{text, x0, x1, y0, y1}] as Immich read them, in shares of the picture."""
        return [{"text": w["text"], "x0": min(w["x1"], w["x4"]), "x1": max(w["x2"], w["x3"]), "y0": min(w["y1"], w["y2"]), "y1": max(w["y3"], w["y4"])} for w in self._json(f"/assets/{photo}/ocr")]

    def picture(self, photo, big=False):
        return self._ask(f"/assets/{photo}/thumbnail?size={'preview' if big else 'thumbnail'}")

    def original(self, photo, most):
        return self._ask(f"/assets/{photo}/original", most=most)[0]


def connect(settings):
    found = saved(settings)
    if not found:
        raise Conflict("Immich isn't connected. Set it up in Settings.")
    return Immich(found["address"], found["key"])
