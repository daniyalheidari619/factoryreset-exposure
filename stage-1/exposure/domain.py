"""Domain rules for exposure versions, ranges, deadlines, and risk weights."""

import re


_VERSION_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\Z")


def parse_version(text):
    """Parse a spec-compliant version into a numeric tuple."""
    if not isinstance(text, str):
        raise ValueError("version must be text")
    match = _VERSION_RE.fullmatch(text)
    if match is None:
        raise ValueError("invalid version")
    return tuple(int(part) for part in match.groups())


def parse_ranges(ranges):
    """Validate API-shaped ranges and return (introduced, fixed) tuples."""
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= 10:
        raise ValueError("ranges must contain 1 to 10 entries")

    parsed = []
    for item in ranges:
        if not isinstance(item, dict) or set(item) != {"introduced", "fixed"}:
            raise ValueError("each range must have introduced and fixed")

        introduced_text = item["introduced"]
        fixed_text = item["fixed"]
        introduced = None if introduced_text is None else parse_version(introduced_text)
        fixed = None if fixed_text is None else parse_version(fixed_text)
        if introduced is not None and fixed is not None and introduced >= fixed:
            raise ValueError("introduced must be older than fixed")
        parsed.append((introduced, fixed))
    return parsed


def inside(version, ranges):
    """Return whether a numeric version is in any [introduced, fixed) range."""
    return any(
        (introduced is None or version >= introduced)
        and (fixed is None or version < fixed)
        for introduced, fixed in ranges
    )


def fix_by(opened_day, severity):
    """Return the immutable fix-by day set when an exposure opens."""
    if severity >= 90:
        delay = 7
    elif severity >= 70:
        delay = 30
    elif severity >= 40:
        delay = 90
    else:
        delay = 180
    return opened_day + delay


def weight(criticality, severity, exploited_day, fix_by_day, day):
    """Compute an exposure's exact risk weight on a day."""
    result = criticality * severity
    if exploited_day is not None and exploited_day <= day:
        result *= 10
    if day > fix_by_day:
        result *= 5
    return result
