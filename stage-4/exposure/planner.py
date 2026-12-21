"""Stage 4 planner, hypothesis H3s4: H1s4 with closing-set searches shared by state.

H1s3/H1s4 searched the closing sets of every (deployment, package) pair on its own, trying
versions in the order of what the deployment's own exposures gain. Deployments in a fleet run
alike, so the same search came up again and again (in the worst plans of a largest quarter, 1,800
searches for about 230 distinct states). A search now depends only on its state: the closing
ranges and the versions the packages tied to the package run (or will, as planned). Its answer
is kept for every deployment in that state, the newest releases tried first, up to SET_LIMIT
sets; the deployment then picks the set that closes the most weight per new slot. A set is
looked for just as exhaustively (rule 4), only no longer once per deployment, and the most a set
of a deployment's pair can close is bounded by the pair's own component, not by the deployment.

The rest is H1s4, below.

H1s3: the stage-2 slot greedy, made requirement-aware.

Stage 2's kept planner (H2s2 with H4s2's boost) is a greedy over slots. A slot is the unit of
cost. For a wren, heron or crane package every release V is one slot candidate: it upgrades
every deployment that runs the package, is in a window, is not frozen and has an open exposure
that V closes, and it is worth the weight of all those closures. A plain upgrade takes a slot
of its own, so each (deployment, plain package) is one candidate. The plan repeatedly takes
the most valuable candidate until the slots are used or nothing closes anything.

* H4b version choice: among releases that close the same weight a package prefers one inside
  no known advisory range of the package, then the one leaving fewer exposures open, then the
  newest.
* H4s2 boost: an exposure that is not overdue today but will be before its deployment's next
  window day counts DEADLINE_BOOST times.

Requirements (rule 3) change two things, and only for a package that takes part in some
requirement (a release lists one, or another release requires it). Every other package is
"free" and runs exactly as in stage 2.

* A release is a candidate for a deployment only where it keeps the deployment's requirements
  true together with what the plan already upgrades there. When the plan upgrades a
  deployment further, the deployment's candidates are worked out again.
* An exposure no single allowed upgrade closes may still be closed by a set of upgrades of
  one deployment. `_Choice` finds the sets with the fewest upgrades, and shows quickly that
  there is none, by treating the versions as a constraint problem; its answers agree with
  `deps.closing_sets` (the tests check every plan against it). A set is a candidate worth the
  weight it closes and costing its new slots; it is taken when its value per new slot beats
  the best single candidate's.

The plan ends when the slots are used or no allowed single upgrade and no closing set that
fits closes anything, which is what rule 4 asks.
"""

from bisect import bisect_left, bisect_right
from collections.abc import Mapping

from . import acceptances, deps, revisions
from .domain import inside, weight

PLAIN = "plain"
DEADLINE_BOOST = 2    # a closure that beats the deadline counts this many times
# How likely an upgrade is to take effect, as measured by playing world_4 quarters (seed 7,
# standard and interrupted, none of the seeds a hypothesis is measured on): a planned upgrade
# nothing was planned for lately took effect 89.5 % (standard) and 84.7 % (interrupted) of the
# time; the same package planned again within 14 days with no scan since took effect 42.9 % and
# 71.2 % (56.5 % together); and for a team most of whose last upgrades did not show in a scan,
# 32 % (interrupted) and 62 % (standard, a false alarm), 37 % together, against about 75 %
# for the others. The constants round those figures; they are not tuned on a measured seed.
P_FRESH = 90          # percent: an upgrade nothing was planned for lately takes effect
P_RETRY = 55          # percent: a package planned in the last days and not seen upgraded since
TEAM_CUT = 40         # percent of that, for a team whose last plan's upgrades mostly did not show
TEAM_MIN, TEAM_SHARE = 3, 80    # a team is cut when >= 3 of its last upgrades and >= 80 % not taken
SET_LIMIT = 6         # closing sets of one pair weighed against each other


def _field(value, name):
    """Read either a mapping-backed view or a small attribute-backed view."""
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


def _optional_field(value, name, default=None):
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _has_field(value, name):
    if isinstance(value, Mapping):
        return name in value
    return hasattr(value, name)


def _acceptance_index(view):
    """Index acceptance histories once, avoiding an exposure × history walk."""
    all_acceptances = _optional_field(view, "acceptances", ())
    if all_acceptances is None:
        return {}
    if isinstance(all_acceptances, Mapping):
        return all_acceptances
    indexed = {}
    for row in all_acceptances:
        pair = (
            _optional_field(row, "deployment_id"),
            _optional_field(row, "advisory_id"),
        )
        indexed.setdefault(pair, []).append(row)
    return indexed


