"""Durable storage: an atomic snapshot plus an append-only, fsynced journal (spec §2).

The journal holds one JSON line per accepted state change. A line is written and synced
before its response is sent. A snapshot replaces everything (reset, import); journal lines
carry the generation of the snapshot they follow, so lines of an older generation are ignored.
"""

import json
import os

SNAPSHOT = "snapshot.json"
JOURNAL = "journal.log"


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Journal:
    """The files of one service under `directory`."""

    def __init__(self, directory):
        self.directory = directory
        self.generation = 0
        self._file = None
        os.makedirs(directory, exist_ok=True)

    def load(self):
        """Read the files. Returns (snapshot state or None, journal entries to replay).

        A torn last line (the process died while writing it) is dropped from the file: its
        response was never sent.
        """
        state = None
        path = os.path.join(self.directory, SNAPSHOT)
        if os.path.exists(path):
            with open(path, "rb") as handle:
                saved = json.loads(handle.read())
            self.generation, state = saved["generation"], saved["state"]
        entries = self._read_entries()
        self._file = open(os.path.join(self.directory, JOURNAL), "ab")
        return state, entries

    def _read_entries(self):
        path = os.path.join(self.directory, JOURNAL)
        if not os.path.exists(path):
            return []
        entries, good = [], 0
        with open(path, "rb") as handle:
            for line in handle:
                try:
                    if not line.endswith(b"\n"):
                        raise ValueError("torn line")
                    entry = json.loads(line)
                except ValueError:
                    break
                good += len(line)
                if entry.pop("g") == self.generation:
                    entries.append(entry)
        if good != os.path.getsize(path):
            with open(path, "r+b") as handle:
                handle.truncate(good)
                os.fsync(handle.fileno())
        return entries

    def append(self, entry):
        """Write `entry` and sync it to disk."""
        line = json.dumps({"g": self.generation, **entry}, separators=(",", ":")) + "\n"
        self._file.write(line.encode("ascii"))
        self._file.flush()
        os.fsync(self._file.fileno())

    def close(self):
        """Release the journal file."""
        self._file.close()

    def snapshot(self, state):
        """Replace everything stored with `state`, durably, and start an empty journal."""
        generation = self.generation + 1
        final = os.path.join(self.directory, SNAPSHOT)
        partial = final + ".partial"
        with open(partial, "wb") as handle:
            handle.write(json.dumps({"generation": generation, "state": state},
                                    separators=(",", ":")).encode("ascii"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(partial, final)
        self.generation = generation
        _sync_directory(self.directory)
        self._file.truncate(0)
        self._file.flush()
        os.fsync(self._file.fileno())
