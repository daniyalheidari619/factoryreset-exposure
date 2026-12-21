"""The service state and the changes that can be made to it (spec §1, §8, §9; stages 2-4).

`Store` is plain in-memory state. Every change arrives as an *entry* (a JSON-able dict) and
goes through `apply`, the single place state changes: live requests and journal replay use the
same code, so a restart rebuilds exactly what was answered. `apply` never fails on an entry
the request layer built.

A package is named by (ecosystem, name). A version is held as a (key, text) pair: the key
orders and equates versions of its ecosystem, the text is what a request wrote.
Callers are named by a string: "ops", "feed", "scanner" or "team:<team_id>".

Stage 4 keeps the raw requests of each kind ordered by moment (day, acceptance sequence) and
derives the exposures from them (`history`): scans, advisory publications, amendments and
withdrawals. A scan accepted for an earlier day is a late scan: the deployment's exposures are
derived again. What was known on a day is what the requests accepted before the first request
of a later day say; only late scans can differ, so only they are left out when it is read.
"""

import bisect
import json
from functools import lru_cache
from types import SimpleNamespace

from . import deps, domain, versions
from .history import (ADVISORY, CHANGES, CLOSED, CRITICALITY, DAY, LAST_SCAN, NAME, OPENED,
                      PACKAGES, VERSION, VIA, WINDOWS, AdvisoryLog, Tracker, open_on, record_at)

INFINITY = float("inf")
MAX_DERIVED = 2000      # derived trackers kept for `known` reads
ATTEMPT_DAYS = 14       # how far back the planner looks at what was planned


def _text_of(done):
    """A completed request as the JSON bytes of an export."""
    return json.dumps(done, separators=(",", ":")).encode("ascii")


@lru_cache(maxsize=None)
def vkey(ecosystem, text):
    """The comparable key of a version text of `ecosystem`."""
    return versions.key(ecosystem, text)


def _packages_doc(packages):
    return [{"ecosystem": e, "package": p, "version": text}
            for (e, p), (_, text) in sorted(packages.items())]


def _packages_from(rows):
    return {(p["ecosystem"], p["package"]): (vkey(p["ecosystem"], p["version"]), p["version"])
            for p in rows}


