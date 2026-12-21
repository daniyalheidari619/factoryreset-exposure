"""Stage 3's rule-aware, exposure-ordered starting policy.

The policy is the spec's "A starting policy" (V11): walk the open exposures by descending
weight, then deployment and advisory id, adding the oldest rule-3-allowed single upgrade that
closes each; repeat while a walk adds something; when it adds nothing, add the fewest-upgrade
closing set (fewest new slots, then the lexically oldest) of the first exposure that has one;
stop when there is none. Slot accounting is plan-wide: plain upgrades cost one each, a shared
package/version slot is reused.

Only its speed is engineered. What the policy decides is fixed by the rules of `deps`:

* a single upgrade is checked against the requirements it touches (what it requires, and what
  requires it) instead of through `deps.allowed` for every release, and the allowed releases of
  a deployment's package are remembered until the deployment is upgraded again;
* whether an exposure has a closing set is first decided by `_Choice`, a constraint solver over
  the versions the deployment's packages may end up at; `deps.closing_sets` is called only when
  one exists, to choose the set, so the plan is the one it would give. A deployment that has no
  set stays without one for any budget no larger, so it is not asked again until one of its
  packages is upgraded.
"""

from bisect import bisect_right
from collections.abc import Mapping
from heapq import heappop, heappush

from . import acceptances, revisions
from . import deps
from .domain import inside, weight

PLAIN = "plain"


def _field(value, name):
    """Read either a mapping-backed view or a small attribute-backed view."""
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


def _optional_field(value, name, default=None):
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _acceptance_index(view):
    """Index optional acceptance histories once, avoiding an exposure × history walk."""
    all_acceptances = _optional_field(view, "acceptances", ())
    if all_acceptances is None:
        return {}
    if isinstance(all_acceptances, Mapping):
        # Preserve the helper's supported (deployment, advisory) and nested shapes.
        return all_acceptances
    indexed = {}
    for row in all_acceptances:
        pair = (
            _optional_field(row, "deployment_id"),
            _optional_field(row, "advisory_id"),
        )
        indexed.setdefault(pair, []).append(row)
    return indexed


def _accepted_on(exposure, day, view, acceptance_index=None):
    """Whether the view says this exposure is accepted on the plan day."""
    until = _optional_field(exposure, "accepted_until")
    if isinstance(until, int) and not isinstance(until, bool) and until >= day:
        return True

    index = _acceptance_index(view) if acceptance_index is None else acceptance_index
    deployment_id = exposure["deployment_id"]
    advisory_id = exposure["advisory_id"]
    if isinstance(index, Mapping):
        rows = index.get((deployment_id, advisory_id))
        if rows is None:
            rows = index.get(deployment_id, {})
            if isinstance(rows, Mapping):
                rows = rows.get(advisory_id, ())
    else:
        rows = ()
    return acceptances.accepted_until(rows, day) is not None


def _advisories_at(view, day, exposures=None):
    """Project event-backed advisory states to the moment the plan is made."""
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
        # A newly accepted plan follows all already accepted requests on that day.
        moment = (day, 10 ** 100)

    projected = {}
    advisory_ids = (
        source.keys() if exposures is None
        else {exposure["advisory_id"] for exposure in exposures}
    )
    for advisory_id in advisory_ids:
        record = source.get(advisory_id)
        if record is None:
            continue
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
            state = revisions.advisory_at(event_data, moment)
            current = dict(base) if isinstance(base, Mapping) else {}
            current.update(state)
            projected[advisory_id] = current
            continue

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

    def signature(self):
        """What the problem is, so that deployments running the same versions share an answer."""
        return tuple(sorted(
            (node, self.current[node], tuple(sorted(values)), node in self.planned)
            for node, values in self.domains.items()))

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


