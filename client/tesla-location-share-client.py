import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

CONFIG_PATH = Path(os.getenv("TESLA_LOCATION_CONFIG", Path.home() / ".workbuddy" / "tesla-location-share.env"))


def load_config():
    if not CONFIG_PATH.exists():
        raise RuntimeError(f"未找到私密配置文件：{CONFIG_PATH}")
    values = {}
    for line in CONFIG_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    api_url = values.get("TESLA_LOCATION_API", "").rstrip("/")
    admin_key = values.get("TESLA_LOCATION_ADMIN_KEY", "")
    if not api_url or not admin_key:
        raise RuntimeError("配置文件必须包含 TESLA_LOCATION_API 和 TESLA_LOCATION_ADMIN_KEY")
    return api_url, admin_key


def request(method, path, body=None):
    api_url, admin_key = load_config()
    payload = json.dumps(body or {}).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{api_url}{path}",
        data=payload,
        method=method,
        headers={"X-Admin-Key": admin_key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"接口返回 HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接位置页服务：{exc.reason}") from exc


def main():
    parser = argparse.ArgumentParser(description="Tesla 实时位置链接控制器")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--minutes", type=int, default=30)
    sub.add_parser("stop")
    sub.add_parser("status")
    args = parser.parse_args()
    if args.command == "create":
        if not 1 <= args.minutes <= 120:
            raise RuntimeError("有效期必须在 1 到 120 分钟之间")
        _, data = request("POST", "/api/session", {"ttl_seconds": args.minutes * 60})
        print(json.dumps({"ok": True, "message": f"已创建 {args.minutes} 分钟实时位置链接", **data}, ensure_ascii=False))
    elif args.command == "stop":
        _, data = request("POST", "/api/stop", {})
        print(json.dumps({"ok": True, "message": "已结束位置共享", **data}, ensure_ascii=False))
    else:
        _, data = request("GET", "/api/status")
        print(json.dumps({"ok": True, **data}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