class Store:  # pylint: disable=too-many-instance-attributes,too-many-public-methods
    """Everything the service knows."""

    def __init__(self):
        self.day = 0                    # the highest accepted day
        self.seq = 0                    # accepted requests so far: the next moment's sequence
        self.marks = []                 # [(day, seq)] each time the highest day rose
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
        self.logs = {}                  # advisory id -> AdvisoryLog
        self.flags = {}                 # advisory id -> (day, seq, since) of its exploit flag
        self.acceptances = {}           # (deployment id, advisory id) -> [(from, until)]
        self.acceptance_log = []
        self.scans = {}                 # deployment id -> [(day, seq, packages)] in moment order
        self.late = {}                  # deployment id -> [(seq, day)] of scans for an earlier day
        self.settings = {}              # deployment id -> [(day, seq, criticality, windows)]
        self.trackers = {}              # deployment id -> Tracker
        self.bases = {}                 # deployment id -> what an import carried (see transfer)
        self.plans = {}                 # day -> plan
        self.change_log = []
        self.keys = {}                  # (caller, Idempotency-Key) -> completed request
        self._key_text = {}             # the same, as the JSON bytes an export holds
        self.history_floor = 0          # the earliest day `as_of` may read (imports raise it)
        self.known_floor = 0            # the earliest day `known` may be (imports raise it)
        self.scan_floor = 0             # the earliest day a scan may be dated (imports raise it)
        self._cache = {}                # (what, day, cutoff) -> answer, cleared by any change
        self._derived = {}              # (deployment, cutoff, as_of) -> Tracker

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
            store.settings[row["deployment_id"]] = [(0, 0, row["criticality"],
                                                    list(row["windows"]))]
            store.trackers[row["deployment_id"]] = Tracker()
        store.dep_order = sorted(store.deployments)
        return store

    def to_doc(self):
        """Everything, as a JSON-able document (spec §13); `from_doc` is its inverse."""
        return {
            "day": self.day, "seq": self.seq, "marks": [list(m) for m in self.marks],
            "history_floor": self.history_floor, "known_floor": self.known_floor,
            "scan_floor": self.scan_floor, "teams": self.teams,
            "deployments": [
                {k: v for k, v in d.items() if k not in ("via", "packages")} | {
                    "packages": _packages_doc(d["packages"])}
                for d in (self.deployments[i] for i in self.dep_order)],
            "tokens": self.tokens, "token_history": sorted(self.token_history),
            "releases": self.release_log, "yanks": self.yank_log, "freezes": self.freeze_log,
            "advisories": [
                {k: v for k, v in a.items() if k != "parsed"} | {"log": self.logs[i].to_doc()}
                for i, a in self.advisories.items()],
            "flags": {i: list(f) for i, f in self.flags.items()},
            "acceptances": self.acceptance_log,
            "scans": {i: [[day, seq, _packages_doc(packages)] for day, seq, packages in listed]
                      for i, listed in self.scans.items() if listed},
            "late": {i: [list(x) for x in listed] for i, listed in self.late.items()},
            "settings": {i: [[day, seq, criticality, windows]
                             for day, seq, criticality, windows in listed]
                         for i, listed in self.settings.items()},
            "bases": {i: self._base_doc(base) for i, base in self.bases.items()},
            "plans": [self.plans[d] for d in sorted(self.plans)],
            "changes": self.change_log, "keys": list(self.keys.values())}

    @staticmethod
    def _base_doc(base):
        return {"snapshots": [[day, criticality, windows, _packages_doc(packages), last]
                              for day, criticality, windows, packages, last in base["snapshots"]],
                "made": [[r[0], list(r[1]), r[2], r[3], r[4]] for r in base["made"]]}

    @classmethod
    def from_doc(cls, doc):
        """The state a `to_doc` document describes."""
        store = cls()
        store.day, store.seq, store.teams = doc["day"], doc["seq"], list(doc["teams"])
        store.marks = [tuple(m) for m in doc["marks"]]
        store.history_floor, store.known_floor = doc["history_floor"], doc["known_floor"]
        store.scan_floor = doc["scan_floor"]
        for row in doc["deployments"]:
            store.deployments[row["deployment_id"]] = {
                **row, "windows": list(row["windows"]),
                "packages": _packages_from(row["packages"]), "via": {}}
        store.dep_order = sorted(store.deployments)
        store.tokens, store.token_history = dict(doc["tokens"]), set(doc["token_history"])
        for row in doc["releases"]:
            store._apply_release(row)
        for row in doc["yanks"]:
            store._apply_yank(row)
        for row in doc["freezes"]:
            store._apply_freeze(row)
        for row in doc["advisories"]:
            advisory = store._add_advisory({k: v for k, v in row.items() if k != "log"})
            log = store.logs[advisory["advisory_id"]] = AdvisoryLog()
            for day, seq, text, severity, covers in row["log"]:
                log.add(day, seq, domain.parse_ranges(advisory["ecosystem"], text), text,
                        severity, covers)
        store.flags = {i: tuple(f) for i, f in doc["flags"].items()}
        for row in doc["acceptances"]:
            store._add_acceptance(row)
        store.scans = {i: [(day, seq, _packages_from(rows)) for day, seq, rows in listed]
                       for i, listed in doc["scans"].items()}
        store.late = {i: [tuple(x) for x in listed] for i, listed in doc["late"].items()}
        store.settings = {i: [(day, seq, criticality, list(windows))
                              for day, seq, criticality, windows in listed]
                          for i, listed in doc["settings"].items()}
        for dep_id, base in doc["bases"].items():
            store.bases[dep_id] = store._base_from(base)
        for dep_id in store.dep_order:
            store.deployments[dep_id]["via"] = store._via(store.deployments[dep_id]["packages"])
            store.trackers[dep_id] = store._derive(dep_id)
        store.plans = {plan["day"]: plan for plan in doc["plans"]}
        store.change_log = list(doc["changes"])
        store.keys = {(k["caller"], k["key"]): k for k in doc["keys"]}
        return store

    @staticmethod
    def _base_from(base):
        return {"snapshots": [(day, criticality, list(windows), _packages_from(rows), last)
                              for day, criticality, windows, rows, last in base["snapshots"]],
                "made": [[r[0], tuple(r[1]), r[2], r[3], [list(c) for c in r[4]]]
                         for r in base["made"]]}

    @classmethod
    def from_legacy(cls, state):  # pylint: disable=too-many-locals
        """The state of a stage-3 state document (stage 1 and 2 documents are upgraded to
        one first). What the exporting service knew about the past is carried along as each
        deployment's base; the quarter continues from the document's highest day."""
        store = cls()
        day = state["day"]
        store.day, store.teams = day, list(state["teams"])
        store.history_floor = state["history_floor"]
        store.known_floor = store.scan_floor = day
        for row in state["deployments"]:
            store.deployments[row["deployment_id"]] = {
                **row, "windows": list(row["windows"]), "packages": _packages_from(row["packages"]),
                "via": {}}
        store.dep_order = sorted(store.deployments)
        store.tokens, store.token_history = dict(state["tokens"]), set(state["token_history"])
        for row in state["releases"]:
            store._apply_release(row)
        for row in state["yanks"]:
            store._apply_yank(row)
        for row in state["freezes"]:
            store._apply_freeze(row)
        for row in state["advisories"]:
            advisory = store._add_advisory(row)
            store.logs[row["advisory_id"]] = log = AdvisoryLog()
            log.add(row["published_day"], 0, advisory["parsed"], advisory["ranges"],
                    advisory["severity"], True)
            if row["exploited_day"] is not None:
                store.flags[row["advisory_id"]] = (row["exploited_day"], 0, row["exploited_day"])
        past = state.get("history")
        snapshots, made = {}, {}
        for dep_id in store.dep_order:
            record = store.deployments[dep_id]
            store.deployments[dep_id]["via"] = store._via(record["packages"])
            snapshots[dep_id] = [(0, record["criticality"], list(record["windows"]),
                                  record["packages"], record["last_scan_day"])]
            made[dep_id] = []
        if past is not None:
            for dep_id, rows in past["deployments"].items():
                snapshots[dep_id] = [(d, c, list(w), _packages_from(
                    [{"ecosystem": e, "package": p, "version": v} for e, p, v in packages]), last)
                    for d, c, w, packages, last in rows]
            for dep_id, advisory_id, opened, _, closed, versions_ in past["episodes"]:
                advisory = store.advisories[advisory_id]
                made[dep_id].append([advisory_id, (advisory["ecosystem"], advisory["package"]),
                                     opened, closed, [[d, text, None] for d, text in versions_]])
        else:
            for row in state["exposures"]:
                made[row["deployment_id"]].append(
                    [row["advisory_id"], (row["ecosystem"], row["package"]), row["opened_day"],
                     None, [[row["opened_day"], row["version"], None]]])
            for dep_id, rows in snapshots.items():
                rows[0] = (store.history_floor, *rows[0][1:])
        for dep_id in store.dep_order:
            store.bases[dep_id] = {"snapshots": snapshots[dep_id], "made": made[dep_id]}
            store.trackers[dep_id] = store._derive(dep_id)
            store.trackers[dep_id].via = store.deployments[dep_id]["via"]
        store.plans = {plan["day"]: plan for plan in state["plans"]}
        store.change_log = list(state["changes"])
        store.keys = {(k["caller"], k["key"]): k for k in state["keys"]}
        return store

    # ---- changing ---------------------------------------------------------------------

    def apply(self, entry):
        """Make the change `entry` describes, and remember its completed request."""
        if entry["op"] != "none":
            self.seq += 1
        getattr(self, "_apply_" + entry["op"])(entry, self.seq)
        day = entry.get("day")
        if day is not None and day > self.day:
            self.marks.append((day, self.seq))
            self.day = day
        done = entry.get("done")
        if done:
            self.keys[(done["caller"], done["key"])] = done
            self._key_text[(done["caller"], done["key"])] = _text_of(done)
        self.changes += 1
        if self._cache:
            self._cache.clear()

    def _apply_none(self, entry, seq):
        """A refusal: it changes nothing but its completed request."""

    def _apply_release(self, entry, _seq=None):
        ecosystem = entry["ecosystem"]
        self.release_log.append({"ecosystem": ecosystem, "package": entry["package"],
                                 "version": entry["version"], "day": entry["day"],
                                 "requires": entry["requires"]})
        requires = [(one["package"], domain.parse_ranges(ecosystem, [one["range"]])[0])
                    for one in entry["requires"]]
        known = self.releases.setdefault((ecosystem, entry["package"]), [])
        bisect.insort(known, (vkey(ecosystem, entry["version"]), entry["version"], requires))

    def _apply_yank(self, entry, _seq=None):
        self.yank_log.append({"ecosystem": entry["ecosystem"], "package": entry["package"],
                              "version": entry["version"], "day": entry["day"]})
        self.yanked.add((entry["ecosystem"], entry["package"],
                         vkey(entry["ecosystem"], entry["version"])))

    def _apply_freeze(self, entry, _seq=None):
        self.freeze_log.append({k: entry[k] for k in ("deployment_id", "from", "until", "day")})
        self.freezes.setdefault(entry["deployment_id"], []).append(
            (entry["from"], entry["until"]))

    def _add_advisory(self, row):
        advisory = {"amended_day": None, "withdrawn_day": None, **row,
                    "parsed": domain.parse_ranges(row["ecosystem"], row["ranges"])}
        self.advisories[row["advisory_id"]] = advisory
        self.by_package.setdefault((row["ecosystem"], row["package"]), []).append(
            row["advisory_id"])
        return advisory

    def _apply_advisory(self, entry, seq):
        advisory = self._add_advisory(entry["advisory"])
        log = self.logs[advisory["advisory_id"]] = AdvisoryLog()
        log.add(entry["day"], seq, advisory["parsed"], advisory["ranges"],
                advisory["severity"], True)
        self._advisory_moment(advisory, entry["day"], seq)

    def _apply_amendment(self, entry, seq):
        advisory = self.advisories[entry["advisory_id"]]
        if "ranges" in entry:
            advisory["ranges"] = entry["ranges"]
            advisory["parsed"] = domain.parse_ranges(advisory["ecosystem"], entry["ranges"])
        if "severity" in entry:
            advisory["severity"] = entry["severity"]
        advisory["amended_day"] = entry["day"]
        self.logs[advisory["advisory_id"]].add(
            entry["day"], seq, advisory["parsed"], advisory["ranges"], advisory["severity"], True)
        self._advisory_moment(advisory, entry["day"], seq)

    def _apply_withdrawal(self, entry, seq):
        advisory = self.advisories[entry["advisory_id"]]
        advisory["withdrawn_day"] = entry["day"]
        self.logs[advisory["advisory_id"]].add(
            entry["day"], seq, advisory["parsed"], advisory["ranges"], advisory["severity"],
            False)
        self._advisory_moment(advisory, entry["day"], seq)

    def _advisory_moment(self, advisory, day, seq):
        """An advisory changed: bring the exposures of the deployments that run its package."""
        name = (advisory["ecosystem"], advisory["package"])
        for dep_id in self.dep_order:
            if name in self.trackers[dep_id].running:
                self._moment(self.trackers[dep_id], day, seq, advisory_id=advisory["advisory_id"])

    def _apply_exploited(self, entry, seq):
        since = entry["since"] if "since" in entry else entry["day"]
        self.advisories[entry["advisory_id"]]["exploited_day"] = since
        self.flags[entry["advisory_id"]] = (entry["day"], seq, since)

    def _add_acceptance(self, row):
        self.acceptance_log.append(row)
        self.acceptances.setdefault((row["deployment_id"], row["advisory_id"]), []).append(
            (row["from"], row["until"]))

    def _apply_acceptance(self, entry, _seq=None):
        self._add_acceptance({"deployment_id": entry["deployment_id"],
                              "advisory_id": entry["advisory_id"], "from": entry["day"],
                              "until": entry["until"]})

    def _apply_scan(self, entry, seq):
        dep_id, day = entry["deployment_id"], entry["day"]
        packages = _packages_from(entry["packages"])
        scans = self.scans.setdefault(dep_id, [])
        late = day < self.day
        if late:
            bisect.insort(scans, (day, seq, packages), key=lambda scan: scan[:2])
            self.late.setdefault(dep_id, []).append((seq, day))
            self.trackers[dep_id] = self._derive(dep_id)
        else:
            scans.append((day, seq, packages))
            self._moment(self.trackers[dep_id], day, seq, running=packages)
        record = self.deployments[dep_id]
        record["packages"], record["last_scan_day"] = scans[-1][2], scans[-1][0]
        record["via"] = self._via(record["packages"])

    def _apply_change(self, entry, seq):
        record = self.deployments[entry["deployment_id"]]
        for name in ("criticality", "windows"):
            if name in entry:
                record[name] = list(entry[name]) if name == "windows" else entry[name]
        self.settings.setdefault(entry["deployment_id"], []).append(
            (entry["day"], seq, record["criticality"], list(record["windows"])))
        self.change_log.append({k: v for k, v in entry.items() if k not in ("op", "done")})

    def _apply_token(self, entry, _seq=None):
        for token in [t for t, caller in self.tokens.items() if caller == entry["caller"]]:
            del self.tokens[token]
        self.tokens[entry["token"]] = entry["caller"]
        self.token_history.add(entry["token"])

    def _apply_plan(self, entry, _seq=None):
        self.plans[entry["plan"]["day"]] = entry["plan"]

    # ---- the timeline -----------------------------------------------------------------

    def _moment(self, tracker, day, seq, running=None, advisory_id=None):  # pylint: disable=too-many-locals
        """Bring a tracker's exposures up to moment (day, seq): a scan reporting `running`,
        or a change of one advisory."""
        if running is not None:
            before = tracker.running
            tracker.running = running
            tracker.via = self._via(running)
            check = set(tracker.held)
            for name in before.keys() | running.keys():
                if before.get(name) != running.get(name):
                    check.update(self.by_package.get(name, ()))
        else:
            check = (advisory_id,)
        for changed in sorted(check):
            advisory = self.advisories[changed]
            name = (advisory["ecosystem"], advisory["package"])
            running_now = tracker.running.get(name)
            state = self.logs[changed].at(day, seq)
            record = tracker.held.get(changed)
            if running_now is None or state is None or not state[2] \
                    or not domain.inside(running_now[0], state[0]):
                if record is not None:
                    record[CLOSED] = day
                    del tracker.held[changed]
                continue
            if record is None:
                record = [changed, name, day, None, []]
                tracker.held[changed] = record
                tracker.made.append(record)
            change = [day, running_now[1], tracker.via.get(name, [])]
            changes = record[CHANGES]
            if changes and changes[-1][DAY] == day:
                changes.pop()
            if not changes or changes[-1][VERSION:] != change[VERSION:]:
                changes.append(change)

    def _derive(self, dep_id, max_seq=None, until_day=None):
        """A deployment's tracker worked out from its scans and the advisories: with
        `max_seq`, only requests accepted before that sequence; with `until_day`, only the
        moments up to the end of that day."""
        base = self.bases.get(dep_id)
        tracker = Tracker()
        names = set()
        if base is not None:
            last = base["snapshots"][-1][3]
            tracker.seeded(base["made"], last)
            names.update(last)
        moments = []
        for day, seq, packages in self.scans.get(dep_id, ()):
            if (max_seq is None or seq < max_seq) and (until_day is None or day <= until_day):
                moments.append((day, seq, packages, None))
                names.update(packages)
        for name in names:
            for advisory_id in self.by_package.get(name, ()):
                for day, seq in self.logs[advisory_id].moments:
                    if (base is None or seq > 0) and (until_day is None or day <= until_day):
                        moments.append((day, seq, None, advisory_id))
        moments.sort(key=lambda moment: moment[:2])
        for day, seq, packages, advisory_id in moments:
            self._moment(tracker, day, seq, packages, advisory_id)
        return tracker

    def cutoff(self, known):
        """The sequence of the first request accepted for a day after `known`, or None when
        there is none: what was known at the end of day `known` is the requests before it."""
        at = bisect.bisect_right(self.marks, (known, INFINITY))
        return self.marks[at][1] if at < len(self.marks) else None

    def _tracker(self, dep_id, as_of, cutoff):
        """The tracker to read day `as_of` from: the live one, unless a late scan accepted
        at or after `cutoff` for a day up to `as_of` has to be left out."""
        if cutoff is not None:
            for seq, day in self.late.get(dep_id, ()):
                if seq >= cutoff and day <= as_of:
                    key = (dep_id, cutoff, as_of)
                    found = self._derived.get(key)
                    if found is None:
                        if len(self._derived) >= MAX_DERIVED:
                            self._derived.clear()
                        found = self._derived[key] = self._derive(dep_id, cutoff, as_of)
                    return found
        return self.trackers[dep_id]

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
                "packages": _packages_doc(record["packages"]),
                "last_scan_day": record["last_scan_day"]}

    @staticmethod
    def advisory_doc(advisory):
        """An advisory (spec §7, stage 4)."""
        return {"advisory_id": advisory["advisory_id"], "ecosystem": advisory["ecosystem"],
                "package": advisory["package"],
                "ranges": [dict(r) for r in advisory["ranges"]],
                "severity": advisory["severity"], "likelihood": advisory["likelihood"],
                "published_day": advisory["published_day"],
                "exploited_day": advisory["exploited_day"],
                "amended_day": advisory.get("amended_day"),
                "withdrawn_day": advisory.get("withdrawn_day")}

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

    def _settings_at(self, dep_id, day):
        """(criticality, windows) of a deployment at the end of `day`."""
        found = None
        for first, _, criticality, windows in self.settings.get(dep_id, ()):
            if first > day:
                break
            found = (criticality, windows)
        if found is None:
            snapshot = self._snapshot_at(dep_id, day)
            found = (snapshot[CRITICALITY], snapshot[WINDOWS])
        return found

    def _snapshot_at(self, dep_id, day):
        """The last snapshot an import carried for a deployment up to `day`."""
        snapshots = self.bases[dep_id]["snapshots"]
        at = bisect.bisect_right([s[0] for s in snapshots], day)
        return (snapshots[at - 1] if at else snapshots[0])[1:]

    def _scan_at(self, dep_id, day):
        """The last scan of a deployment up to the end of `day`, or None."""
        scans = self.scans.get(dep_id, ())
        at = bisect.bisect_left(scans, (day + 1,))
        return scans[at - 1] if at else None

    def _running_at(self, dep_id, day):
        """(packages, last scan day) of a deployment at the end of `day`."""
        scan = self._scan_at(dep_id, day)
        if scan is not None:
            return scan[2], scan[0]
        if dep_id in self.bases:
            snapshot = self._snapshot_at(dep_id, day)
            return snapshot[PACKAGES], snapshot[LAST_SCAN]
        return {}, None

    def deployment_doc_at(self, dep_id, day):
        """A deployment as it stood at the end of `day`, as it is known now."""
        criticality, windows = self._settings_at(dep_id, day)
        packages, last = self._running_at(dep_id, day)
        return {"deployment_id": dep_id, "team_id": self.deployments[dep_id]["team_id"],
                "criticality": criticality, "windows": list(windows),
                "packages": _packages_doc(packages), "last_scan_day": last}

    def _via_at(self, dep_id, day, name):
        packages, _ = self._running_at(dep_id, day)
        return self._via(packages).get(name, [])

    def exploited_day(self, advisory_id, cutoff):
        """The day the advisory's exploitation began, as known at `cutoff` (None: now)."""
        if cutoff is None:
            return self.advisories[advisory_id]["exploited_day"]
        flag = self.flags.get(advisory_id)
        return flag[2] if flag is not None and flag[1] < cutoff else None

    def accepted_until(self, dep_id, advisory_id, day):
        """The highest `until` of the acceptances covering `day`, or None."""
        found = None
        for first, until in self.acceptances.get((dep_id, advisory_id), ()):
            if first <= day <= until and (found is None or until > found):
                found = until
        return found

    def _records(self, dep_id, day, cutoff):
        """The records open at the end of `day` in a deployment, as known at `cutoff`."""
        tracker = self._tracker(dep_id, day, cutoff)
        if tracker is self.trackers[dep_id] and day < self.day:
            return [r for r in tracker.made if open_on(r, day)]
        return list(tracker.held.values())

    def fix_by(self, record, day):
        """Rule 5 of stage 4: the days §9 gives for the advisory's severity on `day`."""
        return domain.fix_by(record[OPENED], self.logs[record[ADVISORY]].severity_on(day))

    def exposure_doc_at(self, dep_id, record, day, cutoff):
        """An exposure as it stood at the end of `day`."""
        advisory_id = record[ADVISORY]
        shown = record_at(record, day)
        via = shown[VIA]
        if via is None:
            via = self._via_at(dep_id, day, record[NAME])
        exploited = self.exploited_day(advisory_id, cutoff)
        until = self.accepted_until(dep_id, advisory_id, day)
        due = self.fix_by(record, day)
        return {"deployment_id": dep_id, "advisory_id": advisory_id,
                "ecosystem": record[NAME][0], "package": record[NAME][1],
                "version": shown[VERSION], "via": via, "opened_day": record[OPENED],
                "fix_by": due, "exploited": exploited is not None and exploited <= day,
                "overdue": day > due and until is None, "accepted_until": until}

    def exposure_page(self, team_id, dep_id, ecosystem, after, limit, day, cutoff=None):
        """(exposures, has_more) in (deployment, advisory) order, strictly after `after`, as
        they stood at the end of `day`."""
        listed = []
        for current in ([dep_id] if dep_id else self.dep_order):
            if team_id is not None and self.deployments[current]["team_id"] != team_id:
                continue
            if after is not None and current < after[0]:
                continue
            for record in sorted(self._records(current, day, cutoff), key=lambda r: r[ADVISORY]):
                if after is not None and (current, record[ADVISORY]) <= after:
                    continue
                if ecosystem is not None and record[NAME][0] != ecosystem:
                    continue
                if len(listed) == limit:
                    return listed, True
                listed.append(self.exposure_doc_at(current, record, day, cutoff))
        return listed, False

    def summary_at(self, day, cutoff=None):
        """The fleet at the end of `day` (spec §11), with the weights of that day."""
        key = ("summary", day, cutoff)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        open_count = overdue = exploited_open = risk = 0
        for dep_id in self.dep_order:
            records = self._records(dep_id, day, cutoff)
            if not records:
                continue
            criticality = self._settings_at(dep_id, day)[0]
            for record in records:
                advisory_id = record[ADVISORY]
                exploited = self.exploited_day(advisory_id, cutoff)
                exploited = exploited if exploited is not None and exploited <= day else None
                due = self.fix_by(record, day)
                open_count += 1
                exploited_open += exploited is not None
                if self.accepted_until(dep_id, advisory_id, day) is None:
                    overdue += day > due
                    risk += domain.weight(criticality, self.logs[advisory_id].severity_on(day),
                                          exploited, due, day)
        answer = {"day": day, "open_exposures": open_count, "overdue": overdue,
                  "exploited_open": exploited_open, "risk": risk}
        self._cache[key] = answer
        return answer

    def recent_attempts(self, day):
        """The upgrades planned on the last `ATTEMPT_DAYS` days, per deployment, as
        [(plan day, package name, version key, taken)]: `taken` when the deployment now runs that
        version or a newer one, as far as its scans say. A planned upgrade the team failed to
        carry out, or whose scan is late, is not taken; the planner uses that to guess whether
        another try is worth a slot."""
        found = {}
        for planned_day in range(max(0, day - ATTEMPT_DAYS), day):
            plan = self.plans.get(planned_day)
            for upgrade in plan["upgrades"] if plan else ():
                name = (upgrade["ecosystem"], upgrade["package"])
                key = vkey(name[0], upgrade["version"])
                running = self.deployments[upgrade["deployment_id"]]["packages"].get(name)
                found.setdefault(upgrade["deployment_id"], []).append(
                    (planned_day, name, key, running is None or running[0] >= key))
        return found

    def planner_view(self, day):
        """What the planner may read on plan day `day` (the contract of `planner.plan_upgrades`):
        the exposures open now, those accepted on `day` left off."""
        exposures = []
        for dep_id in self.dep_order:
            for record in self.trackers[dep_id].held.values():
                if self.accepted_until(dep_id, record[ADVISORY], day) is None:
                    exposures.append({"deployment_id": dep_id, "advisory_id": record[ADVISORY],
                                      "fix_by": self.fix_by(record, day)})
        exposures.sort(key=lambda e: (e["deployment_id"], e["advisory_id"]))
        return SimpleNamespace(
            attempts=self.recent_attempts(day),
            deployments={i: {"criticality": d["criticality"], "windows": set(d["windows"]),
                             "team": d["team_id"], "frozen": self.frozen_on(i, day),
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
            exposures=exposures)
