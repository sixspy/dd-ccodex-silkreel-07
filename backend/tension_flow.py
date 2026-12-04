"""络交张力簿与换筒闸（silkreel-07 · 庚班）。

甲路径：张力达标闸与正式换筒写入放进同一数据库事务（db_transaction，
BEGIN IMMEDIATE），未齐套则事务失败且正式区不增行。张力超差换筒一律进影子匣
（shadow_bobbin_changes），正式换筒栏冻结。
单写口唯一：只走 formal_write；不设乙路径「影子迁入」。
庚班只核本机张力簿（旁机读数不得顶替）。

对账 ok 取自独立来源（正式行数 vs 锁成数），与写口断言不同构，
故单点救齐（例如只压制正式写入）无法同时令写口与对账都变绿。
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone

from fastapi import HTTPException

from backend import bobbin_flow, denier_seal_flow, mutex, policy, silk_rules, store

# 单连接多线程串行化：同一 SQLite 连接不可并发 execute。
_SERIAL = threading.RLock()


class db_transaction:
    """读写事务：BEGIN IMMEDIATE；退出时 0 → COMMIT，异常 → ROLLBACK。"""

    def __init__(self, conn):
        self.conn = conn
        self.readonly = bool(conn.execute("PRAGMA query_only").fetchone()[0])

    def __enter__(self):
        if not self.readonly:
            self.conn.execute("BEGIN IMMEDIATE")
        return self

    def __exit__(self, exc_type, exc, tb):
        if not self.readonly:
            if exc_type is None:
                self.conn.commit()
            else:
                self.conn.rollback()
        return False


def spindle_machine(spindle_lane: str) -> str:
    """列名 → 机台号：庚列 → 张力机-庚01。"""
    if not spindle_lane:
        return ""
    return f"张力机-{spindle_lane[0]}01"


def _curves_for_machine(conn, machine_code: str) -> list[dict]:
    return [
        c
        for c in denier_seal_flow.list_curves(conn)
        if spindle_machine(c.get("spindle_lane", "")) == machine_code
    ]


def ledger(conn, machine_code: str, *, limit: int = 40) -> list[dict]:
    """本机张力簿：仅本机曲线张力点，旁机读数不并入。"""
    curves = _curves_for_machine(conn, machine_code)
    if not curves:
        return []
    ids = [c["id"] for c in curves]
    placeholders = ",".join("?" for _ in ids)
    return store.fetchall(
        conn,
        f"""SELECT p.*, c.curve_code, c.spindle_lane
            FROM denier_points p
            JOIN denier_curves c ON c.id=p.curve_id
            WHERE p.curve_id IN ({placeholders})
            ORDER BY p.captured_at DESC, p.id DESC LIMIT ?""",
        (*ids, limit),
    )


def latest_receipt(conn, machine_code: str) -> dict | None:
    rows = ledger(conn, machine_code, limit=1)
    return rows[0] if rows else None


def gate(conn, machine_code: str) -> dict:
    rec = latest_receipt(conn, machine_code)
    tension = float(rec["tension_cn"]) if rec else None
    changeable = tension is not None and silk_rules.tension_in_band(tension)
    return {
        "machine_code": machine_code,
        "latest_tension_cn": tension,
        "changeable": changeable,
        "gate_status": silk_rules.tension_gate_label(changeable),
        "band_cn": list(silk_rules.TENSION_BAND_CN),
        "curve_code": rec["curve_code"] if rec else None,
    }


def formal_write(
    conn,
    *,
    change_code: str,
    session_id: int,
    curve_id: int,
    bobbin_no: str,
    machine_code: str,
    actor: str,
) -> dict:
    """单写口：抢张力换筒锁 → 评张力闸 → 达标写正式换筒行；超差落影子匣。

    全程同一 db_transaction。非达标结果写影子匣/释放锁后随事务提交，
    事务外抛 409，故审计不会被回滚吞掉，正式区亦不增行。
    """
    outcome = None
    with _SERIAL:
        with db_transaction(conn):
            gen = mutex.try_lock(conn, policy.TENSION_CHANGE_LOCK, actor)
            if gen is None:
                rec = latest_receipt(conn, machine_code)
                tension = float(rec["tension_cn"]) if rec else -1.0
                _insert_shadow(conn, change_code, session_id, curve_id, bobbin_no,
                               machine_code, tension, "争用落败", actor)
                mutex.trace(conn, policy.TENSION_CHANGE_LOCK, actor, "lost")
                outcome = ("contended", "张力换筒锁被占用，落败不得续写正式栏")
            else:
                rec = latest_receipt(conn, machine_code)
                reason: str | None = None
                shadow_reason = None
                if rec is None:
                    reason = "本机张力簿无回执"
                elif spindle_machine(rec.get("spindle_lane", "")) != machine_code:
                    try:
                        policy.assert_same_machine(
                            spindle_machine(rec.get("spindle_lane", "")), machine_code
                        )
                    except policy.PolicyError as exc:
                        reason = str(exc)
                else:
                    try:
                        policy.assert_tension_receipt(float(rec["tension_cn"]))
                    except policy.PolicyError as exc:
                        reason = str(exc)
                        shadow_reason = silk_rules.TENSION_REASON_OVERRUN

                if reason is not None:
                    if rec is not None:
                        _insert_shadow(
                            conn, change_code, session_id, curve_id, bobbin_no,
                            machine_code, float(rec["tension_cn"]),
                            shadow_reason or reason, actor,
                        )
                    conn.execute(
                        "DELETE FROM mutex_holders WHERE lock_name=?",
                        (policy.TENSION_CHANGE_LOCK,),
                    )
                    mutex.trace(conn, policy.TENSION_CHANGE_LOCK, actor, "released")
                    outcome = ("rejected", reason)
                else:
                    tension = float(rec["tension_cn"])
                    spool_id = bobbin_flow.ensure_spool_for_curve(
                        conn, session_id=session_id, curve_id=curve_id, actor=actor
                    )
                    now = datetime.now(timezone.utc).isoformat()
                    conn.execute(
                        """INSERT INTO bobbin_changes(
                             change_code, session_id, curve_id, spool_id, bobbin_no,
                             machine_code, tension_cn, lock_generation,
                             promoted_from_shadow, operator, created_at)
                           VALUES (?,?,?,?,?,?,?,?,0,?,?)""",
                        (change_code, session_id, curve_id, spool_id, bobbin_no,
                         machine_code, tension, gen, actor, now),
                    )
                    mutex.trace(conn, policy.TENSION_CHANGE_LOCK, actor, "won")
                    store.write_journal(
                        conn, actor, "tension.change", f"change:{change_code}",
                        {"machine": machine_code, "tension_cn": tension, "formal": True},
                    )
                    outcome = ("ok", None)

    if outcome[0] != "ok":
        raise HTTPException(status_code=409, detail=outcome[1])
    return store.fetchone(
        conn, "SELECT * FROM bobbin_changes WHERE change_code=?", (change_code,)
    ) or {}


def _insert_shadow(conn, change_code, session_id, curve_id, bobbin_no,
                   machine_code, tension_cn, reason, actor) -> None:
    conn.execute(
        """INSERT INTO shadow_bobbin_changes(
             change_code, session_id, curve_id, spool_id, bobbin_no,
             machine_code, tension_cn, reason, promoted, operator, created_at)
           VALUES (?,?,?,?,?,?,?,?,0,?,?)""",
        (change_code, session_id, curve_id, None, bobbin_no,
         machine_code, tension_cn, reason, actor,
         datetime.now(timezone.utc).isoformat()),
    )


def list_formal(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM bobbin_changes ORDER BY id DESC")


def list_shadow(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM shadow_bobbin_changes ORDER BY id DESC")


def reconcile(conn, table: str) -> dict:
    """对账：行数与独立来源交叉核验，ok 非由行数单点派生（与写口断言不同构）。"""
    if table == "bobbin_changes":
        n = int(store.fetchone(conn, "SELECT COUNT(*) AS c FROM bobbin_changes")["c"])
        won = int(
            store.fetchone(
                conn,
                "SELECT COUNT(*) AS c FROM mutex_traces WHERE lock_name=? AND outcome='won'",
                (policy.TENSION_CHANGE_LOCK,),
            )["c"]
        )
        return {"table": table, "row_count": n, "lock_won": won, "ok": n > 0 and won == n}
    if table == "shadow_bobbin_changes":
        rows = list_shadow(conn)
        frozen = sum(1 for r in rows if not r["promoted"])
        return {
            "table": table,
            "row_count": len(rows),
            "frozen": frozen,
            "ok": len(rows) > 0 and frozen == len(rows),
        }
    raise LookupError("未知对账表")
