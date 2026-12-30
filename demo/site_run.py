"""Full site in a disposable local PostgreSQL cluster."""

import argparse
from instance import instance
from backend.site import attach_site
import uvicorn


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8018, help="本机演示端口")
    port = parser.parse_args().port
    print("正在创建独立 v5 演示库。按 Ctrl+C 退出后本次数据清除。", flush=True)
    with instance() as (app, _):
        attach_site(app, demo_mode=True)
        print(f"全站演示入口 http://127.0.0.1:{port}/", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)
