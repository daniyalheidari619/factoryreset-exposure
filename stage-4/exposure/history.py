"""The moment timeline (stage 4): what the fleet looked like at every moment.

A moment is a pair (day, seq): `seq` is the order in which the service accepted a request, so
requests are ordered by day and, within a day, by acceptance. Three things change over
moments, and each keeps its own log:

* what a deployment runs: its scans, in moment order (a late scan sits among the earlier ones);
* what an advisory covers: its publication, amendments and withdrawal (`AdvisoryLog`);
* what a deployment is exposed to: derived from the two above (`Tracker`).

A tracker records one deployment's exposures as the moments pass: each exposure is a record
`[advisory id, package name, opened day, closed day or None, changes]`, `changes` being the
`[day, version text, via]` it showed from `day` on. Appending a moment is cheap; a late scan
makes the deployment's tracker be derived again from its scans.
"""

from bisect import bisect_left, bisect_right

ADVISORY, NAME, OPENED, CLOSED, CHANGES = range(5)
DAY, VERSION, VIA = range(3)
CRITICALITY, WINDOWS, PACKAGES, LAST_SCAN = range(4)


class AdvisoryLog:
    """What one advisory covers at each moment: (parsed ranges, severity, covers)."""

    def __init__(self):
        self.moments = []         # [(day, seq)], in order
        self.states = []          # [(parsed ranges, severity, covers)]
        self.texts = []           # the ranges of each state as the requests wrote them

    def add(self, day, seq, parsed, text, severity, covers):
        """The advisory is as given from moment (day, seq) on."""
        self.moments.append((day, seq))
        self.states.append((parsed, severity, covers))
        self.texts.append(text)

    def at(self, day, seq):
        """The state at moment (day, seq), or None before the first."""
        at = bisect_right(self.moments, (day, seq))
        return self.states[at - 1] if at else None

    def on(self, day):
        """The state at the end of `day`, or None before the first."""
        at = bisect_left(self.moments, (day + 1,))
        return self.states[at - 1] if at else None

    def severity_on(self, day):
        """The severity at the end of `day` (the first one before any amendment)."""
        state = self.on(day)
        return state[1] if state is not None else self.states[0][1]

    def to_doc(self):
        return [[day, seq, text, state[1], state[2]] for (day, seq), text, state in
                zip(self.moments, self.texts, self.states)]


class Tracker:
    """The exposures of one deployment, as the moments passed."""

    def __init__(self):
        self.running = {}         # package name -> (key, text), as of the last moment
        self.via = {}             # package name -> top-level packages, as of the last scan
        self.held = {}            # advisory id -> its open record
        self.made = []            # every record, in the order they opened

    def seeded(self, made, running):
        """A tracker that starts from records an import carries (`made`, copied)."""
        self.made = [[r[ADVISORY], r[NAME], r[OPENED], r[CLOSED], [list(c) for c in r[CHANGES]]]
                     for r in made]
        self.held = {r[ADVISORY]: r for r in self.made if r[CLOSED] is None}
        self.running = dict(running)
        return self


def record_at(record, day):
    """The `[day, version text, via]` a record showed at the end of `day`."""
    shown = record[CHANGES][0]
    for change in record[CHANGES]:
        if change[DAY] > day:
            break
        shown = change
    return shown


def open_on(record, day):
    """Whether a record was open at the end of `day`."""
    return record[OPENED] <= day and (record[CLOSED] is None or record[CLOSED] > day)
