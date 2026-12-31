"""Persistent local SQLite; one writer worker, short API transactions."""
import contextlib
import json
import sqlite3
import time
import unicodedata
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS files(
 id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, folder TEXT NOT NULL, group_key TEXT NOT NULL,
 tags TEXT NOT NULL, hint TEXT NOT NULL, format TEXT NOT NULL, length REAL, bitrate INTEGER,
 size INTEGER, mtime_ns INTEGER, device INTEGER, inode INTEGER, digest TEXT,
 seen_job INTEGER, missing INTEGER NOT NULL DEFAULT 0, error TEXT, scanned REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS files_group ON files(group_key, missing);
CREATE INDEX IF NOT EXISTS files_folder ON files(folder, missing);
CREATE TABLE IF NOT EXISTS albums(
 id INTEGER PRIMARY KEY, group_key TEXT UNIQUE NOT NULL, folder TEXT NOT NULL,
 title TEXT NOT NULL, artist TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
 score INTEGER, reason TEXT, candidates TEXT NOT NULL DEFAULT '[]', selected TEXT,
 version TEXT, updated REAL NOT NULL, deferred INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS albums_state ON albums(state, id);
CREATE TABLE IF NOT EXISTS proposals(
 id INTEGER PRIMARY KEY, album_id INTEGER NOT NULL REFERENCES albums(id),
 file_id INTEGER NOT NULL REFERENCES files(id), version TEXT NOT NULL, source TEXT NOT NULL,
 score INTEGER NOT NULL, old TEXT NOT NULL, new TEXT NOT NULL, digest TEXT NOT NULL,
 mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL, applied INTEGER NOT NULL DEFAULT 0,
 UNIQUE(file_id, version)
);
CREATE INDEX IF NOT EXISTS proposals_album ON proposals(album_id, version, applied);
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
 phase TEXT NOT NULL DEFAULT 'prepare', params TEXT NOT NULL, current TEXT,
 created REAL NOT NULL, started REAL, ended REAL, message TEXT, worker_active INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS job_items(
 id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id), target TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'queued', error TEXT, result TEXT, UNIQUE(job_id,target)
);
CREATE INDEX IF NOT EXISTS items_state ON job_items(job_id,state,id);
CREATE INDEX IF NOT EXISTS items_failed_target ON job_items(job_id,target) WHERE state='failed';
CREATE TABLE IF NOT EXISTS journal(
 id TEXT PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id), file_id INTEGER NOT NULL REFERENCES files(id),
 proposal_id INTEGER REFERENCES proposals(id), path TEXT NOT NULL, state TEXT NOT NULL,
 before_hash TEXT NOT NULL, after_hash TEXT, snapshot TEXT NOT NULL,
 fields TEXT NOT NULL, created REAL NOT NULL, changed REAL, error TEXT
);
CREATE INDEX IF NOT EXISTS journal_file ON journal(file_id,created);
CREATE INDEX IF NOT EXISTS journal_job_proposal ON journal(job_id,proposal_id);
CREATE UNIQUE INDEX IF NOT EXISTS journal_proposal ON journal(proposal_id) WHERE proposal_id IS NOT NULL AND state IN ('prepared','replacing','applied','undoing','undone');
CREATE TABLE IF NOT EXISTS http_cache(key TEXT PRIMARY KEY, payload TEXT NOT NULL, expires REAL NOT NULL);
CREATE INDEX IF NOT EXISTS http_expires ON http_cache(expires);
"""

def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

def loads(value, default=None):
    if value is None:
        return default
    return json.loads(value)

def search_casefold(value):
    # SQLite LIKE/NOCASE cover ASCII only. Normalize and casefold in Python.
    return unicodedata.normalize('NFC', str(value or '').casefold())

def now():
    return time.time()

class DB:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            from .events import SCHEMA as HISTORY_SCHEMA
            c.executescript(HISTORY_SCHEMA)
            # Keep the existing on-disk schema version; additive columns are
            # detected for databases from releases before durable cancellation.
            if not any(row["name"]=="worker_active" for row in c.execute("PRAGMA table_info(jobs)")):
                c.execute("ALTER TABLE jobs ADD COLUMN worker_active INTEGER NOT NULL DEFAULT 0")
            if not any(row["name"]=="result" for row in c.execute("PRAGMA table_info(job_items)")):
                c.execute("ALTER TABLE job_items ADD COLUMN result TEXT")
            if not any(row["name"]=="deferred" for row in c.execute("PRAGMA table_info(albums)")):
                c.execute("ALTER TABLE albums ADD COLUMN deferred INTEGER NOT NULL DEFAULT 0")
            c.execute("PRAGMA user_version=1")

    @contextlib.contextmanager
    def connect(self, immediate=False):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        c.create_function('search_casefold', 1, search_casefold, deterministic=True)
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=15000")
        c.execute("PRAGMA synchronous=FULL")
        try:
            if immediate:
                c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def setting(self, key, default=None):
        with self.connect() as c:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return loads(row[0]) if row else default

    def set_setting(self, key, value):
        with self.connect() as c:
            c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, dumps(value)))

    def one(self, sql, args=()):
        with self.connect() as c:
            row = c.execute(sql,args).fetchone()
            return dict(row) if row else None

    def all(self, sql, args=()):
        with self.connect() as c:
            return [dict(row) for row in c.execute(sql,args)]
