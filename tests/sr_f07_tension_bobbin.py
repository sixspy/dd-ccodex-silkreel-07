"""sr-f07 甲路径：张力达标闸与正式换筒写入同一 db.transaction 事务。

事故夹具先行复现：张力超差却请求换筒续络 → 正式区不增行、影子匣 +1。
甲路径「失败即事务回滚」：超差请求在正式换筒表（bobbin_changes）不得留行。
若实现把张力闸写进影子匣/另一库连接（假绿），用「无正式行 + 有影子行」成对断言识破。

乙路径的闸/影子/锁行为在 sr_f07_mirage_bobbin.py 断言；本文件不借邻题口径。
"""
from __future__ import annotations

import sqlite3

from sr_f07_support import FX, build_tension_case, change_payload

FORMAL_TABLE = "bobbin_changes"
SHADOW_TABLE = "shadow_bobbin_changes"


def _count(client, auth, table: str) -> int:
    r = client.get(f"/api/reconcile/{table}", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()["row_count"]


def _incident(client, auth) -> None:
    """事故夹具：张力超差却换筒续络。须先红再改。"""
    case = build_tension_case(client, auth, tension_cn=FX["tension_cn"], tag="夹具")

    assert _count(client, auth, FORMAL_TABLE) == 0
    assert _count(client, auth, SHADOW_TABLE) == 0

    r = client.post(
        "/api/bobbin-changes",
        headers=auth,
        json=change_payload(case, change_code=FX["overrun_change_code"]),
    )
    assert r.status_code == 409, r.text
    assert "超差" in r.json()["detail"], r.text

    assert _count(client, auth, FORMAL_TABLE) == 0, "张力超差不得抬正式换筒栏"
    assert _count(client, auth, SHADOW_TABLE) == FX["expected"]["shadow_rows"]

    rows = client.get("/api/bobbin-changes", headers=auth).json()["formal"]
    assert rows == [], "正式区不得出现超差换筒行"


def test_incident_fixture_overrun_goes_shadow(client, auth):
    _incident(client, auth)


def test_tension_pass_promotes_formal_change(client, auth):
    """达标应抬正式栏（证明闸非一键全拒；正式写入走 db.transaction）。"""
    case = build_tension_case(
        client, auth, tension_cn=FX["passing_tension_cn"], tag="达标"
    )
    r = client.post(
        "/api/bobbin-changes",
        headers=auth,
        json=change_payload(case, change_code="换-庚-07-达标"),
    )
    assert r.status_code == 200, r.text
    assert _count(client, auth, FORMAL_TABLE) == 1
    assert _count(client, auth, SHADOW_TABLE) == 0
    assert r.json()["promoted_from_shadow"] == 0  # 甲路径无乙式迁入
