"""The endpoints: one `Service.handle` call per HTTP request (spec §4-§13).

Checks run in the spec's order: token, permission, ids in the path, body, repeated key,
stale_time, state. Every accepted change, and every refusal that carries an Idempotency-Key,
is journaled before the response is returned.
"""

import json
import re
import sys
import threading
from collections import namedtuple
from collections.abc import Mapping
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit

from . import acceptances, dashboard, planner, revisions, transfer, validation
from .journal import Journal
from .store import Store, vkey

LATE = 14      # stage 4: how many days below the highest accepted day a scan may be dated

Route = namedtuple("Route", "method pattern name roles target parse")

ROUTES = [Route(m, re.compile(p), n, r, t, f) for m, p, n, r, t, f in [
    ("GET", "/health", "health", None, None, None),
    ("GET", "/dashboard", "get_dashboard", None, None, None),
    ("POST", "/_test/reset", "reset", None, None, None),
    ("GET", "/_test/export", "export", None, None, None),
    ("POST", "/_test/import", "import_state", None, None, None),
    ("POST", "/tokens", "token", {"ops"}, None, validation.parse_token),
    ("POST", "/releases", "release", {"feed"}, None, validation.parse_release),
    ("POST", "/yanks", "yank", {"feed"}, None, validation.parse_yank),
    ("POST", "/freezes", "freeze", {"team", "ops"}, None, validation.parse_freeze),
    ("POST", "/advisories", "advisory", {"feed"}, None, validation.parse_advisory),
    ("GET", "/advisories/([^/]+)", "get_advisory", {"ops"}, "advisory", None),
    ("POST", "/advisories/([^/]+)/exploited", "exploited", {"feed"}, "advisory",
     validation.parse_exploited),
    ("POST", "/advisories/([^/]+)/amendments", "amendment", {"feed"}, "advisory",
     validation.parse_amendment),
    ("POST", "/advisories/([^/]+)/withdrawal", "withdrawal", {"feed"}, "advisory",
     validation.parse_withdrawal),
    ("POST", "/acceptances", "acceptance", {"team", "ops"}, None, validation.parse_acceptance),
    ("POST", "/deployments/([^/]+)/scans", "scan", {"scanner"}, "deployment",
     validation.parse_scan),
    ("GET", "/deployments/([^/]+)", "get_deployment", {"ops", "team"}, "deployment", None),
    ("POST", "/deployments/([^/]+)/changes", "change", {"ops"}, "deployment",
     validation.parse_change),
    ("GET", "/exposures", "get_exposures", {"ops", "team"}, None, None),
    ("POST", "/plans", "plan", {"ops"}, None, validation.parse_plan),
    ("GET", "/summary", "get_summary", {"ops"}, None, None),
]]


