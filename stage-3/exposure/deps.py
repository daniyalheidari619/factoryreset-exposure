"""Requirement graph helpers for stage 3.

``requires_of(package, version_key)`` returns pairs of required package name and
half-open version range. Package names are ecosystem-local, so all graph nodes
are ``(ecosystem, package)`` pairs.
"""

from collections.abc import Mapping


def _contains(version, version_range):
    introduced, fixed = version_range
    return (introduced is None or version >= introduced) and (
        fixed is None or version < fixed
    )


def _requirements(requires_of, name, version):
    """Normalize a package release's requirement entries."""
    return requires_of(name, version) or ()


def via(packages, requires_of):
    """Map each installed package to its reachable top-level package names.

    Requirements to packages not present on the deployment do not add graph
    edges. Reachability is over the declared dependency graph, regardless of
    whether the installed version satisfies the declared range.
    """
    names = set(packages)
    outgoing = {name: set() for name in names}
    incoming = {name: set() for name in names}

    for source, version in packages.items():
        ecosystem = source[0]
        for required, _version_range in _requirements(requires_of, source, version):
            target = (ecosystem, required)
            if target in names:
                outgoing[source].add(target)
                incoming[target].add(source)

    roots = sorted((name for name in names if not incoming[name]), key=lambda n: n[1])
    result = {name: [] for name in names}
    for root in roots:
        pending = [root]
        visited = set()
        while pending:
            node = pending.pop()
            if node in visited:
                continue
            visited.add(node)
            result[node].append(root[1])
            pending.extend(outgoing[node])
    for name in result:
        result[name].sort()
    return result


def allowed(packages, upgrades, requires_of):
    """Whether a simultaneous upgrade set obeys stage-3 dependency rule 3.

    Requirements are checked when their source package is upgraded, or when
    their target package is upgraded. Unchanged, unrelated pre-existing
    dependency problems do not by themselves prohibit a plan.
    """
    if not isinstance(packages, Mapping) or not isinstance(upgrades, Mapping):
        return False
    if any(name not in packages for name in upgrades):
        return False

    final = dict(packages)
    final.update(upgrades)
    changed = set(upgrades)
    for source, version in final.items():
        source_changed = source in changed
        for required, version_range in _requirements(requires_of, source, version):
            target = (source[0], required)
            if not source_changed and target not in changed:
                continue
            target_version = final.get(target)
            if target_version is None or not _contains(target_version, version_range):
                return False
    return True


def _release_key(release):
    """Accept a version key or a stage-3 release tuple whose first item is key."""
    if (isinstance(release, tuple) and len(release) >= 2
            and isinstance(release[1], str)):
        return release[0]
    return release


def _outside(version, ranges):
    return not any(_contains(version, version_range) for version_range in ranges)


def _component(packages, releases, requires_of):
    """Undirected graph component using current and available release edges."""
    names = set(packages)
    graph = {name: set() for name in names}
    for source in names:
        versions = [packages[source]]
        for release in releases.get(source, ()):
            version = _release_key(release)
            if version > packages[source]:
                versions.append(version)
        for version in versions:
            for required, _version_range in _requirements(requires_of, source, version):
                target = (source[0], required)
                if target in names:
                    graph[source].add(target)
                    graph[target].add(source)

    return graph


def closing_sets(packages, target, ranges, releases, requires_of):
    """Return all minimum-size valid sets that close one open exposure.

    Each returned set maps ``(ecosystem, package)`` to its new version key.
    Candidate versions must be released, not-yanked (the caller supplies the
    already-filtered release list), and newer than the running key. Solutions
    are complete within the target's undirected requirement component; all
    tied minimum-cardinality solutions are returned deterministically.
    """
    if target not in packages or _outside(packages[target], ranges):
        return []

    graph = _component(packages, releases, requires_of)
    component = {target}
    pending = [target]
    while pending:
        node = pending.pop()
        for neighbor in graph[node] - component:
            component.add(neighbor)
            pending.append(neighbor)
    ordered = [target, *sorted(component - {target})]

    options = {}
    for name in ordered:
        current = packages[name]
        newer = sorted({_release_key(release) for release in releases.get(name, ())
                        if _release_key(release) > current})
        options[name] = [current, *newer]
    closing_target_versions = {
        version for version in options[target][1:] if _outside(version, ranges)
    }
    if not closing_target_versions:
        return []

    # Existing requirements that become relevant only if their target changes
    # are conditional. For an already-upgraded source, however, each outgoing
    # requirement must have some possible target choice in range.
    def partial_is_possible(assigned):
        for source, source_version in assigned.items():
            source_changed = source_version != packages[source]
            for required, version_range in _requirements(requires_of, source, source_version):
                dependency = (source[0], required)
                dependency_changed = (
                    dependency in assigned and assigned[dependency] != packages[dependency]
                )
                if not source_changed and not dependency_changed:
                    continue
                if dependency not in packages:
                    return False
                if dependency in assigned:
                    if not _contains(assigned[dependency], version_range):
                        return False
                elif source_changed and not any(
                    _contains(candidate, version_range) for candidate in options[dependency]
                ):
                    return False
        return True

    # Iterative deepening bounds the search and returns every solution at the
    # smallest number of changed packages. Partial dependency contradictions
    # are pruned as soon as no remaining choice can repair them.
    for size in range(1, len(ordered) + 1):
        solutions = []
        assigned = {}
        selected = {}

        def search(index, changes_left):
            remaining = len(ordered) - index
            if changes_left < 0 or changes_left > remaining:
                return
            if index == len(ordered):
                if changes_left or selected.get(target) not in closing_target_versions:
                    return
                if allowed(packages, selected, requires_of):
                    solutions.append(dict(selected))
                return

            name = ordered[index]
            for version in options[name]:
                changed = version != packages[name]
                if changed and changes_left == 0:
                    continue
                if name == target and (not changed or version not in closing_target_versions):
                    continue
                assigned[name] = version
                if changed:
                    selected[name] = version
                if partial_is_possible(assigned):
                    search(index + 1, changes_left - int(changed))
                if changed:
                    del selected[name]
                del assigned[name]

        search(0, size)
        if solutions:
            solutions.sort(key=lambda solution: tuple(sorted(solution.items())))
            return solutions
    return []