def _accepted_on(exposure, day, acceptance_index):
    """Whether an exposure is accepted on the plan day."""
    until = _optional_field(exposure, "accepted_until")
    if isinstance(until, int) and not isinstance(until, bool) and until >= day:
        return True
    if not acceptance_index:
        return False

    deployment_id = exposure["deployment_id"]
    advisory_id = exposure["advisory_id"]
    rows = ()
    if isinstance(acceptance_index, Mapping):
        rows = acceptance_index.get((deployment_id, advisory_id))
        if rows is None:
            nested = acceptance_index.get(deployment_id, {})
            if isinstance(nested, Mapping):
                rows = nested.get(advisory_id, ())
    return acceptances.accepted_until(rows or (), day) is not None


def _advisories_at(view, day):
    """Project advisory state to the moment the plan is made."""
    source = _field(view, "advisories")
    event_streams = _optional_field(view, "advisory_events", {})
    moment = _optional_field(view, "plan_moment", _optional_field(view, "moment"))
    if not event_streams and moment is None and all(
        isinstance(record, Mapping)
        and record.get("covers", True)
        and (record.get("published_day") is None or record["published_day"] <= day)
        and (record.get("withdrawn_day") is None or record["withdrawn_day"] > day)
        for record in source.values()
    ):
        return source
    if moment is None:
        moment = (day, 10 ** 100)

    projected = {}
    for advisory_id, record in source.items():
        event_data = (
            event_streams.get(advisory_id)
            if isinstance(event_streams, Mapping) and advisory_id in event_streams
            else record
        )
        has_events = (
            isinstance(event_data, Mapping) and "events" in event_data
        ) or not isinstance(event_data, Mapping)
        if has_events:
            base = _optional_field(event_data, "advisory", record)
            current = dict(base) if isinstance(base, Mapping) else {}
            current.update(revisions.advisory_at(event_data, moment))
            projected[advisory_id] = current
        else:
            if not isinstance(record, Mapping):
                current = dict(vars(record))
            elif not any(
                name in record
                for name in ("published_day", "withdrawn_day", "covers")
            ):
                projected[advisory_id] = record
                continue
            else:
                current = dict(record)
            published_day = current.get("published_day")
            withdrawn_day = current.get("withdrawn_day")
            current["covers"] = (
                current.get("covers", True)
                and (published_day is None or published_day <= day)
                and (withdrawn_day is None or withdrawn_day > day)
            )
            projected[advisory_id] = current
    return projected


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

    `items` holds (weight, spans, advisory id) per open exposure of one deployment and
    package. Returns [(start, stop, closed weight, closed count)] covering the releases from
    `first`.
    """
    total_weight = sum(item[0] for item in items)
    changes = {first: [0, 0]}
    for exposure_weight, spans, _ in items:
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


def _closed_weight(items, index):
    """The weight of the exposures that release `index` closes."""
    return sum(
        exposure_weight for exposure_weight, spans, _ in items
        if not any(start <= index < stop for start, stop in spans))


def _new_slots(upgrades, used_slots):
    """The slots a deployment's upgrades add to a plan that already takes `used_slots`."""
    shared = {(name[0], name[1], version) for name, version in upgrades.items()
              if name[0] != PLAIN}
    shared.difference_update(used_slots)
    return sum(name[0] == PLAIN for name in upgrades) + len(shared)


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


def _closable(first, count, spans):
    """Whether some release from index `first` lies outside the (sorted) spans."""
    at = first
    for start, stop in spans:
        if stop <= at:
            continue
        if start > at:
            return True
        at = stop
        if at >= count:
            return False
    return at < count


def _intersect(first, second):
    """The key ranges inside both lists of half-open ranges (None: unbounded)."""
    found = []
    for low_a, high_a in first:
        for low_b, high_b in second:
            low = low_b if low_a is None else low_a if low_b is None else max(low_a, low_b)
            high = high_b if high_a is None else high_a if high_b is None else min(high_a, high_b)
            if low is None or high is None or low < high:
                found.append((low, high))
    return found


def _upgrade(deployment_id, name, text):
    return {"deployment_id": deployment_id, "ecosystem": name[0], "package": name[1],
            "version": text}


