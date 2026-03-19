#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SQLite persistence layer for YouTube Downloader v5.0

Replaces JSON file-based persistence (json_load/json_save) with a single
SQLite database at ~/.youtube_downloader.db.

Usage:
    from db import db          # module-level singleton
    db.set_setting('quality', '1080p')
    db.add_download({'url': 'https://...', 'title': 'My Video'})
"""

import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_DB_PATH = Path.home() / ".youtube_downloader.db"


class Database:
    """Thread-safe SQLite persistence for settings, queues, and speaker maps."""

    # ------------------------------------------------------------------ #
    #  Initialisation
    # ------------------------------------------------------------------ #

    def __init__(self, db_path: Optional[str] = None):
        self._db_path = str(db_path) if db_path else str(DEFAULT_DB_PATH)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._create_tables()
        self.migrate_from_json()

    # ------------------------------------------------------------------ #
    #  Schema
    # ------------------------------------------------------------------ #

    def _create_tables(self):
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript("""
                CREATE TABLE IF NOT EXISTS settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT
                );

                CREATE TABLE IF NOT EXISTS download_queue (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    url           TEXT    NOT NULL,
                    title         TEXT,
                    status        TEXT    DEFAULT 'PENDING',
                    progress      REAL    DEFAULT 0,
                    output        TEXT,
                    retry         INTEGER DEFAULT 0,
                    start_time    TEXT,
                    end_time      TEXT,
                    auto_subtitle INTEGER DEFAULT 0,
                    error         TEXT,
                    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS transcribe_queue (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    filepath      TEXT    NOT NULL,
                    status        TEXT    DEFAULT 'PENDING',
                    progress      REAL    DEFAULT 0,
                    outputs       TEXT    DEFAULT '[]',
                    retry         INTEGER DEFAULT 0,
                    start_time    TEXT,
                    end_time      TEXT,
                    speaker_map   TEXT    DEFAULT '{}',
                    error         TEXT,
                    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS speaker_map (
                    speaker_id   TEXT PRIMARY KEY,
                    speaker_name TEXT NOT NULL
                );
            """)
            self._conn.commit()

    # ------------------------------------------------------------------ #
    #  Settings
    # ------------------------------------------------------------------ #

    def get_setting(self, key: str, default: Any = None) -> Any:
        """Return a single setting value (JSON-decoded), or *default*."""
        row = self._conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except (json.JSONDecodeError, TypeError):
            return row["value"]

    def set_setting(self, key: str, value: Any) -> None:
        """Upsert a single setting (JSON-encoded)."""
        encoded = json.dumps(value, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, encoded),
            )
            self._conn.commit()

    def get_all_settings(self) -> Dict[str, Any]:
        """Return every setting as a plain dict."""
        rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        result: Dict[str, Any] = {}
        for row in rows:
            try:
                result[row["key"]] = json.loads(row["value"])
            except (json.JSONDecodeError, TypeError):
                result[row["key"]] = row["value"]
        return result

    def set_all_settings(self, settings_dict: Dict[str, Any]) -> None:
        """Bulk-upsert a dict of settings."""
        with self._lock:
            for key, value in settings_dict.items():
                encoded = json.dumps(value, ensure_ascii=False)
                self._conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, encoded),
                )
            self._conn.commit()

    # ------------------------------------------------------------------ #
    #  Download queue
    # ------------------------------------------------------------------ #

    def add_download(self, dl_item_dict: Dict[str, Any]) -> int:
        """Insert a download row and return its id."""
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO download_queue
                   (url, title, status, progress, output, retry,
                    start_time, end_time, auto_subtitle, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    dl_item_dict.get("url", ""),
                    dl_item_dict.get("title", ""),
                    dl_item_dict.get("status", "PENDING"),
                    dl_item_dict.get("progress", 0),
                    dl_item_dict.get("output", ""),
                    dl_item_dict.get("retry", 0),
                    dl_item_dict.get("start_time"),
                    dl_item_dict.get("end_time"),
                    1 if dl_item_dict.get("auto_subtitle") else 0,
                    dl_item_dict.get("error", ""),
                ),
            )
            self._conn.commit()
            return cur.lastrowid

    def get_downloads(self) -> List[Dict[str, Any]]:
        """Return all download rows as a list of dicts, ordered by id."""
        rows = self._conn.execute(
            "SELECT * FROM download_queue ORDER BY id"
        ).fetchall()
        return [self._row_to_dl_dict(r) for r in rows]

    def update_download(self, row_id: int, **kwargs: Any) -> None:
        """Update one or more columns on a download row."""
        if not kwargs:
            return
        # Normalise auto_subtitle to integer if present
        if "auto_subtitle" in kwargs:
            kwargs["auto_subtitle"] = 1 if kwargs["auto_subtitle"] else 0
        cols = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [row_id]
        with self._lock:
            self._conn.execute(
                f"UPDATE download_queue SET {cols} WHERE id = ?", vals
            )
            self._conn.commit()

    def remove_download(self, row_id: int) -> None:
        """Delete a single download row."""
        with self._lock:
            self._conn.execute(
                "DELETE FROM download_queue WHERE id = ?", (row_id,)
            )
            self._conn.commit()

    def clear_completed_downloads(self) -> int:
        """Delete all COMPLETED / FAILED downloads. Returns count deleted."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM download_queue WHERE status IN ('COMPLETED', 'FAILED')"
            )
            self._conn.commit()
            return cur.rowcount

    @staticmethod
    def _row_to_dl_dict(row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        d["auto_subtitle"] = bool(d.get("auto_subtitle", 0))
        return d

    # ------------------------------------------------------------------ #
    #  Transcribe queue
    # ------------------------------------------------------------------ #

    def add_transcribe(self, tr_item_dict: Dict[str, Any]) -> int:
        """Insert a transcribe row and return its id."""
        outputs = tr_item_dict.get("outputs", [])
        if isinstance(outputs, list):
            outputs = json.dumps(outputs, ensure_ascii=False)
        speaker_map = tr_item_dict.get("speaker_map", {})
        if isinstance(speaker_map, dict):
            speaker_map = json.dumps(speaker_map, ensure_ascii=False)

        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO transcribe_queue
                   (filepath, status, progress, outputs, retry,
                    start_time, end_time, speaker_map, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    tr_item_dict.get("filepath", ""),
                    tr_item_dict.get("status", "PENDING"),
                    tr_item_dict.get("progress", 0),
                    outputs,
                    tr_item_dict.get("retry", 0),
                    tr_item_dict.get("start_time"),
                    tr_item_dict.get("end_time"),
                    speaker_map,
                    tr_item_dict.get("error", ""),
                ),
            )
            self._conn.commit()
            return cur.lastrowid

    def get_transcribes(self) -> List[Dict[str, Any]]:
        """Return all transcribe rows as a list of dicts, ordered by id."""
        rows = self._conn.execute(
            "SELECT * FROM transcribe_queue ORDER BY id"
        ).fetchall()
        return [self._row_to_tr_dict(r) for r in rows]

    def update_transcribe(self, row_id: int, **kwargs: Any) -> None:
        """Update one or more columns on a transcribe row."""
        if not kwargs:
            return
        # Serialise JSON fields if caller passed native Python objects
        if "outputs" in kwargs and isinstance(kwargs["outputs"], list):
            kwargs["outputs"] = json.dumps(kwargs["outputs"], ensure_ascii=False)
        if "speaker_map" in kwargs and isinstance(kwargs["speaker_map"], dict):
            kwargs["speaker_map"] = json.dumps(kwargs["speaker_map"], ensure_ascii=False)

        cols = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [row_id]
        with self._lock:
            self._conn.execute(
                f"UPDATE transcribe_queue SET {cols} WHERE id = ?", vals
            )
            self._conn.commit()

    def remove_transcribe(self, row_id: int) -> None:
        """Delete a single transcribe row."""
        with self._lock:
            self._conn.execute(
                "DELETE FROM transcribe_queue WHERE id = ?", (row_id,)
            )
            self._conn.commit()

    def clear_completed_transcribes(self) -> int:
        """Delete all COMPLETED / FAILED transcribes. Returns count deleted."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM transcribe_queue WHERE status IN ('COMPLETED', 'FAILED')"
            )
            self._conn.commit()
            return cur.rowcount

    @staticmethod
    def _row_to_tr_dict(row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        # Deserialise JSON text columns
        try:
            d["outputs"] = json.loads(d.get("outputs") or "[]")
        except (json.JSONDecodeError, TypeError):
            d["outputs"] = []
        try:
            d["speaker_map"] = json.loads(d.get("speaker_map") or "{}")
        except (json.JSONDecodeError, TypeError):
            d["speaker_map"] = {}
        return d

    # ------------------------------------------------------------------ #
    #  Speaker map
    # ------------------------------------------------------------------ #

    def get_speaker_map(self) -> Dict[str, str]:
        """Return the full speaker_id -> speaker_name mapping."""
        rows = self._conn.execute(
            "SELECT speaker_id, speaker_name FROM speaker_map"
        ).fetchall()
        return {row["speaker_id"]: row["speaker_name"] for row in rows}

    def set_speaker_map(self, speaker_id: str, name: str) -> None:
        """Upsert a single speaker mapping."""
        with self._lock:
            self._conn.execute(
                "INSERT INTO speaker_map (speaker_id, speaker_name) VALUES (?, ?) "
                "ON CONFLICT(speaker_id) DO UPDATE SET speaker_name = excluded.speaker_name",
                (speaker_id, name),
            )
            self._conn.commit()

    def set_all_speakers(self, mapping_dict: Dict[str, str]) -> None:
        """Replace all speaker mappings with the supplied dict."""
        with self._lock:
            self._conn.execute("DELETE FROM speaker_map")
            for sid, sname in mapping_dict.items():
                self._conn.execute(
                    "INSERT INTO speaker_map (speaker_id, speaker_name) VALUES (?, ?)",
                    (sid, sname),
                )
            self._conn.commit()

    # ------------------------------------------------------------------ #
    #  Migration from JSON
    # ------------------------------------------------------------------ #

    def migrate_from_json(self) -> None:
        """One-time import from legacy JSON files into the database.

        Only runs when the corresponding DB table is empty AND the JSON
        file exists on disk.  After a successful import the JSON file is
        left untouched (the user can delete it manually).
        """
        try:
            from config import Config
            from utils import json_load
        except ImportError:
            # Running stand-alone or in a test harness without the rest of
            # the project on sys.path -- skip migration silently.
            return

        # --- settings ---
        self._migrate_settings(Config.CONFIG_FILE, json_load)

        # --- download / transcribe queues ---
        self._migrate_queues(Config.QUEUE_FILE, json_load)

        # --- speaker map ---
        self._migrate_speakers(Config.SPEAKER_MAP_FILE, json_load)

    # -- private helpers --------------------------------------------------

    def _migrate_settings(self, config_path: Path, json_load_fn) -> None:
        count = self._conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0]
        if count > 0:
            return
        data = json_load_fn(config_path, None)
        if data is None:
            return
        if isinstance(data, dict) and data:
            self.set_all_settings(data)

    def _migrate_queues(self, queue_path: Path, json_load_fn) -> None:
        data = json_load_fn(queue_path, None)
        if data is None or not isinstance(data, dict):
            return

        # downloads
        dl_count = self._conn.execute(
            "SELECT COUNT(*) FROM download_queue"
        ).fetchone()[0]
        if dl_count == 0:
            for d in data.get("downloads", []):
                if isinstance(d, dict) and d.get("url"):
                    self.add_download(d)

        # transcribes
        tr_count = self._conn.execute(
            "SELECT COUNT(*) FROM transcribe_queue"
        ).fetchone()[0]
        if tr_count == 0:
            for t in data.get("transcribes", []):
                if isinstance(t, dict) and t.get("filepath"):
                    self.add_transcribe(t)

    def _migrate_speakers(self, speaker_path: Path, json_load_fn) -> None:
        count = self._conn.execute("SELECT COUNT(*) FROM speaker_map").fetchone()[0]
        if count > 0:
            return
        data = json_load_fn(speaker_path, None)
        if data is None:
            return
        if isinstance(data, dict) and data:
            self.set_all_speakers(data)

    # ------------------------------------------------------------------ #
    #  Housekeeping
    # ------------------------------------------------------------------ #

    def close(self) -> None:
        """Close the underlying connection."""
        try:
            self._conn.close()
        except Exception:
            pass

    def __del__(self):
        self.close()


# ---------------------------------------------------------------------- #
#  Module-level singleton
# ---------------------------------------------------------------------- #

db = Database()
