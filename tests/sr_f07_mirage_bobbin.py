"""sr-f07 乙视角的失败测：影子换筒匣与络交页真值。

本仓库选定**甲路径**（张力达标闸与正式换筒写入同一数据库事务）。
承重不变量「张力超差换筒一律进影子匣」在甲路径同样成立，故本文件只断言：
- 超差请求落影子匣，正式换筒栏冻结不动（不得升正）
- 络交页「可换」状态取服务端真实闸值，超差不得刷成可换假绿
- 庚班只核本机张力簿，旁机不得顶替

乙路径特有的「影子→正式原子迁入」不在此实现（甲/乙禁止两路并用）。
"""
from __future__ import annotations

from sr_f07_support import FX, build_tension_case, change_payload

FORMAL_TABLE = "bobbin_changes"
SHADOW_TABLE = "shadow_bobbin_changes"
PAGE_PATH = "/api/tension-page"


def _count(client, auth, table: str) -> int:
    r = client.get(f"/api/reconcile/{table}", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()["row_count"]


def test_overrun_fills_shadow_cage_formal_bar_frozen(client, auth):
    case = build_tension_case(client, auth, tension_cn=FX["tension_cn"], tag="影子")
    r = client.post(
        "/api/bobbin-changes",
        headers=auth,
        json=change_payload(case, change_code=FX["overrun_change_code"]),
    )
    assert r.status_code == 409, r.text

    cage = client.get("/api/shadow-bobbin-changes", headers=auth).json()["rows"]
    assert len(cage) == FX["expected"]["shadow_rows"]
    assert cage[0]["change_code"] == FX["overrun_change_code"]
    assert cage[0]["machine_code"] == case["machine"]
    assert cage[0]["reason"] == FX["expected"]["shadow_reason"]
    assert cage[0]["promoted"] == 0, "正式栏升正前影子匣须冻结"
    assert _count(client, auth, FORMAL_TABLE) == 0


def test_tension_page_reports_gate_not_fake_green(client, auth):
    case = build_tension_case(client, auth, tension_cn=FX["tension_cn"], tag="页超差")
    page = client.get(
        f"{PAGE_PATH}?machine_code={case['machine']}", headers=auth
    ).json()
    assert page["latest_tension_cn"] == FX["tension_cn"]
    assert page["changeable"] is False, "络交页不得把超差刷成可换假绿"
    assert page["gate_status"] == FX["expected"]["gate_status"]
    # 同机张力簿可读；旁机不得顶替本机张力簿
    foreign = client.get(
        f"{PAGE_PATH}?machine_code={FX['foreign_machine_code']}", headers=auth
    ).json()
    assert foreign["latest_tension_cn"] is None
    assert foreign["changeable"] is False


def test_tension_page_reports_changeable_on_pass(client, auth):
    """达标页须为可换（证明闸非一键全拒/假红）。"""
    case = build_tension_case(
        client, auth, tension_cn=FX["passing_tension_cn"], tag="页达标"
    )
    page = client.get(
        f"{PAGE_PATH}?machine_code={case['machine']}", headers=auth
    ).json()
    assert page["latest_tension_cn"] == FX["passing_tension_cn"]
    assert page["changeable"] is True
    assert page["gate_status"] == "可换"
