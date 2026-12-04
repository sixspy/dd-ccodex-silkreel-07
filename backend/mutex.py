"""缫丝写口互斥。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from backend import store


def acquire(conn, lock_name: str, actor: str, ttl_seconds: int = 120) -> dict:
    now = datetime.now(timezone.utc)
    held = store.fetchone(conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (lock_name,))
    if held and held["holder"] != actor:
        exp = held.get("expires_at")
        if exp and datetime.fromisoformat(exp) > now:
            conn.execute(
                "INSERT INTO mutex_traces(lock_name, actor, outcome, created_at) VALUES (?,?,?,?)",
                (lock_name, actor, "lost", now.isoformat()),
            )
            conn.commit()
            raise HTTPException(status_code=409, detail="互斥锁被占用")
    gen = (int(held["generation"]) + 1) if held else 1
    expires = (now + timedelta(seconds=ttl_seconds)).isoformat()
    conn.execute(
        """
        INSERT INTO mutex_holders(lock_name, holder, generation, expires_at)
        VALUES (?,?,?,?)
        ON CONFLICT(lock_name) DO UPDATE SET
          holder=excluded.holder,
          generation=excluded.generation,
          expires_at=excluded.expires_at
        """,
        (lock_name, actor, gen, expires),
    )
    conn.execute(
        "INSERT INTO mutex_traces(lock_name, actor, outcome, created_at) VALUES (?,?,?,?)",
        (lock_name, actor, "won", now.isoformat()),
    )
    conn.commit()
    return {"lock_name": lock_name, "holder": actor, "generation": gen, "expires_at": expires}


def try_lock(conn, lock_name: str, actor: str, ttl_seconds: int = 120) -> int | None:
    """原子抢锁：返回本次新代际，未抢到返回 None。不自行 commit（供外层事务包裹）。

    用主键条件 UPSERT：仅当锁不存在、或已过期待接管时写入生效。
    """
    now = datetime.now(timezone.utc)
    expires = (now + timedelta(seconds=ttl_seconds)).isoformat()
    cur = conn.execute(
        """
        INSERT INTO mutex_holders(lock_name, holder, generation, expires_at)
        VALUES (?,?,?,?)
        ON CONFLICT(lock_name) DO UPDATE SET
          holder=excluded.holder,
          generation=mutex_holders.generation + 1,
          expires_at=excluded.expires_at
        WHERE mutex_holders.expires_at <= ?
        """,
        (lock_name, actor, 1, expires, now.isoformat()),
    )
    if cur.rowcount != 1:
        return None
    gen = store.fetchone(
        conn, "SELECT generation FROM mutex_holders WHERE lock_name=?", (lock_name,)
    )
    return int(gen["generation"]) if gen else 1


def trace(conn, lock_name: str, actor: str, outcome: str) -> None:
    conn.execute(
        "INSERT INTO mutex_traces(lock_name, actor, outcome, created_at) VALUES (?,?,?,?)",
        (lock_name, actor, outcome, datetime.now(timezone.utc).isoformat()),
    )


def release(conn, lock_name: str, actor: str) -> dict:
    held = store.fetchone(conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (lock_name,))
    if not held:
        return {"ok": True}
    if held["holder"] != actor:
        raise HTTPException(status_code=403, detail="非持锁人")
    conn.execute("DELETE FROM mutex_holders WHERE lock_name=?", (lock_name,))
    conn.commit()
    return {"ok": True}


def require_holder(conn, lock_name: str, actor: str) -> dict:
    held = store.fetchone(conn, "SELECT * FROM mutex_holders WHERE lock_name=?", (lock_name,))
    if not held or held["holder"] != actor:
        raise HTTPException(status_code=409, detail="未持锁不得写正式行")
    return held


def list_state(conn) -> dict:
    return {
        "holders": store.fetchall(conn, "SELECT * FROM mutex_holders"),
        "traces": store.fetchall(
            conn, "SELECT * FROM mutex_traces ORDER BY id DESC LIMIT 80"
        ),
    }