class _Requirements:
    """What the releases of a view require, and the checks built on it."""

    def __init__(self, deployments, releases, requires_of, used_slots):
        self.releases = releases
        self.requires_of = requires_of
        self.used_slots = used_slots     # the plan's shared slots, kept current by the planner
        self.fit_memo = {}               # what _Choice learns about versions going together
        self.memo = {}
        self.constrained = set()         # packages that list a requirement or are required
        for name, known in releases.items():
            for release in known:
                self._note(name, requires_of(name, release[0]))
        for deployment in deployments.values():
            for name, running in deployment["packages"].items():
                self._note(name, requires_of(name, running))

    def _note(self, name, requirements):
        if requirements:
            self.constrained.add(name)
            self.constrained.update((name[0], required) for required, _ in requirements)

    def requirements_on(self, name, version):
        """What a release requires, as {required name: (introduced, fixed)}."""
        found = self.memo.get((name, version))
        if found is None:
            found = self.memo[(name, version)] = {
                (name[0], required): bounds
                for required, bounds in self.requires_of(name, version) or ()}
        return found

    def holds(self, name, version, final):
        """Whether a release's own requirements are met by the versions in `final`."""
        for target, (introduced, fixed) in self.requirements_on(name, version).items():
            there = final.get(target)
            if there is None or (introduced is not None and there < introduced) \
                    or (fixed is not None and there >= fixed) or not self.releases.get(target):
                return False
        return True

    def incoming(self, name, final):
        """The interval of versions of `name` that what requires it in `final` accepts."""
        low = high = None
        for source, version in final.items():
            if source == name or source[0] != name[0]:
                continue
            bounds = self.requirements_on(source, version).get(name)
            if bounds is not None:
                introduced, fixed = bounds
                if introduced is not None and (low is None or introduced > low):
                    low = introduced
                if fixed is not None and (high is None or fixed < high):
                    high = fixed
        return low, high

    def choice(self, packages, planned, name, ranges):
        """The versions the packages tied to `name` may end up at, closing it."""
        domains, current = {}, {}
        for node, running in packages.items():
            if node in self.constrained:
                current[node] = running
                domains[node] = {planned[node]} if node in planned else {
                    running, *(release[0] for release in self.releases.get(node, ())
                               if release[0] > running)}
        domains[name] = {version for version in domains[name] if version != current[name]
                         and not inside(version, ranges)}
        found = _Choice(self, domains, current, planned)
        found.connected(name)
        return found




