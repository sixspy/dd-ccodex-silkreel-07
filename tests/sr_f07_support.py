"""silkreel-07 夹具助手：张力超差却换筒续络。

只搭事故现场（煮茧收锅 → 纤度曲线含张力回执 → 封存），不预置任何换筒结论。
测试独立于生产实现：机器号由列名推导（庚列 → 张力机-庚01），不导入未实现的口径常量。
"""
from __future__ import annotations

import json
from pathlib import Path

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "sr_f07_tension_overrun.json"
FX = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def machine_for_lane(lane: str) -> str:
    return f"张力机-{lane[0]}01"


def link_stubs(client, auth) -> None:
    assert (
        client.patch(
            "/api/stubs/bath", headers=auth, json={"linked": True, "last_temp_c": 96.8}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/stubs/denier", headers=auth, json={"linked": True, "last_denier": 21.2}
        ).status_code
        == 200
    )


def build_tension_case(
    client,
    auth,
    *,
    tension_cn: float,
    tag: str,
    lane: str = "庚列",
) -> dict:
    """搭出「场次 + 三张力点 + 封存曲线」。张力簿即该曲线张力点。"""
    link_stubs(client, auth)

    r = client.post(
        "/api/cook-sessions",
        headers=auth,
        json={
            "session_code": f"煮-庚-{tag}",
            "batch_id": 2,  # 种子内已锁定
            "bath_lane": lane,
            "target_cycles": 3,
            "note": "sr-f07",
        },
    )
    assert r.status_code == 200, r.text
    session_id = r.json()["id"]

    assert client.post(f"/api/cook-sessions/{session_id}/close", headers=auth).status_code == 200

    r = client.post(
        "/api/curves",
        headers=auth,
        json={
            "curve_code": f"纤-庚-{tag}",
            "session_id": session_id,
            "spindle_lane": lane,
            "as_shadow": False,
        },
    )
    assert r.status_code == 200, r.text
    curve_id = r.json()["id"]

    for _ in range(3):
        assert (
            client.post(
                f"/api/curves/{curve_id}/points",
                headers=auth,
                json={"denier": 21.2, "tension_cn": tension_cn, "use_stub": False},
            ).status_code
            == 200
        )

    assert client.post(f"/api/curves/{curve_id}/seal", headers=auth).status_code == 200

    return {
        "session_id": session_id,
        "curve_id": curve_id,
        "lane": lane,
        "machine": machine_for_lane(lane),
        "tension_cn": tension_cn,
    }


def change_payload(case: dict, *, change_code: str, machine_code: str | None = None) -> dict:
    return {
        "change_code": change_code,
        "session_id": case["session_id"],
        "curve_id": case["curve_id"],
        "bobbin_no": FX["bobbin_no"],
        "machine_code": machine_code or case["machine"],
    }
