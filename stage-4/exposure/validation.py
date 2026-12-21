"""Request validation: strict JSON parsing and one parser per request body (spec §3, §4, §12).

Every parser returns a plain normalized dict or raises `Invalid`. Nothing here reads state.
"""

import json
import re

from . import domain, revisions, versions

PACKAGE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
IDENT = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
MAX_KEY_LENGTH = 200
MAX_SLOTS = 1000
ROLES = ("feed", "scanner")
ECOSYSTEMS = versions.ECOSYSTEMS
PLAIN = "plain"


class Invalid(Exception):
    """A request the spec calls `422 validation_failed`."""


def is_int(value):
    """An integer that is not a boolean."""
    return isinstance(value, int) and not isinstance(value, bool)


def _reject_constant(name):
    raise ValueError(f"constant {name} is not JSON")


def _no_duplicates(pairs):
    found = {}
    for name, value in pairs:
        if name in found:
            raise ValueError(f"duplicate field {name}")
        found[name] = value
    return found


def parse_json(raw):
    """The JSON value in the request body bytes."""
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates,
                          parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise Invalid("the body is not valid JSON") from None


def idempotency_key(value):
    """The `Idempotency-Key` header value, checked (spec §12)."""
    if value is None or not 1 <= len(value) <= MAX_KEY_LENGTH:
        raise Invalid("Idempotency-Key must be 1 to 200 characters")
    return value


def _fields(value, required, optional=()):
    if not isinstance(value, dict):
        raise Invalid("expected a JSON object")
    unknown = sorted(set(value) - set(required) - set(optional))
    if unknown:
        raise Invalid(f"unknown field {unknown[0]!r}")
    missing = [name for name in required if name not in value]
    if missing:
        raise Invalid(f"missing field {missing[0]!r}")
    return value


def _day(value):
    if not is_int(value) or value < 0:
        raise Invalid("day must be an integer of 0 or more")
    return value


def _ranged(value, name, low, high):
    if not is_int(value) or not low <= value <= high:
        raise Invalid(f"{name} must be an integer from {low} to {high}")
    return value


def _text(value, name):
    if not isinstance(value, str) or not value:
        raise Invalid(f"{name} must be a non-empty string")
    return value


def package_name(value):
    """A package name (spec §3)."""
    if not isinstance(value, str) or not PACKAGE.fullmatch(value):
        raise Invalid("package is not a package name")
    return value


def ident(value, name):
    """A team, deployment or advisory id (spec §3)."""
    if not isinstance(value, str) or not IDENT.fullmatch(value):
        raise Invalid(f"{name} is not an id")
    return value


def ecosystem_name(value):
    """An ecosystem name (stage 2)."""
    if not isinstance(value, str) or value not in ECOSYSTEMS:
        raise Invalid("ecosystem must be one of " + ", ".join(ECOSYSTEMS))
    return value


def _ecosystem(body):
    """The ecosystem of a body: `plain` when it names none."""
    return ecosystem_name(body["ecosystem"]) if "ecosystem" in body else PLAIN


def version(ecosystem, value):
    """A version text of `ecosystem`, unchanged."""
    try:
        versions.key(ecosystem, value)
    except (ValueError, TypeError):
        raise Invalid("not a version") from None
    return value


def _optional_version(ecosystem, value):
    return None if value is None else version(ecosystem, value)


def criticality(value):
    """A criticality (spec §4)."""
    return _ranged(value, "criticality", 1, 5)


def windows(value):
    """A deployment's windows (spec §4)."""
    if not isinstance(value, list) or not value or len(value) > 7:
        raise Invalid("windows must be a non-empty list of distinct days of the week")
    for one in value:
        _ranged(one, "windows", 0, 6)
    if len(set(value)) != len(value):
        raise Invalid("windows must be distinct")
    return list(value)


MAX_REQUIRES = 10


def _requirement(ecosystem, package, one):
    """One requirement of a release: {"package", "range": {"introduced", "fixed"}}."""
    _fields(one, ("package", "range"))
    name = package_name(one["package"])
    if name == package:
        raise Invalid("a release cannot require its own package")
    bounds = _range(ecosystem, one["range"])
    try:
        domain.parse_ranges(ecosystem, [bounds])
    except ValueError as error:
        raise Invalid(str(error)) from None
    return {"package": name, "range": bounds}


def _requires(ecosystem, package, listed):
    if not isinstance(listed, list) or len(listed) > MAX_REQUIRES:
        raise Invalid(f"requires must be a list of at most {MAX_REQUIRES} requirements")
    found = [_requirement(ecosystem, package, one) for one in listed]
    names = [one["package"] for one in found]
    if len(set(names)) != len(names):
        raise Invalid("a package is required more than once")
    return found


