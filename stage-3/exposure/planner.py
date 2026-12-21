"""Stage 3's rule-aware, exposure-ordered starting policy."""

from bisect import bisect_right
from collections.abc import Mapping
from heapq import heappop, heappush

from . import deps
from .domain import inside, weight

PLAIN = "plain"


def _field(value, name):
    """Read either a mapping-backed view or a small attribute-backed view."""
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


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
    release_keys = {
        name: [release[0] for release in releases]
        for name, releases in releases_by_package.items()
    }
    advisories = _field(view, "advisories")
    requires_of = (
        view.get("requires_of", lambda _package, _version: ())
        if isinstance(view, Mapping)
        else getattr(view, "requires_of", lambda _package, _version: ())
    )
    weekday = day % 7

    exposure_groups = {}
    open_cache = {}
    closable_cache = {}
    score_cache = {}
    for exposure in _field(view, "exposures"):
        deployment = deployments.get(exposure["deployment_id"])
        advisory = advisories.get(exposure["advisory_id"])
        if (
            deployment is None or advisory is None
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
            keys = release_keys.get(name, ())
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

    chosen = []
    planned_by_deployment = {}
    used_slots = set()
    plain_slots = 0
    single_cache = {}
    closing_cache = {}
    component_cache = {}

    def slots_used():
        return len(used_slots) + plain_slots

    def add_upgrade(deployment_id, name, version, text):
        nonlocal plain_slots
        planned_by_deployment.setdefault(deployment_id, {})[name] = version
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

    def component_view(deployment_id, deployment, target):
        """Return this target's requirement component for the deployment.

        Closing-set search only reads packages connected through current or
        available-release requirement edges. Keeping the rest of the fleet out
        of each search avoids rebuilding irrelevant options and constraints.
        """
        components = component_cache.get(deployment_id)
        if components is None:
            graph = deps._component(
                deployment["packages"], releases_by_package, requires_of
            )
            components = {}
            for package in graph:
                if package in components:
                    continue
                component = {package}
                pending = [package]
                while pending:
                    node = pending.pop()
                    for neighbor in graph[node] - component:
                        component.add(neighbor)
                        pending.append(neighbor)
                frozen_component = frozenset(component)
                for member in component:
                    components[member] = frozen_component
            component_cache[deployment_id] = components

        names = components.get(target, frozenset((target,)))
        packages = {
            name: version for name, version in deployment["packages"].items()
            if name in names
        }
        releases = {
            name: values for name, values in releases_by_package.items()
            if name in names
        }
        return packages, releases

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

        # A local plan change affects only this deployment's candidates. Cache
        # the rule-3-allowed release order by its planned state; global slot
        # accounting is applied below and remains current on every visit.
        cache_key = (
            deployment_id, name, exposure["advisory_id"],
            tuple(sorted(planned.items())),
        )
        candidates = single_cache.get(cache_key)
        if candidates is None:
            candidates = single_cache[cache_key] = {
                "release_index": 0,
                "allowed": [],
                "exhausted": False,
            }

        def slot_cost(version):
            if name[0] == PLAIN:
                return 1
            return int((name[0], name[1], version) not in used_slots)

        # Revisit cached allowed versions first: a shared slot may have become
        # free to reuse since the previous exposure was considered.
        for version, text in candidates["allowed"]:
            if slots_used() + slot_cost(version) <= slots:
                return name, version, text

        releases = releases_by_package.get(name, ())
        while not candidates["exhausted"]:
            index = candidates["release_index"]
            if index >= len(releases):
                candidates["exhausted"] = True
                break
            version, text = releases[index][0], releases[index][1]
            candidates["release_index"] = index + 1
            if version <= running or inside(version, advisory["ranges"]):
                continue
            proposed = dict(planned)
            proposed[name] = version
            if not deps.allowed(
                deployment["packages"], proposed, requires_of, releases_by_package
            ):
                continue
            candidates["allowed"].append((version, text))
            if slots_used() + slot_cost(version) <= slots:
                return name, version, text
        return None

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
        cache_key = (
            deployment_id, name, tuple(advisory["ranges"]),
            tuple(sorted(planned.items())), remaining, frozenset(used_slots),
        )
        cached = closing_cache.get(cache_key)
        if cached is not None:
            return cached

        packages, releases = component_view(deployment_id, deployment, name)
        local_planned = {
            package: version for package, version in planned.items()
            if package in packages
        }
        solutions = deps.closing_sets(
            packages, name, advisory["ranges"], releases,
            requires_of,
            planned_upgrades=local_planned,
            remaining_slots=remaining,
            used_slots=used_slots,
        )
        closing_cache[cache_key] = solutions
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
