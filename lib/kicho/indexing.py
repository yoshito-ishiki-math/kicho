"""Optional, project-local lexical cache. Never cache path or freshness decisions."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from review_ids import manuscript_tree

LIB = Path(__file__).resolve().parent
DATABASE = Path(".kicho/index.sqlite")
LEXERS = ("tex-active.awk", "tex-events.awk")
APP_ID = 0x4B494348


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def database(root):
    path = root / DATABASE
    if path.parent.is_symlink():
        raise ValueError("refusing symbolic-link index directory")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    for suffix in ("", "-wal", "-shm", "-journal"):
        file = Path(str(path) + suffix)
        if file.is_symlink() or (file.exists() and (not file.is_file() or file.stat().st_nlink != 1)):
            raise ValueError(f"unsafe index path: {file}")
    new = not path.exists() or path.stat().st_size == 0
    conn = sqlite3.connect(path, timeout=5)
    try:
        conn.execute("pragma trusted_schema=off")
        if new:
            conn.execute(f"pragma application_id={APP_ID}")
        if conn.execute("pragma application_id").fetchone()[0] != APP_ID:
            raise ValueError("not a Kicho index")
        with conn:
            conn.execute("create table if not exists cache (kind text, file text, sha text, "
                         "payload blob, primary key(kind,file))")
            conn.execute("create table if not exists snapshots (name text primary key, data text)")
            yield conn
    finally:
        conn.close()


def save_snapshot(conn, name, data):
    conn.execute("insert or replace into snapshots values(?, ?)", (name, json.dumps(data)))


def snapshot(conn, name):
    row = conn.execute("select data from snapshots where name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


class Cache:
    def __init__(self, conn, kind, programs):
        self.conn, self.kind = conn, kind
        self.version = digest(b"".join((LIB / name).read_bytes() for name in programs))
        self.old = {file: sha for file, sha in
                    conn.execute("select file,sha from cache where kind=?", (kind,))}
        self.hits = self.misses = 0

    def get(self, relative, raw, compute):
        key = self.version + digest(raw)
        if self.old.pop(relative, None) == key:
            payload = self.conn.execute("select payload from cache where kind=? and file=? and sha=?",
                                        (self.kind, relative, key)).fetchone()
            if payload:
                self.hits += 1
                return payload[0]
        payload = compute()
        self.conn.execute("insert or replace into cache values(?,?,?,?)",
                          (self.kind, relative, key, payload))
        self.misses += 1
        return payload

    def finish(self):
        if self.old:
            self.conn.executemany("delete from cache where kind=? and file=?",
                                  [(self.kind, path) for path in self.old])
        return dict(reused=self.hits, parsed=self.misses, removed=len(self.old))


def lex(raw):
    for lexer in LEXERS:
        raw = subprocess.run(["awk", "-f", str(LIB / lexer)], input=raw, stdout=subprocess.PIPE,
                             check=True, env=dict(os.environ, LC_ALL="C")).stdout
    return raw


def prepare_events(root, build_dir, conn, destination=None):
    cache = Cache(conn, "events", LEXERS)
    for base, files in manuscript_tree(root, build_dir):
        for name in files:
            path = base / name
            if (path.suffix not in {".tex", ".ltx", ".sty", ".cls"}
                    or path.is_symlink() or not path.is_file()):
                continue
            relative = path.relative_to(root)
            raw = path.read_bytes()
            events = cache.get(str(relative), raw, lambda: lex(raw))
            if destination is not None:
                # Only replay line numbers and tokens with the lexer's wire format.
                if not isinstance(events, bytes) or any(
                        not re.match(rb"^[0-9]+\t[A-Za-z]+\t", line) for line in events.split(b"\n") if line):
                    raise ValueError("invalid cached events")
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(events)
    return cache.finish()


if __name__ == "__main__":
    try:
        with database(Path.cwd()) as db:
            prepare_events(Path.cwd(), sys.argv[1], db, Path(sys.argv[2]))
    except (OSError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as error:
        print(f"Warning: {error}", file=sys.stderr)
        sys.exit(1)
