"""Pure acceptance coverage and request validation (Stage 4, X10-X11).

``validate`` consumes a read-only store view. A store view may be a mapping or an
object with attributes; it exposes ``deployments`` (deployment id to record) and
the currently open exposures either as ``open_exposures`` or as
``exposures[deployment_id][advisory_id]``. Each acceptance record has ``from``
and ``until`` days.
"""

import re
from collections.abc import Mapping


_IDENT = re.compile(r"[A-Za-z0-9_.:-]{1,64}\Z")


def _error(status, code, message):
    return status, {"code": code, "message": message}


def _field(value, name, default=None):
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _is_day(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def accepted_until(acceptances_for_pair, day):
    """Return the largest covering ``until`` day, or ``None``.

    An acceptance covers ``day`` inclusively when ``from <= day <= until``.
    ``acceptances_for_pair`` is an iterable of mappings or objects with ``from``
    and ``until`` fields.
    """
    if not isinstance(day, int) or isinstance(day, bool) or day < 0:
        return None
    result = None
    for acceptance in acceptances_for_pair:
        start = _field(acceptance, "from")
        end = _field(acceptance, "until")
        if (isinstance(start, int) and not isinstance(start, bool)
                and isinstance(end, int) and not isinstance(end, bool)
                and start <= day <= end):
            result = end if result is None else max(result, end)
    return result


def _body_error(body):
    if not isinstance(body, dict):
        return "expected a JSON object"
    required = {"deployment_id", "advisory_id", "until", "day"}
    unknown = sorted(set(body) - required)
    if unknown:
        return f"unknown field {unknown[0]!r}"
    missing = sorted(required - set(body))
    if missing:
        return f"missing field {missing[0]!r}"
    for name in ("deployment_id", "advisory_id"):
        value = body[name]
        if not isinstance(value, str) or _IDENT.fullmatch(value) is None:
            return f"{name} is not an id"
    if not _is_day(body["day"]):
        return "day must be an integer of 0 or more"
    if not _is_day(body["until"]):
        return "until must be an integer of 0 or more"
    if body["until"] < body["day"]:
        return "until must be at least day"
    return None


def _deployment_for(store_view, deployment_id):
    deployments = _field(store_view, "deployments", {})
    if isinstance(deployments, Mapping):
        return deployments.get(deployment_id)
    for deployment in deployments:
        if _field(deployment, "deployment_id") == deployment_id:
            return deployment
    return None


def _has_open_exposure(store_view, deployment_id, advisory_id):
    """Check a current open-pair view without depending on the Store class."""
    def is_open(exposure):
        return (
            exposure is not None
            and _field(exposure, "open", True) is not False
            and _field(exposure, "closed_day") is None
            and _field(exposure, "closed") is not True
        )

    listed = _field(store_view, "open_exposures")
    if listed is not None:
        if isinstance(listed, Mapping):
            if (deployment_id, advisory_id) in listed:
                return is_open(listed[(deployment_id, advisory_id)])
            nested = listed.get(deployment_id)
            if isinstance(nested, Mapping):
                return advisory_id in nested and is_open(nested[advisory_id])
            return False
        return any(
            _field(row, "deployment_id") == deployment_id
            and _field(row, "advisory_id") == advisory_id
            and is_open(row)
            for row in listed
        )

    exposures = _field(store_view, "exposures", {})
    if isinstance(exposures, Mapping):
        if (deployment_id, advisory_id) in exposures:
            return is_open(exposures[(deployment_id, advisory_id)])
        nested = exposures.get(deployment_id)
        if isinstance(nested, Mapping):
            return advisory_id in nested and is_open(nested[advisory_id])
        return False
    return any(
        _field(row, "deployment_id") == deployment_id
        and _field(row, "advisory_id") == advisory_id
        and is_open(row)
        for row in exposures
    )


def validate(body, caller, store_view):
    """Return ``(status, error)`` for an invalid acceptance, else ``None``.

    Body validation precedes deployment lookup. A team may accept only its own
    deployment; ops may accept any known deployment. Advisory lookup is
    deliberately not a 404: an absent advisory has no open exposure and is
    reported as ``not_exposed``. The caller supplies the current store view,
    which must represent exposures at the highest accepted day (D22).
    """
    message = _body_error(body)
    if message is not None:
        return _error(422, "validation_failed", message)

    deployment = _deployment_for(store_view, body["deployment_id"])
    team_id = caller[5:] if isinstance(caller, str) and caller.startswith("team:") else None
    if deployment is None or (
        team_id is not None and _field(deployment, "team_id") != team_id
    ):
        return _error(404, "not_found", "no such deployment")

    if not _has_open_exposure(
        store_view, body["deployment_id"], body["advisory_id"]
    ):
        return _error(409, "not_exposed", "the deployment has no open exposure to that advisory")
    return None
