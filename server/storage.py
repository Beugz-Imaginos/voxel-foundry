"""SQLite persistence, snapshots and world lifecycle utilities."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import zlib
from pathlib import Path

from server.chunk import Chunk
from server.config import BACKUP_KEEP, CHUNK_DEPTH, CHUNK_HEIGHT, CHUNK_WIDTH


CHUNK_BYTES = CHUNK_WIDTH * CHUNK_DEPTH * CHUNK_HEIGHT
SCHEMA_VERSION = 1


class WorldStorage:
    def __init__(self, db_path: str):
        self.db_path = os.path.abspath(db_path)
        self.data_dir = os.path.dirname(self.db_path)
        self.backup_dir = os.path.join(self.data_dir, "snapshots")
        os.makedirs(self.backup_dir, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            self.db_path,
            timeout=30,
            check_same_thread=False,
        )
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._create_schema()

    def _create_schema(self):
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS world_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    cx INTEGER NOT NULL,
                    cz INTEGER NOT NULL,
                    payload BLOB NOT NULL,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (cx, cz)
                );
                CREATE TABLE IF NOT EXISTS build_jobs (
                    id TEXT PRIMARY KEY,
                    requester_session TEXT NOT NULL,
                    requester_name TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    status TEXT NOT NULL,
                    plan_json TEXT,
                    changes_blob BLOB,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    undo_deadline INTEGER
                );
                """
            )
            self.set_meta("schema_version", SCHEMA_VERSION)

    def get_meta(self, key, default=None):
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM world_meta WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row[0])
        except (TypeError, json.JSONDecodeError):
            return row[0]

    def set_meta(self, key, value):
        encoded = json.dumps(value, ensure_ascii=False)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO world_meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, encoded),
            )

    def initialize_world(self, default_seed):
        seed = self.get_meta("seed")
        if seed is None:
            seed = int(default_seed)
            self.set_meta("seed", seed)
            self.set_meta("created_at", int(time.time()))
            self.set_meta("generation_version", 1)
        return int(seed)

    @staticmethod
    def _encode_chunk(chunk):
        raw = bytes(chunk.blocks) + bytes(chunk.metadata)
        return zlib.compress(raw, level=6)

    @staticmethod
    def _decode_chunk(cx, cz, payload):
        raw = zlib.decompress(payload)
        if len(raw) != CHUNK_BYTES * 2:
            raise ValueError("Corrupt chunk payload")
        return Chunk.from_bytes(cx, cz, raw[:CHUNK_BYTES], raw[CHUNK_BYTES:])

    def load_chunk(self, cx, cz):
        with self._lock:
            row = self._conn.execute(
                "SELECT payload FROM chunks WHERE cx = ? AND cz = ?", (cx, cz)
            ).fetchone()
        return None if row is None else self._decode_chunk(cx, cz, row[0])

    def save_chunks(self, chunks):
        rows = [
            (chunk.cx, chunk.cz, self._encode_chunk(chunk), int(time.time()))
            for chunk in chunks
        ]
        if not rows:
            return 0
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT INTO chunks(cx, cz, payload, updated_at) VALUES(?, ?, ?, ?) "
                "ON CONFLICT(cx, cz) DO UPDATE SET "
                "payload = excluded.payload, updated_at = excluded.updated_at",
                rows,
            )
        return len(rows)

    def stats(self):
        with self._lock:
            chunk_count = self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            job_count = self._conn.execute("SELECT COUNT(*) FROM build_jobs").fetchone()[0]
        return {
            "seed": self.get_meta("seed"),
            "chunks": chunk_count,
            "build_jobs": job_count,
            "database_bytes": os.path.getsize(self.db_path) if os.path.exists(self.db_path) else 0,
        }

    def save_build_job(self, record):
        """Insert or update an audit record for an AI construction job."""
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO build_jobs(
                    id, requester_session, requester_name, prompt, status,
                    plan_json, changes_blob, created_at, updated_at, undo_deadline
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    requester_name=excluded.requester_name,
                    prompt=excluded.prompt,
                    status=excluded.status,
                    plan_json=excluded.plan_json,
                    changes_blob=excluded.changes_blob,
                    updated_at=excluded.updated_at,
                    undo_deadline=excluded.undo_deadline
                """,
                (
                    record["id"], record["requester_session"], record["requester_name"],
                    record["prompt"], record["status"], record.get("plan_json"),
                    record.get("changes_blob"), record["created_at"], record["updated_at"],
                    record.get("undo_deadline"),
                ),
            )

    def load_undoable_build_jobs(self, now=None):
        """Return completed AI jobs whose undo window is still open."""
        cutoff = int(now or time.time())
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, requester_session, requester_name, prompt, plan_json, "
                "changes_blob, created_at, undo_deadline FROM build_jobs "
                "WHERE status = 'completed' AND undo_deadline > ? AND changes_blob IS NOT NULL",
                (cutoff,),
            ).fetchall()
        return [
            {
                "id": row[0], "requester_session": row[1], "requester_name": row[2],
                "prompt": row[3], "plan_json": row[4], "changes_blob": row[5],
                "created_at": row[6], "undo_deadline": row[7],
            }
            for row in rows
        ]

    def snapshot(self, label=None):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        safe_label = "" if not label else "-" + "".join(
            c for c in str(label).lower() if c.isalnum() or c in "-_"
        )[:32]
        target = os.path.join(self.backup_dir, f"world-{stamp}{safe_label}.sqlite3")
        with self._lock:
            dest = sqlite3.connect(target)
            try:
                self._conn.backup(dest)
            finally:
                dest.close()
        self._prune_snapshots()
        return target

    def _prune_snapshots(self):
        paths = sorted(Path(self.backup_dir).glob("world-*.sqlite3"), reverse=True)
        for path in paths[BACKUP_KEEP:]:
            path.unlink(missing_ok=True)

    def close(self):
        with self._lock:
            self._conn.close()


def reset_database(db_path, seed):
    """Archive the current database and create a fresh world database."""
    storage = WorldStorage(db_path)
    snapshot = storage.snapshot("before-reset")
    storage.close()
    for suffix in ("", "-wal", "-shm"):
        path = db_path + suffix
        if os.path.exists(path):
            os.remove(path)
    fresh = WorldStorage(db_path)
    fresh.set_meta("seed", int(seed))
    fresh.set_meta("created_at", int(time.time()))
    fresh.set_meta("generation_version", 1)
    fresh.close()
    return snapshot