def parse_release(body):
    """POST /releases."""
    _fields(body, ("package", "version", "day"), ("ecosystem", "requires"))
    ecosystem = _ecosystem(body)
    package = package_name(body["package"])
    return {"ecosystem": ecosystem, "package": package,
            "version": version(ecosystem, body["version"]), "day": _day(body["day"]),
            "requires": _requires(ecosystem, package, body.get("requires", []))}


def parse_yank(body):
    """POST /yanks."""
    _fields(body, ("package", "version", "day"), ("ecosystem",))
    ecosystem = _ecosystem(body)
    return {"ecosystem": ecosystem, "package": package_name(body["package"]),
            "version": version(ecosystem, body["version"]), "day": _day(body["day"])}


def _range(ecosystem, one):
    _fields(one, ("introduced", "fixed"))
    return {"introduced": _optional_version(ecosystem, one["introduced"]),
            "fixed": _optional_version(ecosystem, one["fixed"])}


def parse_advisory(body):
    """POST /advisories."""
    _fields(body, ("advisory_id", "package", "ranges", "severity", "likelihood", "day"),
            ("ecosystem",))
    ecosystem = _ecosystem(body)
    ranges = body["ranges"]
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= 10:
        raise Invalid("ranges must hold 1 to 10 ranges")
    ranges = [_range(ecosystem, one) for one in ranges]
    try:
        domain.parse_ranges(ecosystem, ranges)
    except ValueError as error:
        raise Invalid(str(error)) from None
    return {"advisory_id": ident(body["advisory_id"], "advisory_id"),
            "ecosystem": ecosystem, "package": package_name(body["package"]), "ranges": ranges,
            "severity": _ranged(body["severity"], "severity", 0, 100),
            "likelihood": _ranged(body["likelihood"], "likelihood", 0, 1000),
            "day": _day(body["day"])}


def _checked(error):
    """Raise `Invalid` for the (status, error) of a `revisions` or `acceptances` validator."""
    if error is not None:
        raise Invalid(error[1]["message"])


def parse_exploited(body):
    """POST /advisories/{id}/exploited: `day`, and optionally `since` (0 up to `day`)."""
    _checked(revisions.validate_flag(body, {}))
    return {"day": body["day"], **({"since": body["since"]} if "since" in body else {})}


def parse_amendment(body, advisory):
    """POST /advisories/{id}/amendments: `day` and at least one of `ranges` and `severity`."""
    _checked(revisions.validate_amendment(body, advisory["ecosystem"]))
    found = {"day": body["day"]}
    if "ranges" in body:
        found["ranges"] = [_range(advisory["ecosystem"], one) for one in body["ranges"]]
    if "severity" in body:
        found["severity"] = body["severity"]
    return found


def parse_withdrawal(body):
    """POST /advisories/{id}/withdrawal: `day` only."""
    _checked(revisions.validate_withdrawal(body))
    return {"day": body["day"]}


def parse_acceptance(body):
    """POST /acceptances: a deployment, an advisory, `until` (at least `day`) and `day`."""
    _fields(body, ("deployment_id", "advisory_id", "until", "day"))
    day, until = _day(body["day"]), _day(body["until"])
    if until < day:
        raise Invalid("until must be at least day")
    return {"deployment_id": ident(body["deployment_id"], "deployment_id"),
            "advisory_id": ident(body["advisory_id"], "advisory_id"), "until": until, "day": day}


def parse_scan(body):
    """POST /deployments/{id}/scans."""
    _fields(body, ("day", "packages"))
    listed = body["packages"]
    if not isinstance(listed, list):
        raise Invalid("packages must be a list")
    packages = {}
    for one in listed:
        _fields(one, ("package", "version"), ("ecosystem",))
        ecosystem = _ecosystem(one)
        name = (ecosystem, package_name(one["package"]))
        if name in packages:
            raise Invalid(f"package {name[1]!r} is listed twice in {ecosystem}")
        packages[name] = version(ecosystem, one["version"])
    return {"day": _day(body["day"]), "packages": packages}


def parse_change(body):
    """POST /deployments/{id}/changes."""
    _fields(body, ("day",), ("criticality", "windows"))
    if "criticality" not in body and "windows" not in body:
        raise Invalid("a change needs criticality or windows")
    parsed = {"day": _day(body["day"])}
    if "criticality" in body:
        parsed["criticality"] = criticality(body["criticality"])
    if "windows" in body:
        parsed["windows"] = windows(body["windows"])
    return parsed


