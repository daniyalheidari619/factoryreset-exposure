"""The stage-2 starting plan policy (spec "A starting policy"), deterministic.

Open exposures on deployments that are in a window and not frozen are ranked by weight on the
plan day (ties: lower deployment id, then lower advisory id). Taken in that order, an exposure
adds an upgrade of its deployment and package, unless the plan already has one for that pair,
to the oldest release newer than the running one that lies outside every range of the
exposure's advisory and leaves the plan's upgrades taking at most `slots` slots. An exposure
no such release closes is passed over, and the walk goes on to the end of the list.

Slots: upgrades of one non-plain package to one version share a slot; every plain upgrade
takes its own.
"""

from bisect import bisect_left, bisect_right
from collections.abc import Mapping

from .domain import weight

PLAIN = "plain"


def _field(value, name):
    """Read either a mapping-backed view or a small attribute-backed view."""
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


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


def _oldest_closing(keys, start, merged):
    """The index of the oldest key at or after `start` outside every merged range, or None."""
    index = start
    while index < len(keys):
        candidate = keys[index]
        for lower, upper in merged:
            if (lower is None or candidate >= lower) and (upper is None or candidate < upper):
                if upper is None:
                    return None
                index = bisect_left(keys, upper, index + 1)
                break
        else:
            return index
    return None


def _outside(key, merged):
    """Whether `key` lies outside every merged range."""
    return not any((lower is None or key >= lower) and (upper is None or key < upper)
                   for lower, upper in merged)


class _Plan:
    """The upgrades chosen so far and the slots they take."""

    def __init__(self, slots):
        self.slots = slots
        self.used = 0
        self.upgrades = []
        self.pairs = set()
        self.shared = {}          # (ecosystem, package) -> {key} of non-plain upgrades

    @property
    def full(self):
        """Whether every slot is taken."""
        return self.used >= self.slots

    def add(self, deployment_id, ecosystem, package, key, text):
        """Add an upgrade and count its slot."""
        if ecosystem == PLAIN:
            self.used += 1
        elif key not in self.shared.setdefault((ecosystem, package), set()):
            self.shared[(ecosystem, package)].add(key)
            self.used += 1
        self.pairs.add((deployment_id, ecosystem, package))
        self.upgrades.append({"deployment_id": deployment_id, "ecosystem": ecosystem,
                              "package": package, "version": text})


def plan_upgrades(day, slots, view):
    """Return the starting-policy upgrades, in the order the policy takes them.

    ``view`` may be a mapping or an object whose attributes match the contract.
    """
    if slots <= 0:
        return []

    deployments = _field(view, "deployments")
    releases_by_package = _field(view, "releases")
    advisories = _field(view, "advisories")
    exposures = _field(view, "exposures")
    weekday = day % 7

    ranked = []
    for exposure in exposures:
        deployment = deployments.get(exposure["deployment_id"])
        advisory = advisories.get(exposure["advisory_id"])
        if deployment is None or advisory is None or deployment["frozen"] \
                or weekday not in deployment["windows"]:
            continue
        name = (advisory["ecosystem"], advisory["package"])
        if name not in deployment["packages"] or not releases_by_package.get(name):
            continue
        ranked.append((-weight(deployment["criticality"], advisory["severity"],
                               advisory["exploited_day"], exposure["fix_by"], day),
                       exposure["deployment_id"], exposure["advisory_id"]))
    ranked.sort()

    plan = _Plan(slots)
    keys_cache, merged_cache = {}, {}
    for _, deployment_id, advisory_id in ranked:
        advisory = advisories[advisory_id]
        ecosystem, package = advisory["ecosystem"], advisory["package"]
        if (deployment_id, ecosystem, package) in plan.pairs:
            continue
        if plan.full and not plan.shared:
            break
        releases = releases_by_package[(ecosystem, package)]
        keys = keys_cache.get((ecosystem, package))
        if keys is None:
            keys = keys_cache[(ecosystem, package)] = [key for key, _ in releases]
        merged = merged_cache.get(advisory_id)
        if merged is None:
            merged = merged_cache[advisory_id] = _merge_ranges(advisory["ranges"])
        running = deployments[deployment_id]["packages"][(ecosystem, package)]
        if plan.full:
            # Only a slot that is already taken, by the same package and version, is free.
            index = next((at for at in (bisect_left(keys, key) for key in
                                        sorted(plan.shared.get((ecosystem, package), ())))
                          if keys[at] > running and _outside(keys[at], merged)), None)
        else:
            index = _oldest_closing(keys, bisect_right(keys, running), merged)
        if index is not None:
            plan.add(deployment_id, ecosystem, package, keys[index], releases[index][1])
    return plan.upgrades
