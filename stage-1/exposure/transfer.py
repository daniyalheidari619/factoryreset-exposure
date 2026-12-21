"""State export and import (spec §13).

An export is the state document with a MAC over it. The MAC key is part of the service, so an
import accepts what a service produced and refuses anything else, tampered documents included.
"""

import hashlib
import hmac
import json

from . import validation
from .store import Store

FORMAT = "exposure-export-1"
KEY = bytes.fromhex("5c1e0b9f3a7d42e8b6f4d0a19e83c75b2f6a4d18c0e97b53a1d6f28e4b90c7a3")


def _canonical(state):
    return json.dumps(state, sort_keys=True, separators=(",", ":"))


def _mac(canonical):
    return hmac.new(KEY, canonical.encode("ascii"), hashlib.sha256).hexdigest()


def dump(store):
    """The export document of `store`, as bytes."""
    canonical = _canonical(store.to_doc())
    return ('{"format":"%s","mac":"%s","state":%s}' % (FORMAT, _mac(canonical), canonical)
            ).encode("ascii")


def load(raw):
    """The `Store` an export document describes; `validation.Invalid` for anything else."""
    document = validation.parse_json(raw)
    if not isinstance(document, dict) or set(document) != {"format", "mac", "state"} \
            or document["format"] != FORMAT or not isinstance(document["mac"], str):
        raise validation.Invalid("not an export of this service")
    if not hmac.compare_digest(document["mac"].encode("utf-8"),
                              _mac(_canonical(document["state"])).encode("ascii")):
        raise validation.Invalid("the document was not produced by this service")
    try:
        return Store.from_doc(document["state"])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise validation.Invalid("the document cannot be restored") from None
