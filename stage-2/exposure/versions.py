"""Version parsing and ordering for the stage-2 package ecosystems."""

import re


ECOSYSTEMS = ("crane", "heron", "plain", "wren")

_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_PLAIN_RE = re.compile(rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER})\Z")
_WREN_CORE = rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}"
_WREN_IDENTIFIERS = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
_WREN_RE = re.compile(
    rf"(?P<core>{_WREN_CORE})"
    rf"(?:-(?P<prerelease>{_WREN_IDENTIFIERS}))?"
    rf"(?:\+(?P<build>{_WREN_IDENTIFIERS}))?\Z"
)
_HERON_RE = re.compile(
    r"(?:(?P<epoch>[0-9]+)!)?"
    r"(?P<release>[0-9]+(?:\.[0-9]+){0,4})"
    r"(?:(?P<alpha>a|b|rc)(?P<alpha_num>[0-9]+)"
    r"|\.(?P<postdev>post|dev)(?P<postdev_num>[0-9]+))?\Z"
)
_CRANE_PART_RE = re.compile(r"[0-9A-Za-z.+~]+\Z")
_DIGITS_RE = re.compile(r"[0-9]+\Z")


def _check_text(text):
    if not isinstance(text, str) or not text or len(text) > 64:
        raise ValueError("version must be non-empty text of at most 64 characters")


def _strict_number(text):
    if _DIGITS_RE.fullmatch(text) is None or len(text) > 9:
        raise ValueError("invalid number")
    if len(text) > 1 and text[0] == "0":
        raise ValueError("number has a leading zero")
    return int(text)


def _plain_key(text):
    match = _PLAIN_RE.fullmatch(text)
    if match is None:
        raise ValueError("invalid plain version")
    return tuple(int(part) for part in match.groups())


def _wren_key(text):
    match = _WREN_RE.fullmatch(text)
    if match is None:
        raise ValueError("invalid wren version")
    core = _plain_key(match.group("core"))
    prerelease = match.group("prerelease")
    if prerelease is None:
        return core, 1, ()

    identifiers = []
    for identifier in prerelease.split("."):
        if identifier.isascii() and identifier.isdigit():
            identifiers.append((1, _strict_number(identifier)))
        else:
            identifiers.append((0, identifier))
    return core, 0, tuple(identifiers)


def _heron_key(text):
    match = _HERON_RE.fullmatch(text)
    if match is None:
        raise ValueError("invalid heron version")
    epoch = _strict_number(match.group("epoch") or "0")
    release = [_strict_number(part) for part in match.group("release").split(".")]
    while len(release) > 1 and release[-1] == 0:
        release.pop()

    alpha = match.group("alpha")
    postdev = match.group("postdev")
    if postdev is not None:
        suffix_rank = {"dev": 0, "post": 5}[postdev]
        suffix_number = _strict_number(match.group("postdev_num"))
    elif alpha is not None:
        suffix_rank = {"a": 1, "b": 2, "rc": 3}[alpha]
        suffix_number = _strict_number(match.group("alpha_num"))
    else:
        suffix_rank = 4
        suffix_number = 0
    return epoch, tuple(release), suffix_rank, suffix_number


def _crane_part_key(part):
    """Encode the specified alternating non-digit and numeric runs as tuple keys."""
    encoded = []
    position = 0
    while position < len(part):
        non_digit_start = position
        while position < len(part) and not part[position].isdigit():
            position += 1
        non_digits = part[non_digit_start:position]
        order = []
        for character in non_digits:
            if character == "~":
                order.append(0)
            elif character == ".":
                order.append(1000)
            elif character == "+":
                order.append(1001)
            else:
                order.append(ord(character) + 2)
        # The end of a non-digit run sorts after '~' but before letters.
        order.append(1)

        digit_start = position
        while position < len(part) and part[position].isdigit():
            position += 1
        digits = part[digit_start:position].lstrip("0") or "0"
        encoded.append((tuple(order), (len(digits), digits)))

    # Compare a finished part against any remaining non-digit run using the
    # specified end-of-run order, rather than Python's shorter-tuple ordering.
    encoded.append(((1,), (1, "0")))
    return tuple(encoded)


def _crane_key(text):
    if text.count(":") > 1:
        raise ValueError("invalid crane epoch")
    if ":" in text:
        epoch_text, remainder = text.split(":", 1)
        epoch = _strict_number(epoch_text)
    else:
        epoch, remainder = 0, text

    if remainder.count("-") > 1:
        raise ValueError("invalid crane revision")
    if "-" in remainder:
        upstream, revision = remainder.split("-", 1)
    else:
        upstream, revision = remainder, "0"
    if not upstream or not upstream[0].isascii() or not upstream[0].isdigit():
        raise ValueError("crane upstream must start with a digit")
    for part in (upstream, revision):
        if _CRANE_PART_RE.fullmatch(part) is None:
            raise ValueError("invalid crane part")
        if any(len(run) > 9 for run in re.findall(r"[0-9]+", part)):
            raise ValueError("crane digit run is longer than 9 digits")
    return epoch, _crane_part_key(upstream), _crane_part_key(revision)


def key(ecosystem, text):
    """Return a comparable key for a version in ``ecosystem``.

    Values are comparable within an ecosystem. Invalid ecosystems, malformed
    versions, and text longer than 64 characters raise ``ValueError``.
    """
    _check_text(text)
    if ecosystem == "plain":
        return _plain_key(text)
    if ecosystem == "wren":
        return _wren_key(text)
    if ecosystem == "heron":
        return _heron_key(text)
    if ecosystem == "crane":
        return _crane_key(text)
    raise ValueError("unknown ecosystem")
