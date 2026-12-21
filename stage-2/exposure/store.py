"""The service state and the changes that can be made to it (spec §1, §8, §9).

`Store` is plain in-memory state. Every change arrives as an *entry* (a JSON-able dict) and
goes through `apply`, the single place state changes: live requests and journal replay use the
same code, so a restart rebuilds exactly what was answered. `apply` never fails on an entry
the request layer built.

Callers are named by a string: "ops", "feed", "scanner" or "team:<team_id>".
"""

import bisect
from functools import lru_cache
from types import SimpleNamespace

from . import domain


@lru_cache(maxsize=None)
def vtuple(text):
    """A version text as comparable numbers."""
    return domain.parse_version(text)


def vtext(version):
    """The text of a version tuple."""
    return "%d.%d.%d" % version


class Store:  # pylint: disable=too-many-instance-attributes,too-many-public-methods
    """Everything the service knows."""

    def __init__(self):
        self.day = 0                    # the highest accepted day
        self.changes = 0                # counts changes: cache key for derived answers
        self.teams = []
        self.deployments = {}           # id -> record, see `_new_deployment`
        self.dep_order = []
        self.tokens = {}                # token -> caller
        self.token_history = set()      # every token any caller holds or has held
        self.releases = {}              # package -> sorted list of version tuples
        self.release_log = []
        self.advisories = {}            # id -> advisory record, see `_apply_advisory`
        self.by_package = {}            # package -> advisory ids
        self.exposures = {}             # deployment id -> {advisory id -> exposure}
        self.plans = {}                 # day -> plan
        self.change_log = []
        self.keys = {}                  # (caller, Idempotency-Key) -> completed request
        self._summary = (None, None)    # (changes, answer)

    # ---- building ---------------------------------------------------------------------

    @classmethod
    def from_reset(cls, body):
        """The state after a valid `POST /_test/reset` body."""
        store = cls()
        store.teams = [t["team_id"] for t in body["teams"]]
        store.tokens = {t["token"]: "team:" + t["team_id"] for t in body["teams"]}
        for role in ("feed", "scanner", "ops"):
            store.tokens[body[role + "_token"]] = role
        store.token_history = set(store.tokens)
        for row in body["deployments"]:
            store.deployments[row["deployment_id"]] = {
                "deployment_id": row["deployment_id"], "team_id": row["team_id"],
                "criticality": row["criticality"], "windows": list(row["windows"]),
                "packages": {}, "last_scan_day": None}
        store.dep_order = sorted(store.deployments)
        return store

    def to_doc(self):
        """Everything, as a JSON-able document (spec §13); `from_doc` is its inverse."""
        return {
            "day": self.day, "teams": self.teams,
            "deployments": [
                {**d, "packages": {p: vtext(v) for p, v in d["packages"].items()}}
                for d in (self.deployments[i] for i in self.dep_order)],
            "tokens": self.tokens, "token_history": sorted(self.token_history),
            "releases": self.release_log,
            "advisories": [{k: v for k, v in a.items() if k != "parsed"}
                           for a in self.advisories.values()],
            "exposures": [{"deployment_id": d, "advisory_id": a, **e,
                           "version": vtext(e["version"])}
                          for d in self.dep_order for a, e in sorted(self.exposures.get(d, {}).items())],
            "plans": [self.plans[d] for d in sorted(self.plans)],
            "changes": self.change_log, "keys": list(self.keys.values())}

    @classmethod
    def from_doc(cls, doc):
        """The state a `to_doc` document describes."""
        store = cls()
        store.day, store.teams = doc["day"], list(doc["teams"])
        for row in doc["deployments"]:
            store.deployments[row["deployment_id"]] = {
                **row, "windows": list(row["windows"]),
                "packages": {p: vtuple(v) for p, v in row["packages"].items()}}
        store.dep_order = sorted(store.deployments)
        store.tokens, store.token_history = dict(doc["tokens"]), set(doc["token_history"])
        for row in doc["releases"]:
            store._apply_release(row)
        for row in doc["advisories"]:
            store._add_advisory(row)
        for row in doc["exposures"]:
            store.exposures.setdefault(row["deployment_id"], {})[row["advisory_id"]] = {
                "package": row["package"], "version": vtuple(row["version"]),
                "opened_day": row["opened_day"], "fix_by": row["fix_by"]}
        store.plans = {plan["day"]: plan for plan in doc["plans"]}
        store.change_log = list(doc["changes"])
        store.keys = {(k["caller"], k["key"]): k for k in doc["keys"]}
        return store

    # ---- changing ---------------------------------------------------------------------

    def apply(self, entry):
        """Make the change `entry` describes, and remember its completed request."""
        getattr(self, "_apply_" + entry["op"])(entry)
        if "day" in entry:
            self.day = max(self.day, entry["day"])
        done = entry.get("done")
        if done:
            self.keys[(done["caller"], done["key"])] = done
        self.changes += 1

    def _apply_none(self, entry):
        """A refusal: it changes nothing but its completed request."""

    def _apply_release(self, entry):
        self.release_log.append({"package": entry["package"], "version": entry["version"],
                                 "day": entry["day"]})
        bisect.insort(self.releases.setdefault(entry["package"], []), vtuple(entry["version"]))

    def _apply_advisory(self, entry):
        advisory = self._add_advisory(entry["advisory"])
        for dep_id in self.dep_order:
            version = self.deployments[dep_id]["packages"].get(advisory["package"])
            if version is not None and domain.inside(version, advisory["parsed"]):
                self.exposures.setdefault(dep_id, {})[advisory["advisory_id"]] = \
                    self._opened(advisory, version, entry["day"])

    def _add_advisory(self, row):
        advisory = {**row, "parsed": domain.parse_ranges(row["ranges"])}
        self.advisories[row["advisory_id"]] = advisory
        self.by_package.setdefault(row["package"], []).append(row["advisory_id"])
        return advisory

    @staticmethod
    def _opened(advisory, version, day):
        return {"package": advisory["package"], "version": version, "opened_day": day,
                "fix_by": domain.fix_by(day, advisory["severity"])}

    def _apply_exploited(self, entry):
        self.advisories[entry["advisory_id"]]["exploited_day"] = entry["day"]

    def _apply_scan(self, entry):
        dep_id, day = entry["deployment_id"], entry["day"]
        record = self.deployments[dep_id]
        record["packages"] = {p: vtuple(v) for p, v in entry["packages"].items()}
        record["last_scan_day"] = day
        held, found = self.exposures.get(dep_id, {}), {}
        for package, version in record["packages"].items():
            for advisory_id in self.by_package.get(package, ()):
                advisory = self.advisories[advisory_id]
                if not domain.inside(version, advisory["parsed"]):
                    continue
                if advisory_id in held:
                    found[advisory_id] = {**held[advisory_id], "version": version}
                else:
                    found[advisory_id] = self._opened(advisory, version, day)
        if found:
            self.exposures[dep_id] = found
        else:
            self.exposures.pop(dep_id, None)

    def _apply_change(self, entry):
        record = self.deployments[entry["deployment_id"]]
        for name in ("criticality", "windows"):
            if name in entry:
                record[name] = list(entry[name]) if name == "windows" else entry[name]
        self.change_log.append({k: v for k, v in entry.items() if k not in ("op", "done")})

    def _apply_token(self, entry):
        for token in [t for t, caller in self.tokens.items() if caller == entry["caller"]]:
            del self.tokens[token]
        self.tokens[entry["token"]] = entry["caller"]
        self.token_history.add(entry["token"])

    def _apply_plan(self, entry):
        self.plans[entry["plan"]["day"]] = entry["plan"]

    # ---- asking -----------------------------------------------------------------------

    def released(self, package, version):
        """Whether `version` (a tuple) of `package` has been released."""
        known = self.releases.get(package, ())
        at = bisect.bisect_left(known, version)
        return at < len(known) and known[at] == version

    def deployment_doc(self, dep_id, **over):
        """A deployment's record (spec §8); `over` gives fields as they will be."""
        record = {**self.deployments[dep_id], **over}
        return {"deployment_id": dep_id, "team_id": record["team_id"],
                "criticality": record["criticality"], "windows": list(record["windows"]),
                "packages": [{"package": p, "version": vtext(v)}
                             for p, v in sorted(record["packages"].items())],
                "last_scan_day": record["last_scan_day"]}

    @staticmethod
    def advisory_doc(advisory):
        """An advisory (spec §7)."""
        return {"advisory_id": advisory["advisory_id"], "package": advisory["package"],
                "ranges": [dict(r) for r in advisory["ranges"]],
                "severity": advisory["severity"], "likelihood": advisory["likelihood"],
                "published_day": advisory["published_day"],
                "exploited_day": advisory["exploited_day"]}

    def exposure_doc(self, dep_id, advisory_id, exposure):
        """An exposure (spec §9)."""
        return {"deployment_id": dep_id, "advisory_id": advisory_id,
                "package": exposure["package"], "version": vtext(exposure["version"]),
                "opened_day": exposure["opened_day"], "fix_by": exposure["fix_by"],
                "exploited": self.advisories[advisory_id]["exploited_day"] is not None,
                "overdue": self.day > exposure["fix_by"]}

    def exposure_page(self, team_id, dep_id, after, limit):
        """(exposures, has_more) in (deployment, advisory) order, strictly after `after`."""
        listed = []
        for current in ([dep_id] if dep_id else self.dep_order):
            if team_id is not None and self.deployments[current]["team_id"] != team_id:
                continue
            if after is not None and current < after[0]:
                continue
            held = self.exposures.get(current, {})
            for advisory_id in sorted(held):
                if after is not None and (current, advisory_id) <= after:
                    continue
                if len(listed) == limit:
                    return listed, True
                listed.append(self.exposure_doc(current, advisory_id, held[advisory_id]))
        return listed, False

    def summary(self):
        """The fleet as of the highest accepted day (spec §11)."""
        if self._summary[0] == self.changes:
            return self._summary[1]
        open_count = overdue = exploited_open = risk = 0
        for dep_id, held in self.exposures.items():
            criticality = self.deployments[dep_id]["criticality"]
            for advisory_id, exposure in held.items():
                advisory = self.advisories[advisory_id]
                open_count += 1
                overdue += self.day > exposure["fix_by"]
                exploited_open += advisory["exploited_day"] is not None
                risk += domain.weight(criticality, advisory["severity"],
                                      advisory["exploited_day"], exposure["fix_by"], self.day)
        answer = {"day": self.day, "open_exposures": open_count, "overdue": overdue,
                  "exploited_open": exploited_open, "risk": risk}
        self._summary = (self.changes, answer)
        return answer

    def planner_view(self):
        """What the planner may read (the contract of `planner.plan_upgrades`)."""
        return SimpleNamespace(
            deployments={i: {"criticality": d["criticality"], "windows": set(d["windows"]),
                             "packages": dict(d["packages"])}
                         for i, d in self.deployments.items()},
            releases=self.releases,
            advisories={i: {"package": a["package"], "ranges": a["parsed"],
                            "severity": a["severity"], "exploited_day": a["exploited_day"]}
                        for i, a in self.advisories.items()},
            exposures=[{"deployment_id": d, "advisory_id": a, "fix_by": e["fix_by"]}
                       for d in self.dep_order for a, e in self.exposures.get(d, {}).items()])
