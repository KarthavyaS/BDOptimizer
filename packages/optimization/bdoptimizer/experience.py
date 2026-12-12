"""Local opt-in schedule cache and policy statistics. No serialized executable objects."""

import sqlite3
from contextlib import closing
from pathlib import Path


def recall(path: Path, key: str, family: str):
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS incumbent (key TEXT PRIMARY KEY,cost INTEGER,plan TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS performance (family TEXT,policy TEXT,trials INTEGER,loss REAL,PRIMARY KEY(family,policy))"
        )
        cached = db.execute("SELECT plan FROM incumbent WHERE key=?", (key,)).fetchone()
        order = [
            r[0]
            for r in db.execute(
                "SELECT policy FROM performance WHERE family=? ORDER BY loss/trials,policy",
                (family,),
            )
        ]
        return cached[0] if cached else None, order


def record(
    path: Path,
    key: str,
    family: str,
    cost: int,
    plan: str,
    scores: dict[str, int],
    invalid: str | None,
):
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        if invalid:
            db.execute("DELETE FROM incumbent WHERE key=? AND plan=?", (key, invalid))
        db.execute(
            """INSERT INTO incumbent VALUES(?,?,?) ON CONFLICT(key) DO UPDATE
            SET cost=excluded.cost,plan=excluded.plan WHERE excluded.cost<=incumbent.cost""",
            (key, cost, plan),
        )
        for policy, value in scores.items():
            db.execute(
                """INSERT INTO performance VALUES(?,?,1,?) ON CONFLICT(family,policy) DO UPDATE
             SET trials=trials+1,loss=loss+excluded.loss""",
                (family, policy, (value - cost) / max(1, value)),
            )