def plan_upgrades(day, slots, view):
    """Return upgrades selected by the Stage 3 starting policy.

    Walk open exposures by descending weight, then deployment and advisory ID.
    Add the oldest rule-3-allowed single upgrade that closes each exposure and
    repeat after any progress. When a full walk adds nothing, try the first
    exposure with a valid minimum closing set. Slot accounting is plan-wide:
    plain upgrades each cost one, while a shared package/version slot is reused.
    """
    if slots <= 0:
        return []

    deployments = _field(view, "deployments")
    releases_by_package = {
        name: sorted(releases, key=lambda release: release[0])
        for name, releases in _field(view, "releases").items()
    }
    exposure_rows = _field(view, "exposures")
    advisories = _advisories_at(view, day, exposure_rows)
    all_acceptances = _optional_field(view, "acceptances", ())
    first_exposure = exposure_rows[0] if exposure_rows else None
    has_accepted_until = (
        "accepted_until" in first_exposure
        if isinstance(first_exposure, Mapping)
        else hasattr(first_exposure, "accepted_until")
    ) if first_exposure is not None else False
    if not all_acceptances and not has_accepted_until:
        # Stage-3 views have neither acceptance source; keep the baseline hot path.
        exposures = exposure_rows
    else:
        acceptance_index = _acceptance_index(view)
        exposures = [
            exposure for exposure in exposure_rows
            if not _accepted_on(exposure, day, view, acceptance_index)
        ]
    requires_of = (
        view.get("requires_of", lambda _package, _version: ())
        if isinstance(view, Mapping)
        else getattr(view, "requires_of", lambda _package, _version: ())
    )
    weekday = day % 7

    chosen = []
    planned_by_deployment = {}
    used_slots = set()
    plain_slots = 0
    stamp = {}                  # deployment id -> upgrades planned there so far
    allowed_cache = {}          # (deployment, package, advisory, stamp) -> allowed releases
    incoming_cache = {}         # (deployment, package, stamp) -> interval required of it
    same_search = {}            # what a search depends on -> a budget no set fits
    no_set = {}                 # (deployment, advisory) -> (stamp, a budget no closing set fits)
    requirements = _Requirements(deployments, releases_by_package, requires_of, used_slots)

    exposure_groups = {}
    open_cache = {}
    closable_cache = {}
    score_cache = {}
    for exposure in exposures:
        deployment = deployments.get(exposure["deployment_id"])
        advisory = advisories.get(exposure["advisory_id"])
        if (
            deployment is None or advisory is None
            or not advisory.get("covers", True)
            or deployment["frozen"] or weekday not in deployment["windows"]
        ):
            continue
        name = (advisory["ecosystem"], advisory["package"])
        running = deployment["packages"].get(name)
        if running is None:
            continue
        cache_key = (name, running, exposure["advisory_id"])
        open_now = open_cache.get(cache_key)
        if open_now is None:
            open_now = open_cache[cache_key] = inside(running, advisory["ranges"])
        if not open_now:
            continue
        closable = closable_cache.get(cache_key)
        if closable is None:
            keys = [release[0] for release in releases_by_package.get(name, ())]
            at = bisect_right(keys, running)
            closable = closable_cache[cache_key] = any(
                not inside(version, advisory["ranges"])
                for version in keys[at:]
            )
        if not closable:
            continue
        weight_key = (
            deployment["criticality"], advisory["severity"],
            advisory["exploited_day"], exposure["fix_by"],
        )
        score = score_cache.get(weight_key)
        if score is None:
            score = score_cache[weight_key] = weight(
                *weight_key, day
            )
        group = (exposure["deployment_id"], name)
        exposure_groups.setdefault(group, []).append((
            -score, exposure["advisory_id"], exposure
        ))
    for group in exposure_groups.values():
        group.sort()
    grouped = list(exposure_groups.items())

    def slots_used():
        return len(used_slots) + plain_slots

    def add_upgrade(deployment_id, name, version, text):
        nonlocal plain_slots
        planned_by_deployment.setdefault(deployment_id, {})[name] = version
        stamp[deployment_id] = stamp.get(deployment_id, 0) + 1
        chosen.append({
            "deployment_id": deployment_id,
            "ecosystem": name[0],
            "package": name[1],
            "version": text,
        })
        if name[0] == PLAIN:
            plain_slots += 1
        else:
            used_slots.add((name[0], name[1], version))

    def active(deployment):
        return not deployment["frozen"] and weekday in deployment["windows"]

    def next_single(exposure):
        deployment_id = exposure["deployment_id"]
        deployment = deployments.get(deployment_id)
        advisory = advisories.get(exposure["advisory_id"])
        if deployment is None or advisory is None or not active(deployment):
            return None
        name = (advisory["ecosystem"], advisory["package"])
        running = deployment["packages"].get(name)
        planned = planned_by_deployment.get(deployment_id, {})
        if running is None or name in planned or not inside(running, advisory["ranges"]):
            return None

        # The releases that close the exposure and that rule 3 lets join the plan, oldest
        # first, as of the deployment's plan so far; found as far as they are needed.
        at = stamp.get(deployment_id, 0)
        key = (deployment_id, name, exposure["advisory_id"], at)
        state = allowed_cache.get(key)
        if state is None:
            state = allowed_cache[key] = [0, []]
        interval = incoming_cache.get((deployment_id, name, at))
        if interval is None:
            final = dict(deployment["packages"])
            final.update(planned)
            interval = incoming_cache[(deployment_id, name, at)] = (
                requirements.incoming(name, final), final)
        (low, high), final = interval
        releases = releases_by_package.get(name, ())
        found = state[1]
        position = 0
        while True:
            if position < len(found):
                version, text = found[position]
                position += 1
            else:
                while state[0] < len(releases):
                    release = releases[state[0]]
                    state[0] += 1
                    version = release[0]
                    if version <= running or inside(version, advisory["ranges"]) \
                            or (low is not None and version < low) \
                            or (high is not None and version >= high) \
                            or not requirements.holds(name, version, final):
                        continue
                    found.append((version, release[1]))
                    break
                else:
                    return None
                version, text = found[position]
                position += 1
            if name[0] == PLAIN:
                cost = 1
            else:
                cost = int((name[0], name[1], version) not in used_slots)
            if slots_used() + cost <= slots:
                # `requirements.incoming` and `.holds` above check precisely the requirements
                # touched by this one-package proposal. Calling deps.allowed here would rebuild
                # release-key sets for every package on every deployment.
                return name, version, text

    def next_closing_set(exposure):
        deployment_id = exposure["deployment_id"]
        deployment = deployments.get(deployment_id)
        advisory = advisories.get(exposure["advisory_id"])
        if deployment is None or advisory is None or not active(deployment):
            return []
        name = (advisory["ecosystem"], advisory["package"])
        if (
            name not in deployment["packages"]
            or name in planned_by_deployment.get(deployment_id, {})
            or not inside(deployment["packages"][name], advisory["ranges"])
        ):
            return []
        planned = planned_by_deployment.get(deployment_id, {})
        remaining = slots - slots_used()
        failed = no_set.get((deployment_id, exposure["advisory_id"]))
        if failed is not None and failed[0] == stamp.get(deployment_id, 0) \
                and remaining <= failed[1]:
            return []
        solutions = []
        if name not in requirements.constrained:
            possible = any(
                release[0] > deployment["packages"][name]
                and not inside(release[0], advisory["ranges"])
                and (remaining >= 1 or (
                    name[0] != PLAIN and (name[0], name[1], release[0]) in used_slots))
                for release in releases_by_package.get(name, ()))
        else:
            # Deployments running the same versions of the packages in requirements, with the
            # same plan so far, and advisories leaving the same closing releases, share a search.
            running = deployment["packages"][name]
            closing = frozenset(
                release[0] for release in releases_by_package.get(name, ())
                if release[0] > running and not inside(release[0], advisory["ranges"]))
            if remaining == 0 and (name[0] == PLAIN or not any(
                    (name[0], name[1], version) in used_slots for version in closing)):
                return []      # with no slot left the package needs a shared slot already taken
            same = (name, closing,
                    tuple(sorted(item for item in deployment["packages"].items()
                                 if item[0] in requirements.constrained)),
                    tuple(sorted(item for item in planned.items()
                                 if item[0] in requirements.constrained)))
            tried = same_search.get(same)
            if tried is not None and remaining <= tried:
                return []
            possible = bool(requirements.choice(
                deployment["packages"], planned, name, advisory["ranges"]
            ).solutions(remaining, 1, lambda _package, version: version))
            if not possible:
                same_search[same] = remaining
        if possible:
            solutions = deps.closing_sets(
                deployment["packages"], name, advisory["ranges"], releases_by_package,
                requires_of,
                planned_upgrades=planned,
                remaining_slots=remaining,
                used_slots=used_slots,
            )
        if not solutions:
            no_set[(deployment_id, exposure["advisory_id"])] = (
                stamp.get(deployment_id, 0), remaining)
        return solutions

    def exposure_heap():
        heap = []
        for group_index, ((deployment_id, name), group) in enumerate(grouped):
            if name in planned_by_deployment.get(deployment_id, {}):
                continue
            score, advisory_id, exposure = group[0]
            heappush(heap, (
                score, deployment_id, advisory_id, group_index, 0, exposure
            ))
        return heap

    def advance(heap, group_index, item_index):
        deployment_id, name = grouped[group_index][0]
        group = grouped[group_index][1]
        next_index = item_index + 1
        if (
            next_index < len(group)
            and name not in planned_by_deployment.get(deployment_id, {})
        ):
            score, advisory_id, exposure = group[next_index]
            heappush(heap, (
                score, deployment_id, advisory_id, group_index, next_index, exposure
            ))

    while True:
        added = False
        heap = exposure_heap()
        while heap:
            _, _, _, group_index, item_index, exposure = heappop(heap)
            candidate = next_single(exposure)
            if candidate is None:
                advance(heap, group_index, item_index)
                continue
            name, version, text = candidate
            add_upgrade(exposure["deployment_id"], name, version, text)
            added = True
            # Further exposures in this deployment/package are now ineligible.
        if added:
            continue

        selected = None
        heap = exposure_heap()
        while heap:
            _, _, _, group_index, item_index, exposure = heappop(heap)
            solutions = next_closing_set(exposure)
            if solutions:
                selected = (exposure["deployment_id"], solutions[0])
                break
            advance(heap, group_index, item_index)
        if selected is None:
            break

        deployment_id, solution = selected
        for name, version in sorted(solution.items()):
            text = next(
                release[1] for release in releases_by_package[name]
                if release[0] == version
            )
            add_upgrade(deployment_id, name, version, text)

    return chosen
