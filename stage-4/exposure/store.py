"""The service state and the changes that can be made to it (spec §1, §8, §9; stage 2).

`Store` is plain in-memory state. Every change arrives as an *entry* (a JSON-able dict) and
goes through `apply`, the single place state changes: live requests and journal replay use the
same code, so a restart rebuilds exactly what was answered. `apply` never fails on an entry
the request layer built.

A package is named by (ecosystem, name). A version is held as a (key, text) pair: the key
orders and equates versions of its ecosystem, the text is what a request wrote.
Callers are named by a string: "ops", "feed", "scanner" or "team:<team_id>".
"""

import bisect
import json
from functools import lru_cache
from types import SimpleNamespace

from . import deps, domain, versions
from .history import CRITICALITY, FIX_BY, LAST_SCAN, PACKAGES, VIA, WINDOWS, History


def _text_of(done):
    """A completed request as the JSON bytes of an export."""
    return json.dumps(done, separators=(",", ":")).encode("ascii")


@lru_cache(maxsize=None)
def vkey(ecosystem, text):
    """The comparable key of a version text of `ecosystem`."""
    return versions.key(ecosystem, text)


class Store:  # pylint: disable=too-many-instance-attributes,too-many-public-methods
    """Everything the service knows."""

    def __init__(self):
        self.day = 0                    # the highest accepted day
        self.changes = 0                # counts changes: cache key for derived answers
        self.teams = []
        self.deployments = {}           # id -> record, see `from_reset`
        self.dep_order = []
        self.tokens = {}                # token -> caller
        self.token_history = set()      # every token any caller holds or has held
        self.releases = {}              # (ecosystem, package) -> sorted [(key, text, requires)]
        self.release_log = []
        self.yanked = set()             # (ecosystem, package, key)
        self.yank_log = []
        self.freezes = {}               # deployment id -> [(from, until)]
        self.freeze_log = []
        self.advisories = {}            # id -> advisory record, see `_add_advisory`
        self.by_package = {}            # (ecosystem, package) -> advisory ids
        self.exposures = {}             # deployment id -> {advisory id -> exposure}
        self.plans = {}                 # day -> plan
        self.change_log = []
        self.keys = {}                  # (caller, Idempotency-Key) -> completed request
        self._key_text = {}             # the same, as the JSON bytes an export holds
        self._summary = (None, None)    # (changes, answer)
        self.history_floor = 0          # the earliest day `as_of` may read (imports raise it)
        self.history = History()
        self._summary_at = {}           # day -> (changes it was made at, answer)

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
                "packages": {}, "last_scan_day": None, "via": {}}
        store.dep_order = sorted(store.deployments)
        store.history = History.starting_at(0, store.deployments, {})
        return store

    def to_doc(self):
        """Everything, as a JSON-able document (spec §13); `from_doc` is its inverse."""
        return {
            "day": self.day, "history_floor": self.history_floor, "teams": self.teams,
            "deployments": [
                {k: v for k, v in d.items() if k != "via"} | {
                    "packages": [{"ecosystem": e, "package": p, "version": text}
                                 for (e, p), (_, text) in sorted(d["packages"].items())]}
                for d in (self.deployments[i] for i in self.dep_order)],
            "tokens": self.tokens, "token_history": sorted(self.token_history),
            "releases": self.release_log, "yanks": self.yank_log, "freezes": self.freeze_log,
            "advisories": [{k: v for k, v in a.items() if k != "parsed"}
                           for a in self.advisories.values()],
            "exposures": [{"deployment_id": d, "advisory_id": a, "ecosystem": e["ecosystem"],
                           "package": e["package"], "version": e["version"],
                           "opened_day": e["opened_day"], "fix_by": e["fix_by"]}
                          for d in self.dep_order for a, e in sorted(self.exposures.get(d, {}).items())],
            "plans": [self.plans[d] for d in sorted(self.plans)],
            "history": self.history.to_doc(self.dep_order),
            "changes": self.change_log, "keys": list(self.keys.values())}

    @classmethod
    def from_doc(cls, doc):
        """The state a `to_doc` document describes."""
        store = cls()
        store.day, store.teams = doc["day"], list(doc["teams"])
        store.history_floor = doc["history_floor"]
        for row in doc["deployments"]:
            store.deployments[row["deployment_id"]] = {
                **row, "windows": list(row["windows"]),
                "packages": {(p["ecosystem"], p["package"]):
                             (vkey(p["ecosystem"], p["version"]), p["version"])
                             for p in row["packages"]}, "via": {}}
        store.dep_order = sorted(store.deployments)
        store.tokens, store.token_history = dict(doc["tokens"]), set(doc["token_history"])
        for row in doc["releases"]:
            store._apply_release(row)
        for row in doc["yanks"]:
            store._apply_yank(row)
        for row in doc["freezes"]:
            store._apply_freeze(row)
        for row in doc["advisories"]:
            store._add_advisory(row)
        for row in doc["exposures"]:
            store.exposures.setdefault(row["deployment_id"], {})[row["advisory_id"]] = {
                "ecosystem": row["ecosystem"], "package": row["package"],
                "key": vkey(row["ecosystem"], row["version"]), "version": row["version"],
                "opened_day": row["opened_day"], "fix_by": row["fix_by"]}
        for record in store.deployments.values():
            record["via"] = store._via(record["packages"])
        store.history = (History.from_doc(doc["history"], vkey) if "history" in doc else
                         History.starting_at(store.history_floor, store.deployments,
                                             store.exposures))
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
            self._key_text[(done["caller"], done["key"])] = _text_of(done)
        self.changes += 1

    def _apply_none(self, entry):
        """A refusal: it changes nothing but its completed request."""

    def _apply_release(self, entry):
        ecosystem = entry["ecosystem"]
        self.release_log.append({"ecosystem": ecosystem, "package": entry["package"],
                                 "version": entry["version"], "day": entry["day"],
                                 "requires": entry["requires"]})
        requires = [(one["package"], domain.parse_ranges(ecosystem, [one["range"]])[0])
                    for one in entry["requires"]]
        known = self.releases.setdefault((ecosystem, entry["package"]), [])
        bisect.insort(known, (vkey(ecosystem, entry["version"]), entry["version"], requires))

    def _apply_yank(self, entry):
        self.yank_log.append({"ecosystem": entry["ecosystem"], "package": entry["package"],
                              "version": entry["version"], "day": entry["day"]})
        self.yanked.add((entry["ecosystem"], entry["package"],
                         vkey(entry["ecosystem"], entry["version"])))

    def _apply_freeze(self, entry):
        self.freeze_log.append({k: entry[k] for k in ("deployment_id", "from", "until", "day")})
        self.freezes.setdefault(entry["deployment_id"], []).append(
            (entry["from"], entry["until"]))

    def _apply_advisory(self, entry):
        advisory = self._add_advisory(entry["advisory"])
        name = (advisory["ecosystem"], advisory["package"])
        for dep_id in self.dep_order:
            running = self.deployments[dep_id]["packages"].get(name)
            if running is not None and domain.inside(running[0], advisory["parsed"]):
                opened = self.exposures.setdefault(dep_id, {})[advisory["advisory_id"]] = \
                    self._opened(advisory, running, entry["day"])
                self.history.open(dep_id, advisory["advisory_id"], entry["day"],
                                  opened["fix_by"], running[1])

    def _add_advisory(self, row):
        advisory = {**row, "parsed": domain.parse_ranges(row["ecosystem"], row["ranges"])}
        self.advisories[row["advisory_id"]] = advisory
        self.by_package.setdefault((row["ecosystem"], row["package"]), []).append(
            row["advisory_id"])
        return advisory

    @staticmethod
    def _opened(advisory, running, day):
        return {"ecosystem": advisory["ecosystem"], "package": advisory["package"],
                "key": running[0], "version": running[1], "opened_day": day,
                "fix_by": domain.fix_by(day, advisory["severity"])}

    def _apply_exploited(self, entry):
        self.advisories[entry["advisory_id"]]["exploited_day"] = entry["day"]

    def _apply_scan(self, entry):
        dep_id, day = entry["deployment_id"], entry["day"]
        record = self.deployments[dep_id]
        record["packages"] = {(p["ecosystem"], p["package"]):
                              (vkey(p["ecosystem"], p["version"]), p["version"])
                              for p in entry["packages"]}
        record["last_scan_day"] = day
        record["via"] = self._via(record["packages"])
        held, found = self.exposures.get(dep_id, {}), {}
        for name, running in record["packages"].items():
            for advisory_id in self.by_package.get(name, ()):
                advisory = self.advisories[advisory_id]
                if not domain.inside(running[0], advisory["parsed"]):
                    continue
                if advisory_id in held:
                    found[advisory_id] = {**held[advisory_id], "key": running[0],
                                          "version": running[1]}
                else:
                    found[advisory_id] = self._opened(advisory, running, day)
        for advisory_id in held:
            if advisory_id not in found:
                self.history.close(dep_id, advisory_id, day)
        for advisory_id, exposure in found.items():
            if advisory_id not in held:
                self.history.open(dep_id, advisory_id, day, exposure["fix_by"], exposure["version"])
            elif exposure["version"] != held[advisory_id]["version"]:
                self.history.moved(dep_id, advisory_id, day, exposure["version"])
        self.history.record(dep_id, day, record)
        if found:
            self.exposures[dep_id] = found
        else:
            self.exposures.pop(dep_id, None)

    def _apply_change(self, entry):
        record = self.deployments[entry["deployment_id"]]
        for name in ("criticality", "windows"):
            if name in entry:
                record[name] = list(entry[name]) if name == "windows" else entry[name]
        self.history.record(entry["deployment_id"], entry["day"], record)
        self.change_log.append({k: v for k, v in entry.items() if k not in ("op", "done")})

    def _apply_token(self, entry):
        for token in [t for t, caller in self.tokens.items() if caller == entry["caller"]]:
            del self.tokens[token]
        self.tokens[entry["token"]] = entry["caller"]
        self.token_history.add(entry["token"])

    def _apply_plan(self, entry):
        self.plans[entry["plan"]["day"]] = entry["plan"]

    # ---- asking -----------------------------------------------------------------------

    def release_text(self, ecosystem, package, key):
        """The text a version was released as, or None when it was not released."""
        known = self.releases.get((ecosystem, package), ())
        at = bisect.bisect_left(known, (key,))
        return known[at][1] if at < len(known) and known[at][0] == key else None

    def is_yanked(self, ecosystem, package, key):
        """Whether the release was yanked."""
        return (ecosystem, package, key) in self.yanked

    def frozen_on(self, dep_id, day):
        """Whether a deployment is frozen on `day`."""
        return any(first <= day <= last for first, last in self.freezes.get(dep_id, ()))

    def deployment_doc(self, dep_id, **over):
        """A deployment's record (spec §8); `over` gives fields as they will be."""
        record = {**self.deployments[dep_id], **over}
        return {"deployment_id": dep_id, "team_id": record["team_id"],
                "criticality": record["criticality"], "windows": list(record["windows"]),
                "packages": [{"ecosystem": e, "package": p, "version": text}
                             for (e, p), (_, text) in sorted(record["packages"].items())],
                "last_scan_day": record["last_scan_day"]}

    @staticmethod
    def advisory_doc(advisory):
        """An advisory (spec §7)."""
        return {"advisory_id": advisory["advisory_id"], "ecosystem": advisory["ecosystem"],
                "package": advisory["package"],
                "ranges": [dict(r) for r in advisory["ranges"]],
                "severity": advisory["severity"], "likelihood": advisory["likelihood"],
                "published_day": advisory["published_day"],
                "exploited_day": advisory["exploited_day"]}

    def key_texts(self):
        """The completed requests as JSON (ASCII bytes), in the order of `to_doc`'s "keys"."""
        for name, done in self.keys.items():
            text = self._key_text.get(name)
            if text is None:
                text = self._key_text[name] = _text_of(done)
            yield text

    def requires_of(self, name, key):
        """What the release of (ecosystem, package) `name` at version `key` requires:
        [(package, (introduced key or None, fixed key or None))]; [] when it lists none."""
        known = self.releases.get(name, ())
        at = bisect.bisect_left(known, (key,))
        return known[at][2] if at < len(known) and known[at][0] == key else []

    def _via(self, packages):
        """For each package a deployment runs, the top-level packages that bring it in."""
        if not packages:
            return {}
        return deps.via({name: running[0] for name, running in packages.items()},
                        self.requires_of)

    def exposure_doc(self, dep_id, advisory_id, exposure):
        """An exposure (spec §9, stage 3)."""
        name = (exposure["ecosystem"], exposure["package"])
        return {"deployment_id": dep_id, "advisory_id": advisory_id,
                "ecosystem": exposure["ecosystem"], "package": exposure["package"],
                "version": exposure["version"],
                "via": self.deployments[dep_id]["via"].get(name, []),
                "opened_day": exposure["opened_day"], "fix_by": exposure["fix_by"],
                "exploited": self.advisories[advisory_id]["exploited_day"] is not None,
                "overdue": self.day > exposure["fix_by"]}

    def exposure_page(self, team_id, dep_id, ecosystem, after, limit):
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
                if ecosystem is not None and held[advisory_id]["ecosystem"] != ecosystem:
                    continue
                if len(listed) == limit:
                    return listed, True
                listed.append(self.exposure_doc(current, advisory_id, held[advisory_id]))
        return listed, False

    # ---- reading the past (`as_of`) ----------------------------------------------------

    def _snapshot_via(self, snapshot):
        """The via map of a deployment snapshot, worked out once."""
        if snapshot[VIA] is None:
            snapshot[VIA] = self._via(snapshot[PACKAGES])
        return snapshot[VIA]

    def exposure_doc_at(self, dep_id, advisory_id, episode, day, snapshot):
        """An exposure as it stood at the end of `day`."""
        advisory = self.advisories[advisory_id]
        name = (advisory["ecosystem"], advisory["package"])
        exploited = advisory["exploited_day"]
        return {"deployment_id": dep_id, "advisory_id": advisory_id,
                "ecosystem": name[0], "package": name[1],
                "version": self.history.version_at(episode, day),
                "via": self._snapshot_via(snapshot).get(name, []),
                "opened_day": episode[0], "fix_by": episode[FIX_BY],
                "exploited": exploited is not None and exploited <= day,
                "overdue": day > episode[FIX_BY]}

    def exposure_page_at(self, team_id, dep_id, ecosystem, after, limit, day):
        """`exposure_page` for the end of `day`."""
        listed = []
        for current in ([dep_id] if dep_id else self.dep_order):
            if team_id is not None and self.deployments[current]["team_id"] != team_id:
                continue
            if after is not None and current < after[0]:
                continue
            snapshot = None
            for advisory_id in sorted(self.history.episodes.get(current, ())):
                if after is not None and (current, advisory_id) <= after:
                    continue
                episode = self.history.episode_at(current, advisory_id, day)
                if episode is None or (ecosystem is not None
                                       and self.advisories[advisory_id]["ecosystem"] != ecosystem):
                    continue
                if len(listed) == limit:
                    return listed, True
                if snapshot is None:
                    snapshot = self.history.snapshot_at(current, day)
                listed.append(self.exposure_doc_at(current, advisory_id, episode, day, snapshot))
        return listed, False

    def summary_at(self, day):
        """`summary` for the end of `day`, with the weights of that day."""
        cached = self._summary_at.get(day)
        stamp = self.changes if day == self.day else None
        if cached is not None and cached[0] == stamp:
            return cached[1]
        open_count = overdue = exploited_open = risk = 0
        for dep_id, by_advisory in self.history.episodes.items():
            criticality = self.history.snapshot_at(dep_id, day)[CRITICALITY]
            for advisory_id in by_advisory:
                episode = self.history.episode_at(dep_id, advisory_id, day)
                if episode is None:
                    continue
                advisory = self.advisories[advisory_id]
                exploited = advisory["exploited_day"]
                open_count += 1
                overdue += day > episode[FIX_BY]
                exploited_open += exploited is not None and exploited <= day
                risk += domain.weight(criticality, advisory["severity"], exploited,
                                      episode[FIX_BY], day)
        answer = {"day": day, "open_exposures": open_count, "overdue": overdue,
                  "exploited_open": exploited_open, "risk": risk}
        self._summary_at[day] = (stamp, answer)
        return answer

    def deployment_doc_at(self, dep_id, day):
        """A deployment as it stood at the end of `day`."""
        snapshot = self.history.snapshot_at(dep_id, day)
        return {"deployment_id": dep_id, "team_id": self.deployments[dep_id]["team_id"],
                "criticality": snapshot[CRITICALITY], "windows": list(snapshot[WINDOWS]),
                "packages": [{"ecosystem": e, "package": p, "version": text}
                             for (e, p), (_, text) in sorted(snapshot[PACKAGES].items())],
                "last_scan_day": snapshot[LAST_SCAN]}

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

    def planner_view(self, day):
        """What the planner may read on plan day `day` (the contract of `planner.plan_upgrades`)."""
        return SimpleNamespace(
            deployments={i: {"criticality": d["criticality"], "windows": set(d["windows"]),
                             "frozen": self.frozen_on(i, day),
                             "packages": {name: running[0]
                                          for name, running in d["packages"].items()}}
                         for i, d in self.deployments.items()},
            releases={name: [(key, text, requires) for key, text, requires in known
                             if (name[0], name[1], key) not in self.yanked]
                      for name, known in self.releases.items()},
            requires_of=self.requires_of,
            advisories={i: {"ecosystem": a["ecosystem"], "package": a["package"],
                            "ranges": a["parsed"], "severity": a["severity"],
                            "exploited_day": a["exploited_day"], "likelihood": a["likelihood"],
                            "published_day": a["published_day"]}
                        for i, a in self.advisories.items()},
            exposures=[{"deployment_id": d, "advisory_id": a, "fix_by": e["fix_by"]}
                       for d in self.dep_order for a, e in self.exposures.get(d, {}).items()])
