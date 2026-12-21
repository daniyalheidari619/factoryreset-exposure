"""What the fleet looked like at the end of each day (stage 3, `as_of`).

Every accepted request has a day, and days never go back, so the state at the end of day D is
the state after the last request with a day of D or less. `History` keeps that as two small
logs, appended to as requests are applied (live and on journal replay alike):

* per deployment, a snapshot after each scan and each change: its day, criticality, windows,
  packages and the day of its last scan;
* per (deployment, advisory), the episodes during which the deployment was exposed: the day it
  opened, its fix-by day, the day it closed (None while open) and the versions it showed.

A read at day D finds the last snapshot of a deployment with a day of D or less, and the
episode of an exposure that had opened by D and had not closed by D.
"""

from bisect import bisect_right

SNAPSHOT_DAY, CRITICALITY, WINDOWS, PACKAGES, LAST_SCAN, VIA = range(6)
OPENED, FIX_BY, CLOSED, VERSIONS = range(4)


class History:
    """Snapshots of deployments and episodes of exposures."""

    def __init__(self):
        self.snapshots = {}       # deployment id -> [[day, criticality, windows, packages, last scan, via]]
        self.days = {}            # deployment id -> [day of each snapshot]
        self.episodes = {}        # deployment id -> {advisory id -> [[opened, fix_by, closed, versions]]}
        self._open = {}           # (deployment id, advisory id) -> the episode that is open

    # ---- writing ----------------------------------------------------------------------

    def record(self, dep_id, day, record):
        """A snapshot of a deployment record, as it is after a request on `day`."""
        self.snapshots.setdefault(dep_id, []).append(
            [day, record["criticality"], list(record["windows"]), record["packages"],
             record["last_scan_day"], None])
        self.days.setdefault(dep_id, []).append(day)

    def open(self, dep_id, advisory_id, day, fix_by, text):
        """A deployment became exposed."""
        episode = [day, fix_by, None, [(day, text)]]
        self.episodes.setdefault(dep_id, {}).setdefault(advisory_id, []).append(episode)
        self._open[(dep_id, advisory_id)] = episode

    def moved(self, dep_id, advisory_id, day, text):
        """An exposed deployment now runs another version, still inside the ranges."""
        self._open[(dep_id, advisory_id)][VERSIONS].append((day, text))

    def close(self, dep_id, advisory_id, day):
        """A deployment stopped being exposed."""
        self._open.pop((dep_id, advisory_id))[CLOSED] = day

    # ---- reading ----------------------------------------------------------------------

    def snapshot_at(self, dep_id, day):
        """The snapshot of a deployment at the end of `day`."""
        return self.snapshots[dep_id][bisect_right(self.days[dep_id], day) - 1]

    def episode_at(self, dep_id, advisory_id, day):
        """The episode that is open at the end of `day`, or None."""
        for episode in reversed(self.episodes[dep_id][advisory_id]):
            if episode[OPENED] <= day:
                closed = episode[CLOSED]
                return episode if closed is None or closed > day else None
        return None

    @staticmethod
    def version_at(episode, day):
        """The version text an episode showed at the end of `day`."""
        text = episode[VERSIONS][0][1]
        for since, shown in episode[VERSIONS]:
            if since > day:
                break
            text = shown
        return text

    # ---- export -----------------------------------------------------------------------

    def to_doc(self, dep_order):
        """The history as JSON-able lists, in a fixed order."""
        return {
            "deployments": {
                dep_id: [[s[SNAPSHOT_DAY], s[CRITICALITY], s[WINDOWS],
                          [[e, p, text] for (e, p), (_, text) in sorted(s[PACKAGES].items())],
                          s[LAST_SCAN]] for s in self.snapshots[dep_id]]
                for dep_id in dep_order},
            "episodes": [[dep_id, advisory_id, e[OPENED], e[FIX_BY], e[CLOSED],
                          [list(v) for v in e[VERSIONS]]]
                         for dep_id in dep_order
                         for advisory_id, episodes in sorted(self.episodes.get(dep_id, {}).items())
                         for e in episodes]}

    @classmethod
    def from_doc(cls, doc, vkey):
        """The history a `to_doc` document describes; `vkey` makes a version key."""
        history = cls()
        for dep_id, snapshots in doc["deployments"].items():
            history.snapshots[dep_id] = [
                [day, criticality, list(windows),
                 {(e, p): (vkey(e, text), text) for e, p, text in packages}, last_scan, None]
                for day, criticality, windows, packages, last_scan in snapshots]
            history.days[dep_id] = [s[SNAPSHOT_DAY] for s in history.snapshots[dep_id]]
        for dep_id, advisory_id, opened, fix_by, closed, versions in doc["episodes"]:
            episode = [opened, fix_by, closed, [tuple(v) for v in versions]]
            history.episodes.setdefault(dep_id, {}).setdefault(advisory_id, []).append(episode)
            if closed is None:
                history._open[(dep_id, advisory_id)] = episode
        return history

    @classmethod
    def starting_at(cls, day, deployments, exposures):
        """The history of a state that has none: every deployment as it is, exposures open.

        `deployments` maps an id to its record; `exposures` is {deployment id: {advisory id:
        exposure}}. Used for a new fleet (day 0) and for an import that records no history.
        """
        history = cls()
        for dep_id, record in deployments.items():
            history.record(dep_id, day, record)
        for dep_id, held in exposures.items():
            for advisory_id, exposure in held.items():
                history.open(dep_id, advisory_id, exposure["opened_day"], exposure["fix_by"],
                             exposure["version"])
        return history