class _Choice:
    """The versions a deployment's packages may end up at, as a constraint problem.

    A set of upgrades is a version for each package that takes part in requirements. A
    requirement between two packages binds only when one of them changes. `solutions` narrows
    every package's versions until each has one that goes with the others' and branches
    where several remain.
    """

    def __init__(self, plan, domains, current, planned):
        self.plan = plan
        self.planned = planned    # packages the plan already upgrades: fixed, and not counted
        self.domains = domains
        self.current = current
        self.fits = {}
        for node, values in domains.items():
            # A changed package whose requirement names a package the deployment lacks.
            values.difference_update(
                version for version in list(values) if version != current[node]
                and any(required not in domains for required in plan.requirements_on(node, version)))
        self.neighbours = {node: set() for node in domains}
        for node, values in domains.items():
            for version in values:
                for required in plan.requirements_on(node, version):
                    if required in domains:
                        self.neighbours[node].add(required)
                        self.neighbours[required].add(node)
        self.initial = {node: frozenset(values) for node, values in domains.items()}

    def connected(self, target):
        """Keep only the packages tied to `target` by requirements (the rest cannot matter)."""
        near, pending = {target}, [target]
        while pending:
            for other in self.neighbours[pending.pop()] - near:
                near.add(other)
                pending.append(other)
        self.domains = {node: values for node, values in self.domains.items() if node in near}

    def solutions(self, left, limit, rank):
        """Up to `limit` sets of upgrades with the fewest upgrades that fit in `left` new slots.

        A set is {package: version} of the packages it changes. `rank(package, version)`
        orders the versions a package is tried at (smaller first, after leaving it as it is).
        """
        if any(not values for values in self.domains.values()):
            return []
        small = self._reduced(left)
        probe = []
        self._enumerate({n: set(v) for n, v in small.items()}, set(small), left, None, 1,
                        rank, probe)
        if not probe:
            return []
        size = len(probe[0])
        for fewer in range(1, size):
            found = []
            self._enumerate({n: set(v) for n, v in small.items()}, set(small), left, fewer, 1,
                            rank, found)
            if found:
                size = fewer
                break
        found = []
        self._enumerate(self.domains, set(self.domains), left, size, limit, rank, found)
        return found or probe

    def _reduced(self, left):
        """The versions of each package with one stand-in for those that go with exactly the
        same versions of the other packages (and cost the same)."""
        reduced = {}
        for node, values in self.domains.items():
            if node in self.planned:
                reduced[node] = set(values)
                continue
            first = {}
            for version in sorted(values):
                kind = (version == self.current[node],
                        None if left is None else self._price(node, version),
                        tuple(self._going_with(node, version, other)
                              for other in sorted(self.neighbours[node])))
                first.setdefault(kind, version)
            reduced[node] = set(first.values())
        return reduced

    def _enumerate(self, domains, touched, left, size, limit, rank, found):
        """Collect sets of `size` upgrades (any number when `size` is None) into `found`."""
        if len(found) >= limit or not self._narrow(domains, touched):
            return
        forced = [node for node, values in domains.items()
                  if node not in self.planned and self.current[node] not in values]
        fixed = [node for node in forced if len(domains[node]) == 1]
        if size is not None and len(forced) > size:
            return
        if left is not None and sum(
                min(self._price(node, version) for version in domains[node])
                for node in forced) > left:
            return
        if size is not None and len(fixed) == size:
            # The upgrades are all chosen: every other package stays as it is.
            for node, values in domains.items():
                if node not in self.planned and node not in fixed and len(values) > 1:
                    if self.current[node] not in values:
                        return
                    domains[node] = {self.current[node]}
            if self._narrow(domains, set(domains)):
                found.append({node: next(iter(domains[node])) for node in fixed})
            return
        open_nodes = [node for node, values in domains.items() if len(values) > 1]
        if not open_nodes:
            if size is None:
                found.append({node: next(iter(domains[node])) for node in fixed})
            return
        node = min(open_nodes, key=lambda candidate: (len(domains[candidate]), candidate))
        current = self.current[node]
        for version in sorted(domains[node], key=lambda value: (value != current,
                                                               rank(node, value))):
            trial = {other: set(values) for other, values in domains.items()}
            trial[node] = {version}
            self._enumerate(trial, self.neighbours[node], left, size, limit, rank, found)
            if len(found) >= limit:
                return

    def _price(self, node, version):
        """The new slots upgrading a package to a version takes."""
        if version == self.current[node]:
            return 0
        return 0 if (node[0], node[1], version) in self.plan.used_slots else 1

    def _narrow(self, domains, touched):
        """Drop the versions no choice for the other packages can go with, starting from the
        packages whose neighbours changed; False if a package runs dry."""
        queue = list(touched)
        queued = set(queue)
        while queue:
            node = queue.pop()
            queued.discard(node)
            values = domains[node]
            dropped = [version for version in values
                       if not self._supported(node, version, domains)]
            if dropped:
                values.difference_update(dropped)
                if not values:
                    return False
                for other in self.neighbours[node]:
                    if other not in queued:
                        queue.append(other)
                        queued.add(other)
        return True

    def _supported(self, node, version, domains):
        fits = self.fits
        for other in self.neighbours[node]:
            found = fits.get((node, version, other))
            if found is None:
                found = self._going_with(node, version, other)
            if found.isdisjoint(domains[other]):
                return False
        return True

    def _going_with(self, node, version, other):
        """The versions of `other` that can run together with `node` at `version`."""
        key = (node, version, other)
        found = self.fits.get(key)
        if found is None:
            shared = (node, version, other, version == self.current[node],
                      self.current[other], self.initial[other])
            found = self.fits[key] = self.plan.fit_memo.get(shared)
            if found is None:
                found = self.fits[key] = self.plan.fit_memo[shared] = frozenset(
                    y for y in self.initial[other] if self._fit(node, version, other, y))
        return found

    def _fit(self, node, x, other, y):
        if x == self.current[node] and y == self.current[other]:
            return True
        for source, held, target, version in ((node, x, other, y), (other, y, node, x)):
            bounds = self.plan.requirements_on(source, held).get(target)
            if bounds is None:
                continue
            introduced, fixed = bounds
            if not self.plan.releases.get(target) \
                    or (introduced is not None and version < introduced) \
                    or (fixed is not None and version >= fixed):
                return False
        return True


