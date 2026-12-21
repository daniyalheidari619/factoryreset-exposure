"""Stage 2 planner, hypothesis H4s2: the H2s2 slot greedy with a deadline-crossing boost.

An exposure that is not overdue today but will be before its deployment's next window day
(its fix-by day falls before that day) counts DEADLINE_BOOST times in a candidate's value;
every other exposure counts its weight. Nothing else differs from H2s2, below.

H2s2: a greedy over slots, not over exposures.

A slot is the unit of cost. For a wren, heron or crane package, every release V is one slot
candidate: it upgrades every deployment that runs the package, is in a window, is not frozen
and has an open exposure that V closes, and it is worth the weight of all those closures. A
plain upgrade takes a slot of its own, so each (deployment, plain package) is one candidate.
The plan repeatedly takes the most valuable candidate until the slots are used or nothing
closes anything. Taking a shared slot upgrades every deployment it closes something for, so
joining it later would cost nothing and nothing is left to add.

Among releases that close the same weight a package prefers one inside no known advisory
range of the package, then the one leaving fewer exposures open, then the newest.
"""

from bisect import bisect_left, bisect_right
from collections.abc import Mapping

from .domain import weight

PLAIN = "plain"
DEADLINE_BOOST = 2    # a closure that beats the deadline counts this many times


def _field(value, name):
    """Read either a mapping-backed view or a small attribute-backed view."""
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


def _next_window(day, windows):
    """Days from `day` to the deployment's next window day after it (1 to 7); freezes ignored."""
    return next((ahead for ahead in range(1, 8) if (day + ahead) % 7 in windows), 7)


def _merge_ranges(ranges):
    """Merge overlapping or touching half-open key ranges into sorted disjoint ones."""
    ordered = sorted(ranges, key=lambda pair: (pair[0] is not None, pair[0] or ()))
    merged = []
    for lower, upper in ordered:
        if merged and (merged[-1][1] is None or lower is None or lower <= merged[-1][1]):
            if merged[-1][1] is None or upper is None:
                merged[-1][1] = None
            elif upper > merged[-1][1]:
                merged[-1][1] = upper
        else:
            merged.append([lower, upper])
    return tuple((lower, upper) for lower, upper in merged)


def _spans(keys, merged):
    """The index spans (start, stop) of `keys` that lie inside the merged ranges."""
    spans = []
    for lower, upper in merged:
        start = 0 if lower is None else bisect_left(keys, lower)
        stop = len(keys) if upper is None else bisect_left(keys, upper)
        if start < stop:
            spans.append((start, stop))
    return spans


def _merged_spans(spans):
    """Sort index spans and join the overlapping or touching ones."""
    merged = []
    for start, stop in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], stop)
        else:
            merged.append([start, stop])
    return merged


def _segments(first, count, items):
    """What upgrading to each release index >= first closes, as constant stretches.

    `items` holds (weight, spans) per open exposure of one deployment and package. Returns
    [(start, stop, closed weight, closed count)] covering the releases from `first`.
    """
    total_weight = sum(weight for weight, _ in items)
    changes = {first: [0, 0]}
    for exposure_weight, spans in items:
        for start, stop in spans:
            if stop > first:
                begin = start if start > first else first
                for index, sign in ((begin, 1), (stop, -1)):
                    delta = changes.get(index)
                    if delta is None:
                        delta = changes[index] = [0, 0]
                    delta[0] += sign * exposure_weight
                    delta[1] += sign
    positions = sorted(changes)
    open_weight = open_count = 0
    found = []
    for place, index in enumerate(positions):
        if index >= count:
            break
        open_weight += changes[index][0]
        open_count += changes[index][1]
        stop = min(positions[place + 1] if place + 1 < len(positions) else count, count)
        found.append((index, stop, total_weight - open_weight, len(items) - open_count))
    return found


class _Package:
    """One wren, heron or crane package: the slot candidates over its releases."""

    def __init__(self, name, releases, known):
        self.name = name
        self.releases = releases
        self.count = len(releases)
        self.hot = [False] * self.count          # inside a known advisory range
        for start, stop in known:
            for index in range(start, stop):
                self.hot[index] = True
        self.value = [0] * (self.count + 1)      # difference arrays of the group's value
        self.closed = [0] * (self.count + 1)     # ... and of the exposures it closes
        self.members = {}                        # deployment id -> (starts, segments, open)
        self.open = 0

    def add(self, deployment_id, segments, open_count):
        """Count a deployment's closures in the group."""
        self.members[deployment_id] = ([s[0] for s in segments], segments, open_count)
        self.open += open_count
        self._shift(segments, 1)

    def remove(self, deployment_id):
        """Take a deployment out of the group once it is upgraded."""
        _, segments, open_count = self.members.pop(deployment_id)
        self.open -= open_count
        self._shift(segments, -1)

    def _shift(self, segments, sign):
        for start, stop, closed_weight, closed_count in segments:
            self.value[start] += sign * closed_weight
            self.value[stop] -= sign * closed_weight
            self.closed[start] += sign * closed_count
            self.closed[stop] -= sign * closed_count

    def best(self):
        """The most valuable release: ((-value, left open, id), release index), or None."""
        best, value, closed = None, 0, 0
        for index in range(self.count):
            value += self.value[index]
            closed += self.closed[index]
            if closed > 0:
                key = (value, not self.hot[index], closed, index)
                if best is None or key > best:
                    best = key
        if best is None:
            return None
        return (-best[0], self.open - best[2], (*self.name, "")), best[3]

    def closes(self, deployment_id, index):
        """Whether upgrading the deployment to release `index` closes any exposure."""
        starts, segments, _ = self.members[deployment_id]
        at = bisect_right(starts, index) - 1
        return at >= 0 and segments[at][1] > index and segments[at][3] > 0


