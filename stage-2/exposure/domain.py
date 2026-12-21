"""Domain rules for exposure versions, ranges, deadlines, and risk weights."""

from .versions import ECOSYSTEMS, key


def parse_version(text):
    """Parse a plain version for legacy callers."""
    return key("plain", text)


def parse_ranges(ecosystem, ranges):
    """Validate API-shaped ranges and return ecosystem-specific key bounds."""
    if not isinstance(ecosystem, str) or ecosystem not in ECOSYSTEMS:
        raise ValueError("unknown ecosystem")
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= 10:
        raise ValueError("ranges must contain 1 to 10 entries")

    parsed = []
    for item in ranges:
        if not isinstance(item, dict) or set(item) != {"introduced", "fixed"}:
            raise ValueError("each range must have introduced and fixed")

        introduced_text = item["introduced"]
        fixed_text = item["fixed"]
        introduced = None if introduced_text is None else key(ecosystem, introduced_text)
        fixed = None if fixed_text is None else key(ecosystem, fixed_text)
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
