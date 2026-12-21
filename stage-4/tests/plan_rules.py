"""Reusable rule-3 and rule-4 checks for stage-3 plans (spec "Plans", counting slots)."""

from bisect import bisect_left
from collections.abc import Mapping

from exposure import acceptances, deps, revisions, versions

PLAIN = "plain"


def _field(value, name):
    if isinstance(value, Mapping):
        return value[name]
    return getattr(value, name)


def _optional_field(value, name, default=None):
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _acceptance_index(view):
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


def _accepted_on(exposure, day, view, acceptance_index=None):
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


def slots_taken(entries):
    """The slots (ecosystem, package, version key) upgrades take: each plain upgrade one, and
    the upgrades of one other package to one version together one."""
    taken = set()
    for index, (ecosystem, package, key) in enumerate(entries):
        taken.add((index,) if ecosystem == PLAIN else (ecosystem, package, key))
    return len(taken)


def _check_upgrade(index, upgrade, day, view, planned_pairs, violations):
    """Rule-3 checks of one upgrade; returns it as (ecosystem, package, key) when sound."""
    if not isinstance(upgrade, Mapping):
        violations.append(f"R3: upgrade {index} must be an object")
        return None
    fields = [upgrade.get(name) for name in ("deployment_id", "ecosystem", "package", "version")]
    if not all(isinstance(value, str) for value in fields):
        violations.append(f"R3: upgrade {index} needs string deployment_id, ecosystem, "
                          "package and version")
        return None
    deployment_id, ecosystem, package, text = fields
    if ecosystem not in versions.ECOSYSTEMS:
        violations.append(f"R3: upgrade {index} has an unknown ecosystem")
        return None
    pair = (deployment_id, ecosystem, package)
    if pair in planned_pairs:
        violations.append(f"R3: duplicate upgrade for deployment {deployment_id} "
                          f"package {ecosystem} {package}")
    planned_pairs.add(pair)

    deployment = _field(view, "deployments").get(deployment_id)
    if deployment is None:
        violations.append(f"R3: deployment {deployment_id} does not exist")
        return None
    if day % 7 not in deployment["windows"]:
        violations.append(f"R3: deployment {deployment_id} has no window on day {day}")
    if deployment["frozen"]:
        violations.append(f"R3: deployment {deployment_id} is frozen on day {day}")
    running = deployment["packages"].get((ecosystem, package))
    if running is None:
        violations.append(f"R3: deployment {deployment_id} does not run package "
                          f"{ecosystem} {package}")
        return None
    try:
        key = versions.key(ecosystem, text)
    except ValueError:
        violations.append(f"R3: upgrade {index} has an invalid version")
        return None
    released = _field(view, "releases").get((ecosystem, package), [])
    at = bisect_left(released, (key,))
    if at == len(released) or released[at][0] != key:
        violations.append(f"R3: version {text} is not released (or is yanked) for "
                          f"{ecosystem} {package}")
    elif released[at][1] != text:
        violations.append(f"R3: version {text} must be named as released: {released[at][1]}")
    if key <= running:
        violations.append(f"R3: version {text} is not newer than the running version")
    return ecosystem, package, key


def _closing_set_exists(
    day, exposure, view, remaining_slots, planned_by_deployment, used_slots, advisories
):
    """Whether a rule-3-allowed closing set fits on top of the current plan."""
    deployments = _field(view, "deployments")
    advisory = advisories.get(exposure["advisory_id"])
    deployment = deployments.get(exposure["deployment_id"])
    if advisory is None or not advisory.get("covers", True) or deployment is None \
            or deployment["frozen"] \
            or day % 7 not in deployment["windows"]:
        return False
    name = (advisory["ecosystem"], advisory["package"])
    if name not in deployment["packages"]:
        return False
    if name in planned_by_deployment.get(exposure["deployment_id"], {}):
        return False
    releases = _field(view, "releases")
    requires_of = (
        view.get("requires_of", lambda _package, _version: ())
        if isinstance(view, Mapping)
        else getattr(view, "requires_of", lambda _package, _version: ())
    )
    return bool(deps.closing_sets(
        deployment["packages"],
        name,
        advisory["ranges"],
        releases,
        requires_of,
        planned_upgrades=planned_by_deployment.get(exposure["deployment_id"], {}),
        remaining_slots=remaining_slots,
        used_slots=used_slots,
    ))


def check_plan(day, slots, view, upgrades):
    """Return deterministic rule-3 and rule-4 violations for a plan.

    Rule 3: windows, no freeze, a package the deployment runs, a released and not yanked
    version named as released, newer under the ecosystem's order, one upgrade per deployment
    and package, and at most `slots` slots. Rule 4: fewer than `slots` slots only when no
    further allowed upgrade closes an open exposure.
    """
    if not isinstance(upgrades, list):
        return ["R3: upgrades must be a list"]
    violations, planned_pairs, sound = [], set(), []
    acceptance_index = _acceptance_index(view)
    exposure_rows = _field(view, "exposures")
    advisories = _advisories_at(view, day, exposure_rows)
    exposures = [
        exposure for exposure in exposure_rows
        if not _accepted_on(exposure, day, view, acceptance_index)
    ]
    planned_by_deployment = {}
    for index, upgrade in enumerate(upgrades):
        checked = _check_upgrade(index, upgrade, day, view, planned_pairs, violations)
        if checked is not None:
            sound.append(checked)
            deployment_id = upgrade["deployment_id"]
            planned_by_deployment.setdefault(deployment_id, {})[checked[:2]] = checked[2]
    taken = slots_taken(sound)
    if taken > slots:
        violations.append(f"R3: plan takes {taken} slots, exceeding slots {slots}")
    releases = _field(view, "releases")
    requires_of = (
        view.get("requires_of", lambda _package, _version: ())
        if isinstance(view, Mapping)
        else getattr(view, "requires_of", lambda _package, _version: ())
    )
    for deployment_id, planned in sorted(planned_by_deployment.items()):
        deployment = _field(view, "deployments").get(deployment_id)
        if deployment is not None and not deps.allowed(
            deployment["packages"], planned, requires_of, releases
        ):
            violations.append(
                f"R3: dependency requirements do not hold for deployment {deployment_id}"
            )
    if taken < slots and len(sound) == len(upgrades) and not any(
        violation.startswith("R3:") for violation in violations
    ):
        used_slots = {
            entry for entry in sound if entry[0] != PLAIN
        }
        for exposure in exposures:
            if _closing_set_exists(
                day, exposure, view, slots - taken, planned_by_deployment, used_slots,
                advisories,
            ):
                violations.append(
                    "R4: unused plan slots remain while a closing set is available "
                    f"for deployment {exposure['deployment_id']} advisory "
                    f"{exposure['advisory_id']}")
                break
    return violations
