"""Pure advisory revision replay and validation (Stage 4, X1-X4)."""

from collections.abc import Mapping

from . import domain


def _read(value, name, default=None):
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _error(status, code, message):
    return status, {"code": code, "message": message}


def _fields(body, required, optional=()):
    if not isinstance(body, dict):
        return "expected a JSON object"
    unknown = sorted(set(body) - set(required) - set(optional))
    if unknown:
        return f"unknown field {unknown[0]!r}"
    missing = sorted(set(required) - set(body))
    if missing:
        return f"missing field {missing[0]!r}"
    return None


def _day(value, name="day"):
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        return f"{name} must be an integer of 0 or more"
    return None


def validate_amendment(body, ecosystem="plain"):
    """Return a validation error for an amendment body, or ``None``.

    ``ranges`` use the ecosystem's version ordering, as they do on advisory
    publication. State-dependent checks (unknown/withdrawn advisory and
    ``stale_time``) are deliberately left to the route layer.
    """
    message = _fields(body, ("day",), ("ranges", "severity"))
    if message is not None:
        return _error(422, "validation_failed", message)
    if "ranges" not in body and "severity" not in body:
        return _error(422, "validation_failed",
                      "an amendment needs ranges or severity")
    message = _day(body["day"])
    if message is not None:
        return _error(422, "validation_failed", message)
    if "ranges" in body:
        try:
            domain.parse_ranges(ecosystem, body["ranges"])
        except (TypeError, ValueError) as error:
            return _error(422, "validation_failed", str(error))
    if "severity" in body:
        severity = body["severity"]
        if (not isinstance(severity, int) or isinstance(severity, bool)
                or not 0 <= severity <= 100):
            return _error(422, "validation_failed",
                          "severity must be an integer from 0 to 100")
    return None


def validate_withdrawal(body):
    """Return a validation error for a withdrawal body, or ``None``."""
    message = _fields(body, ("day",))
    if message is None:
        message = _day(body["day"])
    return None if message is None else _error(422, "validation_failed", message)


def validate_flag(body, advisory):
    """Validate an exploit flag and its state-dependent precedence.

    Body shape and `since` bounds are checked first. State errors then follow
    D21: ``withdrawn`` precedes ``already_exploited``, which precedes
    ``before_publication``.
    """
    message = _fields(body, ("day",), ("since",))
    if message is not None:
        return _error(422, "validation_failed", message)
    message = _day(body["day"])
    if message is not None:
        return _error(422, "validation_failed", message)
    since = body.get("since", body["day"])
    message = _day(since, "since")
    if message is not None or since > body["day"]:
        return _error(422, "validation_failed",
                      message or "since must be no later than day")

    withdrawn_day = _read(advisory, "withdrawn_day")
    if withdrawn_day is not None:
        return _error(409, "withdrawn", "the advisory is withdrawn")
    if _read(advisory, "exploited_day") is not None:
        return _error(409, "already_exploited", "that advisory is already exploited")
    published_day = _read(advisory, "published_day")
    if published_day is not None and since < published_day:
        return _error(409, "before_publication",
                      "since is earlier than the advisory publication day")
    return None


def _event_day(event):
    day = _read(event, "day")
    if day is None:
        day = _read(event, "published_day")
    return day


def _event_seq(event):
    seq = _read(event, "seq")
    if seq is None:
        seq = _read(event, "sequence")
    return -1 if seq is None else seq


def _event_kind(event):
    kind = (_read(event, "op") or _read(event, "type")
            or _read(event, "kind") or _read(event, "event"))
    if kind is not None:
        return kind
    for name in ("amendment", "withdrawal", "exploited"):
        if name in event:
            return name
    return "published"


def _event_payload(event):
    for name in ("amendment", "withdrawal", "exploited", "advisory"):
        nested = _read(event, name)
        if isinstance(nested, Mapping):
            return nested
    return event


def _advisory_events(adv_events):
    """Return an optional base record and the event sequence.

    Accepted forms are a single published advisory record, an iterable of
    event records, or ``{"advisory": published_record, "events": [...]}``.
    Event records use ``day`` and ``seq`` (or ``sequence``) and identify their
    operation with ``op``/``type``/``kind``/``event``; payload fields may be
    nested under the operation name.
    """
    if isinstance(adv_events, Mapping):
        base = adv_events.get("advisory")
        events = adv_events.get("events")
        if events is not None:
            return base, list(events)
        if any(name in adv_events for name in ("ranges", "severity", "published_day")):
            return adv_events, [adv_events]
        return None, list(adv_events.values())
    return None, list(adv_events)


def advisory_at(adv_events, moment):
    """Project one advisory's state at ``moment == (day, seq)``.

    A request on the same day is visible when its sequence is no greater than
    the requested sequence. Amendments replace only the fields they carry;
    withdrawals stop coverage from their event moment onward. A late exploit
    event sets ``exploited_day`` to its `since` value when supplied, without
    making the flag visible before its accepted event moment.
    """
    day, seq = moment
    base, events = _advisory_events(adv_events)
    ranges = _read(base, "ranges")
    severity = _read(base, "severity")
    published_day = _read(base, "published_day")
    published_seq = _read(base, "published_seq", _read(base, "seq", -1))
    exploited_day = _read(base, "exploited_day")
    withdrawn_moment = None

    # A standalone published record may also carry initial state. For event
    # streams, applying it as an event keeps same-day sequence semantics exact.
    ordered = sorted(
        (event for event in events if isinstance(event, Mapping)),
        key=lambda event: (_event_day(event) if _event_day(event) is not None else -1,
                           _event_seq(event)),
    )
    for event in ordered:
        event_day = _event_day(event)
        if event_day is None:
            payload = _event_payload(event)
            if ranges is None and _read(payload, "ranges") is not None:
                ranges = _read(payload, "ranges")
            if severity is None and _read(payload, "severity") is not None:
                severity = _read(payload, "severity")
            if published_day is None:
                published_day = _read(payload, "published_day")
            if exploited_day is None:
                exploited_day = _read(payload, "exploited_day")
            continue
        event_moment = (event_day, _event_seq(event))
        if event_moment > moment:
            break
        kind = _event_kind(event)
        payload = _event_payload(event)
        if kind in ("advisory", "published", "publication"):
            if ranges is None:
                ranges = _read(payload, "ranges", ranges)
            if severity is None:
                severity = _read(payload, "severity", severity)
            if published_day is None:
                published_day = _read(payload, "published_day", event_day)
            if exploited_day is None:
                exploited_day = _read(payload, "exploited_day")
            published_seq = _read(event, "seq", published_seq)
        elif kind in ("amendment", "amended", "amend"):
            if _read(payload, "ranges") is not None:
                ranges = _read(payload, "ranges")
            if _read(payload, "severity") is not None:
                severity = _read(payload, "severity")
        elif kind in ("withdrawal", "withdrawn", "withdraw"):
            withdrawn_moment = event_moment
        elif kind in ("exploited", "exploit", "flag"):
            exploited_day = _read(payload, "since", event_day)
            if exploited_day is None:
                exploited_day = event_day

    published_moment = None if published_day is None else (published_day, published_seq)
    covers = (
        (published_moment is None or moment >= published_moment)
        and (withdrawn_moment is None or moment < withdrawn_moment)
    )
    return {
        "ranges": ranges,
        "severity": severity,
        "covers": covers,
        "exploited_day": exploited_day,
    }
