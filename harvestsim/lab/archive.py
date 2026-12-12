"""Transactional experiment archive using SQLite and canonical scenario snapshots."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from .config import Scenario, label
from harvestsim.core import integer


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


class Archive:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        try:
            self._initialize()
        except BaseException:
            self.db.close()
            raise

    def _initialize(self):
        with self.transaction():
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise ValueError(f"Unsupported archive schema {version}")
            if version == 1:
                return
            self.db.execute("""CREATE TABLE scenarios(
                fingerprint TEXT PRIMARY KEY, document TEXT NOT NULL)""")
            self.db.execute("""CREATE TABLE runs(
                id INTEGER PRIMARY KEY, created TEXT NOT NULL, label TEXT NOT NULL,
                fingerprint TEXT NOT NULL REFERENCES scenarios(fingerprint),
                result TEXT NOT NULL)""")
            self.db.execute("CREATE INDEX runs_by_scenario ON runs(fingerprint,id)")
            self.db.execute("""CREATE TABLE tags(
                run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                tag TEXT NOT NULL, PRIMARY KEY(run_id,tag))""")
            self.db.execute("PRAGMA user_version=1")

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()

    def save(self, scenario, report, run_label=None, tags=()):
        fingerprint = scenario.fingerprint()
        if report.get("fingerprint") != fingerprint:
            raise ValueError("Report and scenario fingerprints differ")
        run_label = label(
            scenario.name if run_label is None else run_label, "run label"
        )
        tag_values = sorted({label(tag, "tag") for tag in tags})
        document = encode(scenario.document())
        result = encode(report)
        created = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        with self.transaction():
            self.db.execute(
                "INSERT OR IGNORE INTO scenarios VALUES(?,?)", (fingerprint, document)
            )
            cursor = self.db.execute(
                """INSERT INTO runs(created,label,fingerprint,result)
                VALUES(?,?,?,?)""",
                (created, run_label, fingerprint, result),
            )
            run_id = cursor.lastrowid
            self.db.executemany(
                "INSERT INTO tags VALUES(?,?)", [(run_id, t) for t in tag_values]
            )
        return run_id

    def get(self, run_id):
        integer(run_id, 1)
        row = self.db.execute(
            """SELECT r.*,s.document FROM runs r
            JOIN scenarios s USING(fingerprint) WHERE r.id=?""",
            (run_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown run {run_id}")
        tags = self.db.execute(
            "SELECT tag FROM tags WHERE run_id=? ORDER BY tag", (run_id,)
        )
        return {
            "id": row["id"],
            "created": row["created"],
            "label": row["label"],
            "tags": [r[0] for r in tags],
            "scenario": json.loads(row["document"]),
            "result": json.loads(row["result"]),
        }

    def list(self, *, tag=None, before=None, limit=25):
        integer(limit, 1)
        conditions = []
        params = []
        if before is not None:
            integer(before, 1)
            conditions.append("r.id < ?")
            params.append(before)
        if tag is not None:
            conditions.append("EXISTS(SELECT 1 FROM tags WHERE run_id=r.id AND tag=?)")
            params.append(tag)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        rows = self.db.execute(
            "SELECT id,created,label,fingerprint FROM runs r"
            + where
            + " ORDER BY id DESC LIMIT ?",
            [*params, limit],
        )
        return [dict(row) for row in rows]

    def replay(self, run_id):
        from .experiment import experiment

        record = self.get(run_id)
        scenario = Scenario.from_document(record["scenario"])
        old = record["result"]
        new = experiment(scenario, expanded=old["expanded"], **old["capture"])
        mismatches = [field for field in new if new[field] != old.get(field)]
        return {
            "id": run_id,
            "matched": not mismatches,
            "mismatches": mismatches,
            "fingerprint": new["fingerprint"],
            "totals": new["totals"],
        }