class Refused(Exception):
    """A request answered with an error."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _error(status, code, message):
    return status, {"error": {"code": code, "message": message}}


class _OpenPairs(Mapping):
    """The (deployment, advisory) pairs with an open exposure now, as `acceptances` reads them."""

    def __init__(self, store):
        self.store = store

    def __getitem__(self, pair):
        dep_id, advisory_id = pair
        if advisory_id not in self.store.trackers[dep_id].held:
            raise KeyError(pair)
        return SimpleNamespace(open=True)

    def __iter__(self):
        return iter([(d, a) for d, t in self.store.trackers.items() for a in t.held])

    def __len__(self):
        return sum(len(t.held) for t in self.store.trackers.values())

    def __contains__(self, pair):
        dep_id, advisory_id = pair
        tracker = self.store.trackers.get(dep_id)
        return tracker is not None and advisory_id in tracker.held


def _encode(payload):
    return json.dumps(payload, separators=(",", ":")).encode("ascii")


class Service:
    """The whole service behind one lock."""

    def __init__(self, directory):
        self.lock = threading.Lock()
        self.journal = Journal(directory)
        self.store = Store()
        self._exported = (None, None, None)  # (store, its changes, export bytes) last made

    def start(self):
        """Restore what was stored: the last snapshot, then every journaled change."""
        state, entries = self.journal.load()
        if state is not None:
            self.store = Store.from_doc(state)
        for entry in entries:
            self.store.apply(entry)

    # ---- one request ------------------------------------------------------------------

    def handle(self, method, target, headers, raw):
        """Answer one request. Returns (status, body), the body being bytes, a list of byte
        pieces to send one after the other (an export), or None."""
        url = urlsplit(target)
        found = self._route(method, url.path)
        try:
            if isinstance(found, Refused):
                raise found
            route, args = found
            with self.lock:
                answer = getattr(self, "_" + route.name)(route, args, url, headers, raw)
        except Refused as refused:
            answer = _error(refused.status, refused.code, refused.message)
        except validation.Invalid as invalid:
            answer = _error(422, "validation_failed", str(invalid))
        except Exception as error:  # pylint: disable=broad-except
            print(f"internal error on {method} {url.path}: {error!r}", file=sys.stderr)
            answer = _error(500, "internal_error", "the request failed")
        status, payload = answer
        return status, payload if payload is None or isinstance(payload, (bytes, list)) \
            else _encode(payload)

    @staticmethod
    def _route(method, path):
        known = False
        for route in ROUTES:
            found = route.pattern.fullmatch(path)
            if found:
                known = True
                if route.method == method:
                    return route, found.groups()
        if known:
            return Refused(405, "method_not_allowed", "method not allowed")
        return Refused(404, "not_found", "no such endpoint")

    def _authenticate(self, route, headers):
        scheme, _, token = (headers.get("Authorization") or "").partition(" ")
        caller = self.store.tokens.get(token) if scheme.lower() == "bearer" else None
        if caller is None:
            raise Refused(401, "unauthenticated", "missing or unknown token")
        if caller.partition(":")[0] not in route.roles:
            raise Refused(403, "forbidden", "this token may not do that")
        return caller

    def _path_target(self, route, args, caller):
        """The deployment or advisory a path names, or `Refused` 404."""
        if route.target is None:
            return None
        name = unquote(args[0])
        if route.target == "advisory":
            found = self.store.advisories.get(name)
        else:
            found = self.store.deployments.get(name)
            if found and caller.startswith("team:") and found["team_id"] != caller[5:]:
                found = None
        if found is None:
            raise Refused(404, "not_found", f"no such {route.target}")
        return found

    # ---- unauthenticated ---------------------------------------------------------------

    def _health(self, *_):
        return 200, {"status": "ok"}

    def _get_dashboard(self, *_):
        return 200, dashboard.page()

    def _reset(self, _route, _args, _url, _headers, raw):
        return self._replace(Store.from_reset(validation.parse_reset(validation.parse_json(raw))))

    def _import_state(self, _route, _args, _url, _headers, raw):
        return self._replace(transfer.load(raw))

    def _replace(self, store):
        self.journal.snapshot(store.to_doc())
        self.store = store
        return 204, None

    def _export(self, *_):
        cached, changes, _ = self._exported
        if cached is not self.store or changes != self.store.changes:
            self._exported = (self.store, self.store.changes, transfer.pieces(self.store))
        return 200, self._exported[2]

    # ---- reads ------------------------------------------------------------------------

    def _as_of(self, as_of):
        """`as_of` when it names a day that can be read, else the 422."""
        if as_of is not None and not self.store.history_floor <= as_of <= self.store.day:
            raise validation.Invalid(
                f"as_of must be a day from {self.store.history_floor} to {self.store.day}")
        return as_of

    def _known(self, known, as_of):
        """The cutoff of a `known` day (None when there is none to apply), else the 422."""
        if known is None:
            return None
        store = self.store
        if as_of is None or not max(as_of, store.known_floor) <= known <= store.day:
            raise validation.Invalid(
                f"known must be a day from as_of up to {store.day} (and with as_of)")
        return store.cutoff(known)

    def _get_deployment(self, route, args, url, headers, _raw):
        caller = self._authenticate(route, headers)
        found = self._path_target(route, args, caller)
        as_of = self._as_of(validation.parse_as_of(parse_qs(url.query, keep_blank_values=True)))
        if as_of is None:
            return 200, {"deployment": self.store.deployment_doc(found["deployment_id"])}
        return 200, {"deployment": self.store.deployment_doc_at(found["deployment_id"], as_of)}

    def _get_advisory(self, route, args, _url, headers, _raw):
        caller = self._authenticate(route, headers)
        return 200, {"advisory": self.store.advisory_doc(
            self._path_target(route, args, caller))}

    def _get_exposures(self, route, _args, url, headers, _raw):
        caller = self._authenticate(route, headers)
        query = parse_qs(url.query, keep_blank_values=True)
        team_id = caller[5:] if caller.startswith("team:") else None
        dep_id, ecosystem, limit, after, as_of, known = validation.parse_exposure_query(query)
        as_of = self._as_of(as_of)
        cutoff = self._known(known, as_of)
        if dep_id is not None:
            found = self.store.deployments.get(dep_id)
            if found is None or (team_id is not None and found["team_id"] != team_id):
                raise Refused(404, "not_found", "no such deployment")
        day = self.store.day if as_of is None else as_of
        listed, more = self.store.exposure_page(team_id, dep_id, ecosystem, after, limit, day,
                                                cutoff)
        return 200, {"exposures": listed, "has_more": more}

    def _get_summary(self, route, _args, url, headers, _raw):
        self._authenticate(route, headers)
        query = parse_qs(url.query, keep_blank_values=True)
        as_of = self._as_of(validation.parse_as_of(query))
        cutoff = self._known(validation.parse_known(query), as_of)
        return 200, self.store.summary_at(self.store.day if as_of is None else as_of, cutoff)

    # ---- changes ----------------------------------------------------------------------

    def _change_request(self, route, args, url, headers, raw):
        caller = self._authenticate(route, headers)
        try:
            target = self._path_target(route, args, caller)
        except Refused as refused:
            return self._keyed_refusal(refused, caller, url, headers, raw)
        key = validation.idempotency_key(headers.get("Idempotency-Key"))
        parsed = validation.parse_json(raw)
        body = route.parse(parsed, target) if route.name == "amendment" else route.parse(parsed)
        canonical = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
        done = self.store.keys.get((caller, key))
        if done is not None:
            if done["path"] == url.path and done["body"] == canonical:
                return done["status"], done["response"]
            raise Refused(409, "idempotency_key_reuse",
                          "this Idempotency-Key was used for another request")
        if body["day"] < self._oldest_day(route):
            status, response = _error(409, "stale_time", "day is lower than the highest day")
            entry = {"op": "none"}
        else:
            status, response, entry = getattr(self, "_do_" + route.name)(caller, target, body)
            entry = entry or {"op": "none"}
        entry["done"] = {"caller": caller, "key": key, "path": url.path, "body": canonical,
                         "status": status, "response": response}
        self.journal.append(entry)
        self.store.apply(entry)
        return status, response

    def _keyed_refusal(self, refused, caller, url, headers, raw):
        """A refusal for an unknown path id, kept for its Idempotency-Key like any other answer
        (§12): the same request repeated gets it again, whatever has happened since. Without a
        usable key and body there is nothing to keep, and the refusal is just answered."""
        try:
            key = validation.idempotency_key(headers.get("Idempotency-Key"))
            canonical = json.dumps(validation.parse_json(raw), sort_keys=True,
                                   separators=(",", ":"))
        except validation.Invalid:
            raise refused from None
        done = self.store.keys.get((caller, key))
        if done is not None:
            if done["path"] == url.path and done["body"] == canonical:
                return done["status"], done["response"]
            raise Refused(409, "idempotency_key_reuse",
                          "this Idempotency-Key was used for another request")
        status, response = _error(refused.status, refused.code, refused.message)
        entry = {"op": "none", "done": {"caller": caller, "key": key, "path": url.path,
                                        "body": canonical, "status": status,
                                        "response": response}}
        self.journal.append(entry)
        self.store.apply(entry)
        return status, response

    def _oldest_day(self, route):
        """The lowest `day` a request of this kind may carry: the highest accepted day, and for
        a scan up to LATE days below it (and not below what an import left)."""
        if route.name == "scan":
            return max(self.store.day - LATE, self.store.scan_floor)
        return self.store.day

    _token = _release = _yank = _freeze = _advisory = _exploited = _scan = _change = _plan = \
        _amendment = _withdrawal = _acceptance = _change_request

    @staticmethod
    def _refuse(status, code, message):
        return (*_error(status, code, message), None)

    def _do_release(self, _caller, _target, body):
        key = vkey(body["ecosystem"], body["version"])
        if self.store.release_text(body["ecosystem"], body["package"], key) is not None:
            return self._refuse(409, "already_released", "that version is already released")
        return 201, {"release": dict(body)}, {"op": "release", **body}

    def _do_yank(self, _caller, _target, body):
        key = vkey(body["ecosystem"], body["version"])
        released = self.store.release_text(body["ecosystem"], body["package"], key)
        if released is None:
            return self._refuse(409, "unknown_release", "that version has not been released")
        if self.store.is_yanked(body["ecosystem"], body["package"], key):
            return self._refuse(409, "already_yanked", "that release is already yanked")
        yanked = {**body, "version": released}
        return 200, {"yank": yanked}, {"op": "yank", **yanked}

    def _do_freeze(self, caller, _target, body):
        record = self.store.deployments.get(body["deployment_id"])
        if record is None or (caller.startswith("team:") and record["team_id"] != caller[5:]):
            return self._refuse(404, "not_found", "no such deployment")
        return 201, {"freeze": dict(body)}, {"op": "freeze", **body}

    def _do_advisory(self, _caller, _target, body):
        if body["advisory_id"] in self.store.advisories:
            return self._refuse(409, "already_exists", "that advisory already exists")
        advisory = {k: v for k, v in body.items() if k != "day"}
        advisory.update(published_day=body["day"], exploited_day=None)
        return (201, {"advisory": self.store.advisory_doc(advisory)},
                {"op": "advisory", "advisory": advisory, "day": body["day"]})

    def _do_exploited(self, _caller, advisory, body):
        error = revisions.validate_flag(body, advisory)
        if error is not None:
            return self._refuse(error[0], error[1]["code"], error[1]["message"])
        since = body.get("since", body["day"])
        flagged = self.store.advisory_doc({**advisory, "exploited_day": since})
        return (200, {"advisory": flagged},
                {"op": "exploited", "advisory_id": advisory["advisory_id"], "day": body["day"],
                 "since": since})

    def _do_amendment(self, _caller, advisory, body):
        if advisory["withdrawn_day"] is not None:
            return self._refuse(409, "withdrawn", "that advisory is withdrawn")
        amended = {**advisory, **{k: v for k, v in body.items() if k != "day"},
                   "amended_day": body["day"]}
        return (200, {"advisory": self.store.advisory_doc(amended)},
                {"op": "amendment", "advisory_id": advisory["advisory_id"], **body})

    def _do_withdrawal(self, _caller, advisory, body):
        if advisory["withdrawn_day"] is not None:
            return self._refuse(409, "withdrawn", "that advisory is withdrawn")
        withdrawn = {**advisory, "withdrawn_day": body["day"]}
        return (200, {"advisory": self.store.advisory_doc(withdrawn)},
                {"op": "withdrawal", "advisory_id": advisory["advisory_id"], "day": body["day"]})

    def _do_acceptance(self, caller, _target, body):
        error = acceptances.validate(body, caller, SimpleNamespace(
            deployments=self.store.deployments, open_exposures=_OpenPairs(self.store)))
        if error is not None:
            return self._refuse(error[0], error[1]["code"], error[1]["message"])
        accepted = {"deployment_id": body["deployment_id"], "advisory_id": body["advisory_id"],
                    "from": body["day"], "until": body["until"]}
        return 201, {"acceptance": accepted}, {"op": "acceptance", **body}

    def _do_scan(self, _caller, deployment, body):
        running = {}
        for (ecosystem, package), text in body["packages"].items():
            key = vkey(ecosystem, text)
            if self.store.release_text(ecosystem, package, key) is None:
                return self._refuse(409, "unknown_release",
                                    f"{ecosystem} {package} {text} has not been released")
            running[(ecosystem, package)] = (key, text)
        scans = self.store.scans.get(deployment["deployment_id"])
        if scans and body["day"] < scans[-1][0]:     # a late scan: what runs does not change
            scanned = self.store.deployment_doc(deployment["deployment_id"])
        else:
            scanned = self.store.deployment_doc(
                deployment["deployment_id"], last_scan_day=body["day"], packages=running)
        packages = [{"ecosystem": e, "package": p, "version": text}
                    for (e, p), text in body["packages"].items()]
        return (200, {"deployment": scanned},
                {"op": "scan", "deployment_id": deployment["deployment_id"],
                 "packages": packages, "day": body["day"]})

    def _do_change(self, _caller, deployment, body):
        new = {k: v for k, v in body.items() if k != "day"}
        return (200, {"deployment": self.store.deployment_doc(deployment["deployment_id"], **new)},
                {"op": "change", "deployment_id": deployment["deployment_id"], **body})

    def _do_token(self, _caller, _target, body):
        if "team_id" in body and body["team_id"] not in self.store.teams:
            return self._refuse(404, "not_found", "no such team")
        if body["token"] in self.store.token_history:
            return self._refuse(409, "token_taken", "that token is or was held")
        who = {"team_id": body["team_id"]} if "team_id" in body else {"role": body["role"]}
        caller = "team:" + body["team_id"] if "team_id" in body else body["role"]
        return (200, {"token": {**who, "day": body["day"]}},
                {"op": "token", "token": body["token"], "caller": caller, "day": body["day"]})

    def _do_plan(self, _caller, _target, body):
        if body["day"] in self.store.plans:
            return self._refuse(409, "already_planned", "that day already has a plan")
        upgrades = planner.plan_upgrades(
            body["day"], body["slots"], self.store.planner_view(body["day"]))
        plan = {"day": body["day"], "slots": body["slots"],
                "upgrades": [{"deployment_id": u["deployment_id"], "ecosystem": u["ecosystem"],
                              "package": u["package"], "version": u["version"]}
                             for u in upgrades]}
        return 201, {"plan": plan}, {"op": "plan", "plan": plan, "day": body["day"]}
