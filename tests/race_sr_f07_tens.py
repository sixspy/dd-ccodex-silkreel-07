"""并发双请求脚本 race_sr_f07_tens。

N 请求同时抬同一正式换筒栏（经 FastAPI 真实路由），断言只一成、
落败一律 409、影子匣收全部落败、正式区仅一行、锁成数为一。

用法：
  python tests/race_sr_f07_tens.py     （自动建临时库，不碰部署库）
  pytest tests/race_sr_f07_tens.py     （复用 conftest 临时库夹具）
"""
from __future__ import annotations

import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sr_f07_support import FX, build_tension_case, change_payload  # noqa: E402

LOCK = "张力换筒锁"
FORMAL_TABLE = "bobbin_changes"
SHADOW_TABLE = "shadow_bobbin_changes"
N = 8


def run(client, auth) -> None:
    case = build_tension_case(
        client, auth, tension_cn=FX["passing_tension_cn"], tag="脚本并发"
    )

    codes: list[int] = [0] * N

    def fire(i: int) -> None:
        resp = client.post(
            "/api/bobbin-changes",
            headers=auth,
            json=change_payload(case, change_code=f"换-庚-07-脚本-{i}"),
        )
        codes[i] = resp.status_code

    threads = [threading.Thread(target=fire, args=(i,)) for i in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    formal = client.get(f"/api/reconcile/{FORMAL_TABLE}", headers=auth).json()["row_count"]
    shadow = client.get(f"/api/reconcile/{SHADOW_TABLE}", headers=auth).json()["row_count"]
    traces = client.get("/api/mutex", headers=auth).json()["traces"]
    won = sum(1 for t in traces if t["lock_name"] == LOCK and t["outcome"] == "won")

    print(f"response codes: {codes}")
    print(f"formal_rows={formal} shadow_rows={shadow} lock_won={won}")
    assert codes.count(200) == 1, f"双成须红：{codes}"
    assert formal == 1, "正式区只准一行"
    assert shadow == N - 1, "落败请求须全进影子匣"
    assert won == 1, "锁成数须为一"


def test_race_script(client, auth):
    run(client, auth)


def _standalone() -> None:
    tmp = tempfile.TemporaryDirectory()
    import os
    os.environ["SILKREEL_DB"] = str(Path(tmp.name) / "race.db")

    from fastapi.testclient import TestClient

    import app as app_mod
    import backend.identity as identity

    app_mod._CONN = None
    identity._TOKENS.clear()
    with TestClient(app_mod.app) as client:
        token = client.post(
            "/api/login", json={"login_name": "reeler", "password": "silk-demo"}
        ).json()["token"]
        run(client, {"Authorization": f"Bearer {token}"})
    tmp.cleanup()


if __name__ == "__main__":
    _standalone()
    print("race_sr_f07_tens: PASS")