def plan_upgrades(day, slots, view):
    """Return the upgrades of the slot-level greedy, in the order the slots are taken.

    ``view`` may be a mapping or an object whose attributes match the contract.
    """
    if slots <= 0:
        return []

    deployments = _field(view, "deployments")
    releases_by_package = _field(view, "releases")
    advisories = _field(view, "advisories")
    exposures = _field(view, "exposures")
    weekday = day % 7

    pairs = {}        # (ecosystem, package) -> {deployment id -> [(weight, spans)]}
    keys_cache, spans_cache, next_window = {}, {}, {}
    for exposure in exposures:
        deployment = deployments.get(exposure["deployment_id"])
        advisory = advisories.get(exposure["advisory_id"])
        if deployment is None or advisory is None or deployment["frozen"] \
                or weekday not in deployment["windows"]:
            continue
        name = (advisory["ecosystem"], advisory["package"])
        if name not in deployment["packages"] or not releases_by_package.get(name):
            continue
        keys = keys_cache.get(name)
        if keys is None:
            keys = keys_cache[name] = [release[0] for release in releases_by_package[name]]
        spans = spans_cache.get(exposure["advisory_id"])
        if spans is None:
            spans = spans_cache[exposure["advisory_id"]] = _spans(
                keys, _merge_ranges(advisory["ranges"]))
        ahead = next_window.get(exposure["deployment_id"])
        if ahead is None:
            ahead = next_window[exposure["deployment_id"]] = _next_window(day, deployment["windows"])
        value = weight(deployment["criticality"], advisory["severity"], advisory["exploited_day"],
                       exposure["fix_by"], day)
        if day <= exposure["fix_by"] < day + ahead:
            value *= DEADLINE_BOOST       # not overdue yet, but it will be before the next window
        pairs.setdefault(name, {}).setdefault(exposure["deployment_id"], []).append((value, spans))

    plain, shared = [], {}
    for name, members in pairs.items():
        keys = keys_cache[name]
        known = _merged_spans(
            span for advisory_id, advisory in advisories.items()
            if (advisory["ecosystem"], advisory["package"]) == name
            for span in _advisory_spans(spans_cache, advisory_id, advisory, keys))
        package = None if name[0] == PLAIN else _Package(name, releases_by_package[name], known)
        for deployment_id, items in members.items():
            first = bisect_right(keys, deployments[deployment_id]["packages"][name])
            segments = _segments(first, len(keys), items)
            if package is not None:
                package.add(deployment_id, segments, len(items))
            else:
                best = _plain_best(segments, known, len(items))
                if best is not None:
                    plain.append(((-best[0], best[1], (PLAIN, deployment_id, name[1])),
                                  deployment_id, name, best[2]))
        if package is not None:
            shared[name] = package
    plain.sort(key=lambda candidate: candidate[0])

    chosen, used, plain_at = [], 0, 0
    while used < slots:
        best_shared = None
        for name, package in shared.items():
            found = package.best()
            if found is not None and (best_shared is None or found[0] < best_shared[0]):
                best_shared = (found[0], name, found[1])
        head = plain[plain_at] if plain_at < len(plain) else None
        if best_shared is None and head is None:
            break
        if head is not None and (best_shared is None or head[0] < best_shared[0]):
            plain_at += 1
            _, deployment_id, name, index = head
            chosen.append(_upgrade(deployment_id, name, releases_by_package[name][index][1]))
        else:
            _, name, index = best_shared
            package = shared[name]
            for deployment_id in sorted(d for d in package.members if package.closes(d, index)):
                chosen.append(_upgrade(deployment_id, name, package.releases[index][1]))
                package.remove(deployment_id)
        used += 1
    return chosen


def _advisory_spans(cache, advisory_id, advisory, keys):
    """The index spans of an advisory's ranges over `keys`, remembered in `cache`."""
    spans = cache.get(advisory_id)
    if spans is None:
        spans = cache[advisory_id] = _spans(keys, _merge_ranges(advisory["ranges"]))
    return spans


def _plain_best(segments, known, open_count):
    """The release a plain pair upgrades to: (closed weight, fewer left open, index).

    The most closed weight; then a release inside no known range, then fewer exposures left
    open, then the newest. None when no release closes anything.
    """
    best = None
    for start, stop, closed_weight, closed_count in segments:
        if closed_count == 0:
            continue
        for low, high, hot in _cut(start, stop, known):
            key = (closed_weight, not hot, closed_count, high - 1)
            if best is None or key > best:
                best = key
    if best is None:
        return None
    return best[0], open_count - best[2], best[3]


def _cut(start, stop, known):
    """Split [start, stop) at the edges of the known ranges: (low, high, inside) pieces."""
    pieces, at = [], start
    for low, high in known:
        if high <= at:
            continue
        if low >= stop:
            break
        if low > at:
            pieces.append((at, low, False))
        pieces.append((max(low, at), min(high, stop), True))
        at = min(high, stop)
    if at < stop:
        pieces.append((at, stop, False))
    return pieces


def _upgrade(deployment_id, name, text):
    return {"deployment_id": deployment_id, "ecosystem": name[0], "package": name[1],
            "version": text}
