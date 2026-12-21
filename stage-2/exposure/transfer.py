"""State export and import (spec §13; stage 2 also takes a stage-1 export).

An export is the state document with a MAC over it. The MAC key is part of the service, so an
import accepts what a service produced and refuses anything else, tampered documents included.

The stage-2 document is serialized in its own order, so every stored response comes back byte
for byte as it was sent. A stage-1 document (MAC over its sorted form) is upgraded: every
package in it is in `plain`.
"""

import hashlib
import hmac
import json

from . import validation
from .store import Store

FORMAT = "exposure-export-2"
FORMAT_STAGE_1 = "exposure-export-1"
KEY = bytes.fromhex("5c1e0b9f3a7d42e8b6f4d0a19e83c75b2f6a4d18c0e97b53a1d6f28e4b90c7a3")


def _canonical(state, sort_keys):
    return json.dumps(state, sort_keys=sort_keys, separators=(",", ":"))


def _mac(canonical):
    return hmac.new(KEY, canonical.encode("ascii"), hashlib.sha256).hexdigest()


def dump(store):
    """The export document of `store`, as bytes."""
    canonical = _canonical(store.to_doc(), False)
    return ('{"format":"%s","mac":"%s","state":%s}' % (FORMAT, _mac(canonical), canonical)
            ).encode("ascii")


def _from_stage_1(state):
    """The stage-2 state document of a stage-1 state document."""
    plain = {"ecosystem": "plain"}
    return {
        **state,
        "deployments": [
            {**d, "packages": [{**plain, "package": p, "version": v}
                               for p, v in sorted(d["packages"].items())]}
            for d in state["deployments"]],
        "releases": [{**plain, **row} for row in state["releases"]],
        "advisories": [{**plain, **row} for row in state["advisories"]],
        "exposures": [{**plain, **row} for row in state["exposures"]],
        "yanks": [], "freezes": []}


def load(raw):
    """The `Store` an export document describes; `validation.Invalid` for anything else."""
    document = validation.parse_json(raw)
    if not isinstance(document, dict) or set(document) != {"format", "mac", "state"} \
            or document["format"] not in (FORMAT, FORMAT_STAGE_1) \
            or not isinstance(document["mac"], str):
        raise validation.Invalid("not an export of this service")
    stage_1 = document["format"] == FORMAT_STAGE_1
    expected = _mac(_canonical(document["state"], stage_1))
    if not hmac.compare_digest(document["mac"].encode("utf-8"), expected.encode("ascii")):
        raise validation.Invalid("the document was not produced by this service")
    try:
        state = _from_stage_1(document["state"]) if stage_1 else document["state"]
        return Store.from_doc(state)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise validation.Invalid("the document cannot be restored") from None
