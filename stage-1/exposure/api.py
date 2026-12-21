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
from urllib.parse import parse_qs, unquote, urlsplit

from . import planner, transfer, validation
from .journal import Journal
from .store import Store, vtext, vtuple

Route = namedtuple("Route", "method pattern name roles target parse")

ROUTES = [Route(m, re.compile(p), n, r, t, f) for m, p, n, r, t, f in [
    ("GET", "/health", "health", None, None, None),
    ("POST", "/_test/reset", "reset", None, None, None),
    ("GET", "/_test/export", "export", None, None, None),
    ("POST", "/_test/import", "import_state", None, None, None),
    ("POST", "/tokens", "token", {"ops"}, None, validation.parse_token),
    ("POST", "/releases", "release", {"feed"}, None, validation.parse_release),
    ("POST", "/advisories", "advisory", {"feed"}, None, validation.parse_advisory),
    ("GET", "/advisories/([^/]+)", "get_advisory", {"ops"}, "advisory", None),
    ("POST", "/advisories/([^/]+)/exploited", "exploited", {"feed"}, "advisory",
     validation.parse_exploited),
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
        """Answer one request. Returns (status, body bytes or None)."""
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
        return status, payload if payload is None or isinstance(payload, bytes) \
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
            self._exported = (self.store, self.store.changes, transfer.dump(self.store))
        return 200, self._exported[2]

    # ---- reads ------------------------------------------------------------------------

    def _get_deployment(self, route, args, _url, headers, _raw):
        caller = self._authenticate(route, headers)
        found = self._path_target(route, args, caller)
        return 200, {"deployment": self.store.deployment_doc(found["deployment_id"])}

    def _get_advisory(self, route, args, _url, headers, _raw):
        caller = self._authenticate(route, headers)
        return 200, {"advisory": self.store.advisory_doc(
            self._path_target(route, args, caller))}

    def _get_exposures(self, route, _args, url, headers, _raw):
        caller = self._authenticate(route, headers)
        query = parse_qs(url.query, keep_blank_values=True)
        team_id = caller[5:] if caller.startswith("team:") else None
        named = query.get("deployment_id", [None])[0]
        if named is not None:
            found = self.store.deployments.get(named)
            if found is None or (team_id is not None and found["team_id"] != team_id):
                raise Refused(404, "not_found", "no such deployment")
        dep_id, limit, after = validation.parse_exposure_query(query)
        listed, more = self.store.exposure_page(team_id, dep_id, after, limit)
        return 200, {"exposures": listed, "has_more": more}

    def _get_summary(self, route, _args, _url, headers, _raw):
        self._authenticate(route, headers)
        return 200, self.store.summary()

    # ---- changes ----------------------------------------------------------------------

    def _change_request(self, route, args, url, headers, raw):
        caller = self._authenticate(route, headers)
        target = self._path_target(route, args, caller)
        key = validation.idempotency_key(headers.get("Idempotency-Key"))
        parsed = validation.parse_json(raw)
        body = route.parse(parsed)
        canonical = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
        done = self.store.keys.get((caller, key))
        if done is not None:
            if done["path"] == url.path and done["body"] == canonical:
                return done["status"], done["response"]
            raise Refused(409, "idempotency_key_reuse",
                          "this Idempotency-Key was used for another request")
        if body["day"] < self.store.day:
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

    _token = _release = _advisory = _exploited = _scan = _change = _plan = _change_request

    @staticmethod
    def _refuse(status, code, message):
        return (*_error(status, code, message), None)

    def _do_release(self, _caller, _target, body):
        if self.store.released(body["package"], vtuple(body["version"])):
            return self._refuse(409, "already_released", "that version is already released")
        return 201, {"release": dict(body)}, {"op": "release", **body}

    def _do_advisory(self, _caller, _target, body):
        if body["advisory_id"] in self.store.advisories:
            return self._refuse(409, "already_exists", "that advisory already exists")
        advisory = {k: v for k, v in body.items() if k != "day"}
        advisory.update(published_day=body["day"], exploited_day=None)
        return (201, {"advisory": self.store.advisory_doc(advisory)},
                {"op": "advisory", "advisory": advisory, "day": body["day"]})

    def _do_exploited(self, _caller, advisory, body):
        if advisory["exploited_day"] is not None:
            return self._refuse(409, "already_exploited", "that advisory is already exploited")
        flagged = self.store.advisory_doc({**advisory, "exploited_day": body["day"]})
        return (200, {"advisory": flagged},
                {"op": "exploited", "advisory_id": advisory["advisory_id"], "day": body["day"]})

    def _do_scan(self, _caller, deployment, body):
        for package, version in body["packages"].items():
            if not self.store.released(package, vtuple(version)):
                return self._refuse(409, "unknown_release",
                                    f"{package} {version} has not been released")
        scanned = self.store.deployment_doc(
            deployment["deployment_id"], last_scan_day=body["day"],
            packages={p: vtuple(v) for p, v in body["packages"].items()})
        return (200, {"deployment": scanned},
                {"op": "scan", "deployment_id": deployment["deployment_id"],
                 "packages": body["packages"], "day": body["day"]})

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
        upgrades = planner.plan_upgrades(body["day"], body["slots"], self.store.planner_view())
        plan = {"day": body["day"], "slots": body["slots"],
                "upgrades": [{"deployment_id": u["deployment_id"], "package": u["package"],
                              "version": u["version"] if isinstance(u["version"], str)
                              else vtext(u["version"])} for u in upgrades]}
        return 201, {"plan": plan}, {"op": "plan", "plan": plan, "day": body["day"]}
