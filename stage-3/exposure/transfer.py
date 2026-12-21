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
import re

from . import validation
from .store import Store

FORMAT = "exposure-export-2"
FORMAT_STAGE_1 = "exposure-export-1"
KEY = bytes.fromhex("5c1e0b9f3a7d42e8b6f4d0a19e83c75b2f6a4d18c0e97b53a1d6f28e4b90c7a3")


def _canonical(state, sort_keys):
    return json.dumps(state, sort_keys=sort_keys, separators=(",", ":"))


def _mac(canonical):
    return hmac.new(KEY, canonical, hashlib.sha256).hexdigest()


def dump(store):
    """The export document of `store`, as bytes.

    The completed requests, most of an export, are kept as JSON text when they are made; the
    rest of the state is serialized here. The bytes are those of `json.dumps` of `to_doc()`.
    """
    doc = store.to_doc()
    del doc["keys"]                         # the last field of the document
    head = json.dumps(doc, separators=(",", ":"))
    canonical = (head[:-1] + ',"keys":[' + ",".join(store.key_texts()) + "]}").encode("ascii")
    return b"".join((('{"format":"%s","mac":"%s","state":' % (FORMAT, _mac(canonical))
                      ).encode("ascii"), canonical, b"}"))


# The field order of the stage-1 service's answers: an export holds them key-sorted, and a
# replay must send the bytes the stage-1 service sent.
_RELEASE = ("package", "version", "day")
_ADVISORY = ("advisory_id", "package", "ranges", "severity", "likelihood", "published_day",
             "exploited_day")
_DEPLOYMENT = ("deployment_id", "team_id", "criticality", "windows", "packages", "last_scan_day")
_STAGE_1_ANSWERS = (
    (re.compile(r"/releases"), "release", _RELEASE),
    (re.compile(r"/advisories"), "advisory", _ADVISORY),
    (re.compile(r"/advisories/[^/]+/exploited"), "advisory", _ADVISORY),
    (re.compile(r"/deployments/[^/]+/(scans|changes)"), "deployment", _DEPLOYMENT),
    (re.compile(r"/tokens"), "token", ("team_id", "role", "day")),
    (re.compile(r"/plans"), "plan", ("day", "slots", "upgrades")),
)
_NESTED = {"ranges": ("introduced", "fixed"), "packages": ("package", "version"),
           "upgrades": ("deployment_id", "package", "version")}


def _ordered(value, order):
    """`value` with its fields in `order` (any others after them, as they were)."""
    first = {name: value[name] for name in order if name in value}
    return {**first, **{k: v for k, v in value.items() if k not in first}}


def _stage_1_answer(path, status, response):
    """A stored stage-1 answer with its fields back in the order the stage-1 service wrote."""
    if status not in (200, 201) or not isinstance(response, dict):
        return response
    for pattern, name, order in _STAGE_1_ANSWERS:
        if pattern.fullmatch(path) and set(response) == {name}:
            record = _ordered(response[name], order)
            for field, inner in _NESTED.items():
                if isinstance(record.get(field), list):
                    record[field] = [_ordered(row, inner) for row in record[field]]
            return {name: record}
    return response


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
        "yanks": [], "freezes": [],
        "keys": [{**done, "response": _stage_1_answer(done["path"], done["status"],
                                                      done["response"])}
                 for done in state["keys"]]}


def load(raw):
    """The `Store` an export document describes; `validation.Invalid` for anything else."""
    document = validation.parse_json(raw)
    if not isinstance(document, dict) or set(document) != {"format", "mac", "state"} \
            or document["format"] not in (FORMAT, FORMAT_STAGE_1) \
            or not isinstance(document["mac"], str):
        raise validation.Invalid("not an export of this service")
    stage_1 = document["format"] == FORMAT_STAGE_1
    expected = _mac(_canonical(document["state"], stage_1).encode("ascii"))
    if not hmac.compare_digest(document["mac"].encode("utf-8"), expected.encode("ascii")):
        raise validation.Invalid("the document was not produced by this service")
    try:
        state = _from_stage_1(document["state"]) if stage_1 else document["state"]
        return Store.from_doc(state)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise validation.Invalid("the document cannot be restored") from None
