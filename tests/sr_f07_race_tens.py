"""sr-f07 争用失败测：张力换筒锁双成须红。

甲路径单写口：请求先原子抢「张力换筒锁」（mutex_holders 主键 + 条件 UPSERT），
再评张力闸；达标即在同一 db.transaction 内写正式换筒行，超差则落影子匣并 409。

- 写口假绿：超差却抬正式栏 → 红（由 sr_f07_tension_bobbin 事故用例覆盖，此处复核无锁留痕）
- 对账假绿：正式行数与直读、与锁痕迹须同源同构；不得靠单点救齐三红
- 双成须红：并发多写同一正式栏，只准一成
"""
from __future__ import annotations

import threading

from sr_f07_support import FX, build_tension_case, change_payload

LOCK = "张力换筒锁"
FORMAL_TABLE = "bobbin_changes"
SHADOW_TABLE = "shadow_bobbin_changes"


def _count(client, auth, table: str) -> int:
    r = client.get(f"/api/reconcile/{table}", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()["row_count"]


def _lock_state(client, auth) -> dict:
    return client.get("/api/mutex", headers=auth).json()


def test_overrun_never_wins_lock_and_never_writes_formal(client, auth):
    case = build_tension_case(client, auth, tension_cn=FX["tension_cn"], tag="锁超差")
    for i in range(2):
        r = client.post(
            "/api/bobbin-changes",
            headers=auth,
            json=change_payload(case, change_code=f"{FX['overrun_change_code']}-{i}"),
        )
        assert r.status_code == 409, r.text
    assert _count(client, auth, FORMAL_TABLE) == 0
    assert _count(client, auth, SHADOW_TABLE) == 2, "超差请求一律进影子匣"
    holders = _lock_state(client, auth)["holders"]
    assert not any(h["lock_name"] == LOCK for h in holders), "超差路径不得留锁"


def test_reconcile_matches_lock_traces_and_formal_rows(client, auth):
    """对账假绿：ok 取独立来源（正式行数 vs 锁成数），须同源同构。"""
    case = build_tension_case(
        client, auth, tension_cn=FX["passing_tension_cn"], tag="锁对账"
    )
    r = client.post(
        "/api/bobbin-changes",
        headers=auth,
        json=change_payload(case, change_code="换-庚-07-对账"),
    )
    assert r.status_code == 200, r.text
    rec = client.get(f"/api/reconcile/{FORMAL_TABLE}", headers=auth).json()
    assert rec["row_count"] == 1
    won = sum(
        1
        for t in _lock_state(client, auth)["traces"]
        if t["lock_name"] == LOCK and t["outcome"] == "won"
    )
    assert won == rec["row_count"], "锁成数与正式行数不得两套口径"
    assert rec["lock_won"] == won, "对账不得自报一套锁成数"
    assert rec["ok"] is True, "行数与锁成数一致时 ok 须为真"

    # 影子匣对账：升正前全冻结
    cage = client.get(f"/api/reconcile/{SHADOW_TABLE}", headers=auth).json()
    assert cage["row_count"] == 0 and cage["ok"] is False


def test_concurrent_formal_writes_single_winner(client, auth):
    """并发双请求（多线程）抬同一正式栏：只准一成，双成须红。"""
    case = build_tension_case(
        client, auth, tension_cn=FX["passing_tension_cn"], tag="锁并发"
    )
    results: list[int] = [0] * 6

    def fire(i: int) -> None:
        resp = client.post(
            "/api/bobbin-changes",
            headers=auth,
            json=change_payload(case, change_code=f"换-庚-07-并发-{i}"),
        )
        results[i] = resp.status_code

    threads = [threading.Thread(target=fire, args=(i,)) for i in range(len(results))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count(200) == 1, f"双成须红：{results}"
    assert results.count(409) == len(results) - 1, f"落败须一律 409：{results}"
    assert _count(client, auth, FORMAL_TABLE) == 1, "正式区只准一换筒行"
    assert _count(client, auth, SHADOW_TABLE) == len(results) - 1, "落败请求进影子匣"