def parse_freeze(body):
    """POST /freezes."""
    _fields(body, ("deployment_id", "from", "until", "day"))
    day = _day(body["day"])
    first = _ranged(body["from"], "from", day, 2 ** 62)
    return {"deployment_id": ident(body["deployment_id"], "deployment_id"), "from": first,
            "until": _ranged(body["until"], "until", first, 2 ** 62), "day": day}


def parse_token(body):
    """POST /tokens."""
    _fields(body, ("token", "day"), ("role", "team_id"))
    if ("role" in body) == ("team_id" in body):
        raise Invalid("name exactly one of role and team_id")
    parsed = {"token": _text(body["token"], "token"), "day": _day(body["day"])}
    if "role" in body:
        if body["role"] not in ROLES:
            raise Invalid("role must be feed or scanner")
        parsed["role"] = body["role"]
    else:
        parsed["team_id"] = ident(body["team_id"], "team_id")
    return parsed


def parse_plan(body):
    """POST /plans."""
    _fields(body, ("day", "slots"))
    return {"day": _day(body["day"]), "slots": _ranged(body["slots"], "slots", 0, MAX_SLOTS)}


def parse_reset(body):
    """POST /_test/reset."""
    _fields(body, ("teams", "deployments", "feed_token", "scanner_token", "ops_token"))
    if not isinstance(body["teams"], list) or not isinstance(body["deployments"], list):
        raise Invalid("teams and deployments must be lists")
    teams = []
    for one in body["teams"]:
        _fields(one, ("team_id", "token"))
        teams.append({"team_id": ident(one["team_id"], "team_id"),
                      "token": _text(one["token"], "token")})
    team_ids = {t["team_id"] for t in teams}
    deployments = []
    for one in body["deployments"]:
        _fields(one, ("deployment_id", "team_id", "criticality", "windows"))
        team_id = ident(one["team_id"], "team_id")
        if team_id not in team_ids:
            raise Invalid("a deployment names a team that is not listed")
        deployments.append({"deployment_id": ident(one["deployment_id"], "deployment_id"),
                            "team_id": team_id,
                            "criticality": criticality(one["criticality"]),
                            "windows": windows(one["windows"])})
    tokens = [t["token"] for t in teams] + [
        _text(body[name], name) for name in ("feed_token", "scanner_token", "ops_token")]
    if len(team_ids) != len(teams) or len({d["deployment_id"] for d in deployments}) \
            != len(deployments) or len(set(tokens)) != len(tokens):
        raise Invalid("ids and tokens must be unique")
    return {"teams": teams, "deployments": deployments, "feed_token": body["feed_token"],
            "scanner_token": body["scanner_token"], "ops_token": body["ops_token"]}


def _query_day(query, name):
    values = query.get(name, [])
    if len(values) > 1:
        raise Invalid(f"{name} is given more than once")
    if not values:
        return None
    if not re.fullmatch(r"[0-9]{1,18}", values[0]):
        raise Invalid(f"{name} must be a day: a whole number of 0 or more")
    return int(values[0])


def parse_as_of(query):
    """The `as_of` query value: a day (a whole number), or None when absent."""
    return _query_day(query, "as_of")


def parse_known(query):
    """The `known` query value: a day (a whole number), or None when absent."""
    return _query_day(query, "known")


def parse_exposure_query(query):
    """The query of GET /exposures: `query` maps a name to its list of values.

    Returns (deployment_id or None, ecosystem or None, limit,
    (deployment_id, advisory_id) or None, as_of or None, known or None).
    """
    for name in ("deployment_id", "limit", "after", "ecosystem"):
        if len(query.get(name, ())) > 1:
            raise Invalid(f"{name} is given more than once")
    limit = query.get("limit", ["100"])[0]
    if not re.fullmatch(r"[0-9]{1,6}", limit) or not 1 <= int(limit) <= 500:
        raise Invalid("limit must be an integer from 1 to 500")
    after = query.get("after", [None])[0]
    if after is not None:
        parts = after.split("/")
        if len(parts) != 2 or not all(IDENT.fullmatch(p) for p in parts):
            raise Invalid("after must be <deployment_id>/<advisory_id>")
        after = (parts[0], parts[1])
    as_of = parse_as_of(query)
    known = parse_known(query)
    dep_id = query.get("deployment_id", [None])[0]
    if dep_id is not None and not IDENT.fullmatch(dep_id):
        raise Invalid("deployment_id is not an id")
    ecosystem = query.get("ecosystem", [None])[0]
    if ecosystem is not None:
        ecosystem_name(ecosystem)
    return dep_id, ecosystem, int(limit), after, as_of, known