class _Plan:
    """One planning run: the candidates, the plan so far and the rules it must keep."""

    def __init__(self, day, slots, view):
        self.day = day
        self.slots = slots
        self.deployments = _field(view, "deployments")
        self.releases = _field(view, "releases")
        self.exposures = _field(view, "exposures")
        self.advisories = _advisories_at(view, day)
        self.acceptance_index = _acceptance_index(view)
        self.check_acceptance = bool(self.acceptance_index) or bool(
            self.exposures and _has_field(self.exposures[0], "accepted_until")
        )
        requires_of = (view.get("requires_of") if isinstance(view, Mapping)
                       else getattr(view, "requires_of", None))
        self.has_requires = requires_of is not None
        self.requires_of = requires_of or (lambda _package, _version: ())

        self.attempts = (view.get("attempts") if isinstance(view, Mapping)
                         else getattr(view, "attempts", None)) or {}
        self.cut_teams = self._cut_teams()
        self.success_memo = {}

        self.keys_of = {}
        self.spans_cache = {}
        self.pairs = {}              # name -> {deployment id -> (items, first release index)}
        self.known = {}              # name -> index spans inside any advisory range of it
        self.total = {}              # deployment id -> weight of its exposures on constrained pairs
        self.constrained = set()     # packages taking part in a requirement
        self.related = {}            # package -> packages some release of either requires of the other
        self.reqs_cache = {}

        self.planned = {}            # deployment id -> {name: version key}
        self.chosen = []
        self.used_slots = set()      # (ecosystem, package, version key) of shared slots
        self.plain_used = 0
        self.denied = set()          # (deployment, name, release index) rule 3 refused
        self.stamp = {}              # deployment id -> number of upgrades planned there
        self.dirty = set()
        self.pools = {}              # (state, budget) -> the closing sets found
        self.component_cache = {}    # (deployment, package) -> (stamp, tied packages, bound)
        self.too_costly = {}         # state -> the largest budget no set fits
        self.requirement_memo = {}
        self.fit_memo = {}           # what _Choice learns about versions going together

        self.shared = {}             # name -> _Package
        self.free_plain = []         # sorted candidates of plain pairs outside requirements
        self.free_plain_at = 0
        self.live_plain = {}         # (deployment id, name) -> best release of a constrained pair
        self.constrained_pairs = {}  # deployment id -> [name] of its constrained pairs

        self._gather(day)
        self._build()

    # ---- candidates -------------------------------------------------------------------

    def _keys(self, name):
        keys = self.keys_of.get(name)
        if keys is None:
            keys = self.keys_of[name] = [release[0] for release in self.releases[name]]
        return keys

    def _reqs(self, name):
        """The requirements of every release of `name`, by release index."""
        reqs = self.reqs_cache.get(name)
        if reqs is None:
            reqs = self.reqs_cache[name] = [
                self.requires_of(name, release[0]) or () for release in self.releases[name]]
        return reqs

    def _find_constrained(self):
        """The packages that list a requirement or are required, in any release or running."""
        if not self.has_requires:
            return
        for name, releases in self.releases.items():
            for release in releases:
                self._note(name, self.requires_of(name, release[0]))
        for deployment in self.deployments.values():
            for name, running in deployment["packages"].items():
                self._note(name, self.requires_of(name, running))

    def _note(self, name, requirements):
        if requirements:
            self.constrained.add(name)
            for required, _ in requirements:
                target = (name[0], required)
                self.constrained.add(target)
                self.related.setdefault(name, set()).add(target)
                self.related.setdefault(target, set()).add(name)


    def _cut_teams(self):
        """The teams most of whose upgrades, on the last day anything was planned, did not show
        in a scan since: down for the days, most likely, so a slot spent on them is lost."""
        last = max((attempt[0] for tried in self.attempts.values() for attempt in tried),
                   default=None)
        planned, missing = {}, {}
        for dep_id, tried in self.attempts.items():
            team = self.deployments.get(dep_id, {}).get("team")
            for planned_day, _, _, taken in tried:
                if planned_day == last and team is not None:
                    planned[team] = planned.get(team, 0) + 1
                    missing[team] = missing.get(team, 0) + (not taken)
        return {team for team, count in planned.items()
                if count >= TEAM_MIN and missing[team] * 100 >= TEAM_SHARE * count}

    def _success(self, dep_id, name):
        """The percent chance an upgrade of this package on this deployment takes effect."""
        found = self.success_memo.get((dep_id, name))
        if found is None:
            found = P_FRESH
            if any(attempt[1] == name and not attempt[3] for attempt in self.attempts.get(dep_id, ())):
                found = P_RETRY
            if self.deployments[dep_id].get("team") in self.cut_teams:
                found = found * TEAM_CUT // 100
            self.success_memo[(dep_id, name)] = found
        return found

    def _gather(self, day):
        """The open exposures the plan may close, per package and deployment."""
        weekday = day % 7
        deployments = self.deployments
        exposures = self.exposures
        advisory_data = {}
        for advisory_id, advisory in self.advisories.items():
            if not advisory.get("covers", True):
                continue
            name = (advisory["ecosystem"], advisory["package"])
            releases = self.releases.get(name)
            if releases:
                keys = self._keys(name)
                spans = _advisory_spans(self.spans_cache, advisory_id, advisory, keys)
                advisory_data[advisory_id] = (advisory, name, keys, spans)

        eligible = {}
        for dep_id, deployment in deployments.items():
            if not deployment["frozen"] and weekday in deployment["windows"]:
                eligible[dep_id] = (deployment, _next_window(day, deployment["windows"]))

        open_cache = {}
        self._find_constrained()
        for exposure in exposures:
            if self.check_acceptance and _accepted_on(
                exposure, day, self.acceptance_index
            ):
                continue
            dep_id = exposure["deployment_id"]
            deployment_info = eligible.get(dep_id)
            if deployment_info is None:
                continue
            advisory_info = advisory_data.get(exposure["advisory_id"])
            if advisory_info is None:
                continue
            deployment, ahead = deployment_info
            advisory, name, keys, spans = advisory_info
            running = deployment["packages"].get(name)
            if running is None:
                continue
            opened = open_cache.get((exposure["advisory_id"], running))
            if opened is None:
                opened = open_cache[(exposure["advisory_id"], running)] = inside(
                    running, advisory["ranges"])
            if not opened:
                continue
            value = weight(deployment["criticality"], advisory["severity"],
                           advisory["exploited_day"], exposure["fix_by"], day)
            if day <= exposure["fix_by"] < day + ahead:
                value *= DEADLINE_BOOST   # not overdue yet, but it will be before the next window
            value *= self._success(dep_id, name)
            members = self.pairs.setdefault(name, {})
            if dep_id not in members:
                members[dep_id] = ([], bisect_right(keys, running))
            members[dep_id][0].append((value, spans, exposure["advisory_id"]))

    def _build(self):
        for name, members in self.pairs.items():
            keys = self._keys(name)
            known = self.known[name] = _merged_spans(
                span for advisory_id, advisory in self.advisories.items()
                if advisory.get("covers", True)
                and (advisory["ecosystem"], advisory["package"]) == name
                for span in _advisory_spans(self.spans_cache, advisory_id, advisory, keys))
            if name[0] != PLAIN:
                self.shared[name] = _Package(name, self.releases[name], known)
            for dep_id, (items, first) in members.items():
                if name in self.constrained:
                    self.constrained_pairs.setdefault(dep_id, []).append(name)
                    self.total[dep_id] = self.total.get(dep_id, 0) + sum(item[0] for item in items)
                    self._contribute(dep_id, name)
                    continue
                segments = _segments(first, len(keys), items)
                if name[0] == PLAIN:
                    best = _plain_best(segments, known, len(items))
                    if best is not None:
                        self.free_plain.append(((-best[0], best[1], (PLAIN, dep_id, name[1])),
                                                dep_id, name, best[2]))
                else:
                    self.shared[name].add(dep_id, segments, len(items))
        self.free_plain.sort(key=lambda candidate: candidate[0])

    # ---- requirement-aware candidates -------------------------------------------------

    def _contribute(self, dep_id, name):
        """Count the releases a deployment may take for a constrained package, as the plan is."""
        items, first = self.pairs[name][dep_id]
        segments = self._allowed_segments(dep_id, name, items, first)
        if not segments:
            return
        if name[0] == PLAIN:
            best = _plain_best(segments, self.known[name], len(items))
            if best is not None:
                self.live_plain[(dep_id, name)] = best
        else:
            self.shared[name].add(dep_id, segments, len(items))

    def _retract(self, dep_id, name):
        """Forget a deployment's candidates for a package."""
        self.live_plain.pop((dep_id, name), None)
        package = self.shared.get(name)
        if package is not None and dep_id in package.members:
            package.remove(dep_id)

    def _allowed_segments(self, dep_id, name, items, first):
        """The closing stretches of releases, cut to those that keep the requirements true."""
        keys = self._keys(name)
        count = len(keys)
        segments = [s for s in _segments(first, count, items) if s[3] > 0]
        final = dict(self.deployments[dep_id]["packages"])
        final.update(self.planned.get(dep_id, {}))
        low, high = self._incoming(name, final)
        lowest = 0 if low is None else bisect_left(keys, low)
        highest = count if high is None else bisect_left(keys, high)
        reqs = self._reqs(name)
        found = []
        for start, stop, closed_weight, closed_count in segments:
            stop = min(stop, highest)
            run = None
            for index in range(max(start, lowest), stop):
                if (dep_id, name, index) not in self.denied \
                        and self._hold(reqs[index], name[0], final):
                    if run is None:
                        run = index
                elif run is not None:
                    found.append((run, index, closed_weight, closed_count))
                    run = None
            if run is not None:
                found.append((run, stop, closed_weight, closed_count))
        return found

    def _incoming(self, name, final):
        """The version interval of `name` that what the deployment runs (or will) requires."""
        low = high = None
        for source, version in final.items():
            if source == name or source[0] != name[0]:
                continue
            for required, (introduced, fixed) in self.requires_of(source, version) or ():
                if required != name[1]:
                    continue
                if introduced is not None and (low is None or introduced > low):
                    low = introduced
                if fixed is not None and (high is None or fixed < high):
                    high = fixed
        return low, high

    def _hold(self, requirements, ecosystem, final):
        """Whether a release's requirements are met by the versions in `final`."""
        for required, (introduced, fixed) in requirements:
            target = (ecosystem, required)
            version = final.get(target)
            if version is None or (introduced is not None and version < introduced) \
                    or (fixed is not None and version >= fixed) or not self.releases.get(target):
                return False
        return True

    def _valid(self, dep_id, name, index):
        """Rule 3 for the upgrade on top of the deployment's planned ones (the authority)."""
        if (dep_id, name, index) in self.denied:
            return False
        upgrades = dict(self.planned.get(dep_id, {}))
        upgrades[name] = self.releases[name][index][0]
        return deps.allowed(self.deployments[dep_id]["packages"], upgrades,
                            self.requires_of, self.releases)

    # ---- taking candidates ------------------------------------------------------------

    def _used(self):
        return len(self.used_slots) + self.plain_used

    def _upgrade_to(self, dep_id, name, index):
        release = self.releases[name][index]
        self.planned.setdefault(dep_id, {})[name] = release[0]
        self.chosen.append(_upgrade(dep_id, name, release[1]))
        if name[0] == PLAIN:
            self.plain_used += 1
        else:
            self.used_slots.add((name[0], name[1], release[0]))
        self._retract(dep_id, name)
        self.stamp[dep_id] = self.stamp.get(dep_id, 0) + 1
        self.dirty.add(dep_id)

    def _take_pair(self, dep_id, name, index):
        """Upgrade one deployment's package, unless rule 3 refuses it. True when upgraded."""
        if name in self.constrained and not self._valid(dep_id, name, index):
            self.denied.add((dep_id, name, index))
            self.dirty.add(dep_id)
            return False
        self._upgrade_to(dep_id, name, index)
        return True

    def _refresh(self):
        """Work the candidates of upgraded deployments out again."""
        for dep_id in sorted(self.dirty):
            planned = self.planned.get(dep_id, {})
            for name in self.constrained_pairs.get(dep_id, ()):
                self._retract(dep_id, name)
                if name not in planned:
                    self._contribute(dep_id, name)
        self.dirty.clear()

    def _join_used_slots(self):
        """Upgrade, at no cost, every deployment a slot already taken closes something for."""
        joined = True
        while joined:
            joined = False
            for ecosystem, package_name, version in sorted(self.used_slots):
                name = (ecosystem, package_name)
                package = self.shared.get(name)
                if package is None or name not in self.constrained:
                    continue
                index = bisect_left(self._keys(name), version)
                for dep_id in sorted(d for d in package.members if package.closes(d, index)):
                    joined = self._take_pair(dep_id, name, index) or joined
                self._refresh()

    def _best_single(self):
        """The most valuable single candidate: (key, kind, what), or None."""
        best = None
        for name, package in self.shared.items():
            found = package.best()
            if found is not None and (best is None or found[0] < best[0]):
                best = (found[0], "group", (name, found[1]))
        while self.free_plain_at < len(self.free_plain):
            _, dep_id, name, _ = self.free_plain[self.free_plain_at]
            if name not in self.planned.get(dep_id, {}):
                break
            self.free_plain_at += 1
        if self.free_plain_at < len(self.free_plain):
            head = self.free_plain[self.free_plain_at]
            if best is None or head[0] < best[0]:
                best = (head[0], "free plain", head)
        for (dep_id, name), (closed_weight, left_open, index) in self.live_plain.items():
            key = (-closed_weight, left_open, (PLAIN, dep_id, name[1]))
            if best is None or key < best[0]:
                best = (key, "plain", (dep_id, name, index))
        return best

    def _take_single(self, single):
        _, kind, what = single
        if kind == "free plain":
            self.free_plain_at += 1
            _, dep_id, name, index = what
            self._upgrade_to(dep_id, name, index)
        elif kind == "plain":
            self._take_pair(*what)
        else:
            name, index = what
            package = self.shared[name]
            for dep_id in sorted(d for d in package.members if package.closes(d, index)):
                self._take_pair(dep_id, name, index)
        self._refresh()

    # ---- closing sets -----------------------------------------------------------------

    def _has_single(self, dep_id, name):
        if name[0] == PLAIN:
            return (dep_id, name) in self.live_plain
        return dep_id in self.shared[name].members

    def _component(self, dep_id, name):
        """The packages of a deployment tied to `name` by requirements, and the most a set
        of upgrades of them can close: the weight of their exposures not yet planned."""
        at = self.stamp.get(dep_id, 0)
        found = self.component_cache.get((dep_id, name))
        if found is None or found[0] != at:
            packages = self.deployments[dep_id]["packages"]
            planned = self.planned.get(dep_id, {})
            near, pending = {name}, [name]
            while pending:
                for other in self.related.get(pending.pop(), ()):
                    if other in packages and other not in near:
                        near.add(other)
                        pending.append(other)
            nodes = tuple(sorted(near))
            bound = sum(item[0] for node in nodes if node not in planned
                        for item in self.pairs.get(node, {}).get(dep_id, ([],))[0])
            found = self.component_cache[(dep_id, name)] = (at, nodes, bound)
        return found[1], found[2]

    def _needing_sets(self, left):
        """The (deployment, package) pairs no allowed single upgrade closes, with the most
        a set of upgrades could close, heaviest first.

        Only pairs with an exposure some release closes are listed; with no slot left, only
        those of a package that already has a slot.
        """
        shared = {slot[:2] for slot in self.used_slots} if left == 0 else None
        found = []
        for dep_id, names in self.constrained_pairs.items():
            planned = self.planned.get(dep_id, {})
            for name in names:
                if name in planned or self._has_single(dep_id, name) \
                        or (shared is not None and name not in shared):
                    continue
                items, first = self.pairs[name][dep_id]
                count = len(self._keys(name))
                if any(_closable(first, count, spans) for _, spans, _ in items):
                    found.append((-self._component(dep_id, name)[1], dep_id, name))
        found.sort()
        return found

    def _key(self, dep_id, name):
        """What a search for the closing sets of a pair depends on: the closing ranges and
        the versions the packages tied to it run (or will, as planned)."""
        ranges = None
        for _, _, advisory_id in self.pairs[name][dep_id][0]:
            advisory_ranges = self.advisories[advisory_id]["ranges"]
            ranges = advisory_ranges if ranges is None else _intersect(ranges, advisory_ranges)
        packages = self.deployments[dep_id]["packages"]
        planned = self.planned.get(dep_id, {})
        return (name, frozenset(ranges),
                tuple((node, packages[node], planned.get(node))
                      for node in self._component(dep_id, name)[0]))

    def _sets(self, dep_id, name, left):
        """Closing sets of one deployment's pair, with the fewest upgrades, that fit in `left`
        new slots; empty when there is none.

        A set closes some exposure of the pair when it upgrades the package to a release
        outside the ranges of all of them together, so one search serves every exposure. The
        search depends only on `_key`, so every deployment in that state shares it.
        """
        key = self._key(dep_id, name)
        if left == 0:
            return self._pool(key, dep_id, name, 0)
        pool = self._pool(key, dep_id, name, None)
        fitting = [s for s in pool if _new_slots(s, self.used_slots) <= left]
        if fitting or not pool:
            return fitting
        # Sets exist but none fits. A budget that failed stays failed as slots get used.
        failed = self.too_costly.get(key)
        if failed is not None and left <= failed:
            return []
        fitting = self._pool(key, dep_id, name, left)
        if not fitting:
            self.too_costly[key] = left
        return fitting

    def _pool(self, key, dep_id, name, left):
        """The sets of a state that fit in `left` new slots (any number when None), the
        newest releases first. A budget is a point of the plan, so it fixes the slots taken."""
        found = self.pools.get((key, left))
        if found is None:
            if left is not None and not self.pools.get((key, None), True):
                found = []                      # no set at all
            else:
                found = self._choice(dep_id, name).solutions(left, SET_LIMIT, self._newest)
            self.pools[(key, left)] = found
        return found

    def _newest(self, node, version):
        """A version order for trying versions: the newest first."""
        return -bisect_left(self._keys(node), version)

    def requirements_on(self, name, version):
        """What a release requires, as {required name: (introduced, fixed)}."""
        key = (name, version)
        found = self.requirement_memo.get(key)
        if found is None:
            found = self.requirement_memo[key] = {
                (name[0], required): bounds
                for required, bounds in self.requires_of(name, version) or ()}
        return found

    def _choice(self, dep_id, name):
        """The versions the packages tied to a pair may end up at, closing the pair."""
        ranges = None
        for _, _, advisory_id in self.pairs[name][dep_id][0]:
            advisory_ranges = self.advisories[advisory_id]["ranges"]
            ranges = advisory_ranges if ranges is None else _intersect(ranges, advisory_ranges)
        planned = self.planned.get(dep_id, {})
        domains, current = {}, {}
        for node, running in self.deployments[dep_id]["packages"].items():
            if node in self.constrained:
                current[node] = running
                domains[node] = {planned[node]} if node in planned else {
                    running, *(release[0] for release in self.releases.get(node, ())
                               if release[0] > running)}
        domains[name] = {version for version in domains[name] if version != current[name]
                         and not inside(version, ranges)}
        choice = _Choice(self, domains, current, planned)
        choice.connected(name)
        return choice

    def _set_value(self, dep_id, solution):
        """The weight a deployment's set of upgrades closes."""
        total = 0
        for name, version in solution.items():
            held = self.pairs.get(name, {}).get(dep_id)
            if held is not None:
                total += _closed_weight(held[0], bisect_left(self._keys(name), version))
        return total

    def _best_set(self, rate):
        """The closing set worth more per new slot than `rate`: (deployment id, set), or None."""
        left = self.slots - self._used()
        best, best_rate = None, rate
        for neg_total, dep_id, name in self._needing_sets(left):
            if -neg_total <= best_rate:
                break      # a set cannot be worth more than all the deployment's exposures
            for solution in self._sets(dep_id, name, left):
                new = _new_slots(solution, self.used_slots)
                worth = float("inf") if new == 0 else self._set_value(dep_id, solution) / new
                if worth > best_rate:
                    best, best_rate = (dep_id, solution), worth
        return best

    # ---- the plan ---------------------------------------------------------------------

    def run(self):
        """Take candidates until the slots are used or nothing that fits closes anything."""
        while True:
            self._join_used_slots()
            single = self._best_single() if self._used() < self.slots else None
            rate = -single[0][0] if single is not None else -1
            picked = self._best_set(rate) if self.constrained_pairs else None
            if picked is not None:
                dep_id, solution = picked
                for name, version in sorted(solution.items()):
                    self._upgrade_to(dep_id, name, bisect_left(self._keys(name), version))
                self._refresh()
            elif single is not None:
                self._take_single(single)
            else:
                break
        return self.chosen


def _advisory_spans(cache, advisory_id, advisory, keys):
    """The index spans of an advisory's ranges over `keys`, remembered in `cache`."""
    spans = cache.get(advisory_id)
    if spans is None:
        spans = cache[advisory_id] = _spans(keys, _merge_ranges(advisory["ranges"]))
    return spans


def plan_upgrades(day, slots, view):
    """Return the upgrades of the requirement-aware slot greedy, in the order they are taken.

    ``view`` may be a mapping or an object whose attributes match the contract.
    """
    if slots <= 0:
        return []
    return _Plan(day, slots, view).run()
