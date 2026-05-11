from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path
from typing import Any

import requests


def env_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return value if value not in (None, "") else default


def env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value in (None, ""):
        return default
    try:
        return int(value)
    except ValueError:
        return default


SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SCRIPT_DIR / "BaiduPCS-Rust-v1.11.2-windows-x86_64"
BACKEND_CONFIG_DIR = Path(
    env_str("BACKEND_CONFIG_DIR", str(BACKEND_DIR / "config"))
).expanduser()
BACKEND_CONFIG_FILE = Path(
    env_str("BACKEND_CONFIG_FILE", str(BACKEND_CONFIG_DIR / "app.toml"))
).expanduser()
STATE_FILE = SCRIPT_DIR / ".tg_bot_state.json"
TASKS_FILE = SCRIPT_DIR / ".tg_bot_tasks.json"
BOT_RUNTIME_FILE = SCRIPT_DIR / ".bot_runtime.json"

BOT_TOKEN = env_str("BOT_TOKEN", "8682934559:AAFa6zHFccTXW4jJgIj59c4OiEjIbcLsyLk")
MY_USER_ID = env_int("MY_USER_ID", 7140263320)
POLL_INTERVAL = env_int("POLL_INTERVAL", 3)
DEFAULT_SAVE_PATH = env_str("DEFAULT_SAVE_PATH", "/TG自动转存")
DEFAULT_LOCAL_PATH = env_str("DEFAULT_LOCAL_PATH", r"G:\baidu_auto_down")
PUSH_URL = env_str(
    "PUSH_URL",
    "https://push.showdoc.com.cn/server/api/push/70f6f32ae37b229aba454c32a74be9e01376350053",
)
BACKEND_URL = env_str("BACKEND_URL", "http://127.0.0.1:18888").rstrip("/")
DASHBOARD_PORT = env_int("DASHBOARD_PORT", 5000)
DASHBOARD_PUBLIC_URL = env_str("DASHBOARD_PUBLIC_URL", f"http://127.0.0.1:{DASHBOARD_PORT}")

PROXY_HOST = env_str("PROXY_HOST", "127.0.0.1")
PROXY_PORT = env_int("PROXY_PORT", 7897)
TG_PROXIES = {
    "http": f"http://{PROXY_HOST}:{PROXY_PORT}",
    "https": f"http://{PROXY_HOST}:{PROXY_PORT}",
} if PROXY_PORT else None

TELEGRAM_API = f"https://api.telegram.org/bot{BOT_TOKEN}"


def _save_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_state() -> int:
    if not STATE_FILE.exists():
        return 0
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8")).get("last_update_id", 0)
    except Exception:
        return 0


def save_state(update_id: int) -> None:
    _save_json(STATE_FILE, {"last_update_id": update_id})


def main_menu_markup() -> dict[str, Any]:
    return {
        "keyboard": [
            [{"text": "🖼 获取登录二维码"}, {"text": "🔐 登录状态"}, {"text": "🚪 退出登录"}],
            [{"text": "⏸ 暂停全部任务"}, {"text": "▶️ 恢复全部任务"}, {"text": "📊 系统状态"}],
            [{"text": "⚙️ 下载设置"}, {"text": "🌐 打开控制台"}, {"text": "❓ 帮助"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def settings_menu_markup() -> dict[str, Any]:
    return {
        "keyboard": [
            [{"text": "线程 10"}, {"text": "线程 15"}, {"text": "线程 20"}],
            [{"text": "并发 1"}, {"text": "并发 2"}, {"text": "并发 3"}, {"text": "并发 5"}],
            [{"text": "✅ 保存设置"}, {"text": "↩️ 返回主菜单"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def send_tg(chat_id: int, text: str, *, markdown: bool = True, reply_markup: dict[str, Any] | None = None) -> None:
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
    if markdown:
        payload["parse_mode"] = "Markdown"
    if reply_markup:
        payload["reply_markup"] = reply_markup
    requests.post(
        f"{TELEGRAM_API}/sendMessage",
        json=payload,
        timeout=15,
        proxies=TG_PROXIES,
    )


def send_tg_safe(chat_id: int, text: str, *, markdown: bool = True, reply_markup: dict[str, Any] | None = None) -> None:
    try:
        send_tg(chat_id, text, markdown=markdown, reply_markup=reply_markup)
    except Exception as exc:
        print(f"[TG] 发送失败: {exc}")


def send_tg_photo(chat_id: int, image_bytes: bytes, caption: str = "") -> None:
    requests.post(
        f"{TELEGRAM_API}/sendPhoto",
        data={"chat_id": chat_id, "caption": caption},
        files={"photo": ("login_qr.png", image_bytes, "image/png")},
        timeout=30,
        proxies=TG_PROXIES,
    )


def send_tg_photo_safe(chat_id: int, image_bytes: bytes, caption: str = "") -> None:
    try:
        send_tg_photo(chat_id, image_bytes, caption=caption)
    except Exception as exc:
        print(f"[TG] 发图失败: {exc}")


def get_updates(offset: int) -> list[dict[str, Any]]:
    try:
        resp = requests.get(
            f"{TELEGRAM_API}/getUpdates",
            params={"offset": offset, "timeout": 30, "limit": 15},
            timeout=35,
            proxies=TG_PROXIES,
        )
        if resp.status_code == 200 and resp.json().get("ok"):
            return resp.json().get("result", [])
    except Exception as exc:
        print(f"[轮询] 失败: {exc}")
    return []


def notify(title: str, content: str) -> None:
    try:
        resp = requests.get(
            PUSH_URL,
            params={"title": title, "content": content},
            timeout=15,
            proxies=TG_PROXIES,
        )
        result = resp.json()
        if result.get("error_code") == 0:
            print(f"[通知] {title}")
        else:
            print(f"[通知] 失败: {result.get('error_message')}")
    except Exception as exc:
        print(f"[通知] 异常: {exc}")


def backend_api(method: str, path: str, *, timeout: int = 15, **kwargs: Any) -> requests.Response:
    if not path.startswith("/"):
        path = "/" + path
    if not path.startswith("/api/v1") and path != "/health":
        path = "/api/v1" + path
    return requests.request(method, f"{BACKEND_URL}{path}", timeout=timeout, **kwargs)


def check_backend() -> bool:
    try:
        return backend_api("GET", "/health", timeout=5).status_code == 200
    except Exception:
        return False


def get_backend_user() -> dict[str, Any] | None:
    if not check_backend():
        return None
    try:
        resp = backend_api("GET", "/auth/user", timeout=8)
        data = resp.json()
        if resp.status_code == 200 and data.get("code") == 0:
            return data.get("data")
    except Exception:
        pass
    return None


def generate_login_qrcode() -> dict[str, Any]:
    resp = backend_api("POST", "/auth/qrcode/generate", timeout=20)
    payload = resp.json()
    if resp.status_code != 200 or payload.get("code") != 0:
        raise RuntimeError(payload.get("message") or "生成二维码失败")
    return payload.get("data") or {}


def poll_login_qrcode_status(sign: str, wait_timeout: int = 8) -> dict[str, Any]:
    if not sign:
        return {"ok": False, "message": "当前没有可用的登录二维码"}
    try:
        resp = backend_api("GET", "/auth/qrcode/status", params={"sign": sign}, timeout=wait_timeout)
        payload = resp.json()
        return {"ok": True, "pending": False, "payload": payload}
    except requests.ReadTimeout:
        return {"ok": True, "pending": True, "message": "二维码仍在等待扫码或确认"}
    except Exception as exc:
        return {"ok": False, "message": f"查询二维码状态失败: {exc}"}


def logout_backend() -> tuple[bool, str]:
    if not check_backend():
        return False, "后端未启动"
    try:
        resp = backend_api("POST", "/auth/logout", timeout=10)
        payload = resp.json()
        ok = resp.status_code == 200 and payload.get("code") == 0
        return ok, payload.get("message") or ("Success" if ok else "退出登录失败")
    except Exception as exc:
        return False, str(exc)


def pause_all_downloads() -> tuple[bool, str]:
    if not check_backend():
        return False, "后端未启动"
    try:
        resp = backend_api("POST", "/downloads/batch/pause", json={"all": True}, timeout=12)
        payload = resp.json()
        ok = resp.status_code == 200 and payload.get("code") == 0
        return ok, payload.get("message") or ("已暂停全部下载" if ok else "暂停失败")
    except Exception as exc:
        return False, str(exc)


def resume_all_downloads() -> tuple[bool, str]:
    if not check_backend():
        return False, "后端未启动"
    try:
        resp = backend_api("POST", "/downloads/batch/resume", json={"all": True}, timeout=12)
        payload = resp.json()
        ok = resp.status_code == 200 and payload.get("code") == 0
        return ok, payload.get("message") or ("已恢复全部下载" if ok else "恢复失败")
    except Exception as exc:
        return False, str(exc)


def clear_completed_downloads() -> tuple[bool, str]:
    if not check_backend():
        return False, "后端未启动"
    try:
        resp = backend_api("DELETE", "/downloads/clear/completed", timeout=12)
        payload = resp.json()
        ok = resp.status_code == 200 and payload.get("code") == 0
        return ok, payload.get("message") or ("已清理完成任务" if ok else "清理失败")
    except Exception as exc:
        return False, str(exc)


def clear_failed_downloads() -> tuple[bool, str]:
    if not check_backend():
        return False, "后端未启动"
    try:
        resp = backend_api("DELETE", "/downloads/clear/failed", timeout=12)
        payload = resp.json()
        ok = resp.status_code == 200 and payload.get("code") == 0
        return ok, payload.get("message") or ("已清理失败任务" if ok else "清理失败")
    except Exception as exc:
        return False, str(exc)


def read_download_settings() -> dict[str, Any]:
    result = {
        "download_dir": DEFAULT_LOCAL_PATH,
        "max_global_threads": None,
        "max_concurrent_tasks": None,
    }
    if not BACKEND_CONFIG_FILE.exists():
        return result

    current_section = ""
    for raw_line in BACKEND_CONFIG_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("[") and line.endswith("]"):
            current_section = line
            continue
        if current_section != "[download]" or "=" not in line:
            continue
        key, value = [p.strip() for p in line.split("=", 1)]
        value = value.strip("'\"")
        if key == "download_dir":
            result["download_dir"] = value
        elif key == "max_global_threads":
            try:
                result["max_global_threads"] = int(value)
            except ValueError:
                pass
        elif key == "max_concurrent_tasks":
            try:
                result["max_concurrent_tasks"] = int(value)
            except ValueError:
                pass
    return result


def write_download_settings(max_global_threads: int | None, max_concurrent_tasks: int | None) -> tuple[bool, str]:
    if not BACKEND_CONFIG_FILE.exists():
        return False, f"配置文件不存在: {BACKEND_CONFIG_FILE}"

    lines = BACKEND_CONFIG_FILE.read_text(encoding="utf-8").splitlines()
    current_section = ""
    replaced_threads = False
    replaced_concurrent = False
    new_lines: list[str] = []

    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            current_section = stripped
            new_lines.append(raw_line)
            continue

        if current_section == "[download]" and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key == "max_global_threads" and max_global_threads is not None:
                indent = raw_line[: len(raw_line) - len(raw_line.lstrip())]
                new_lines.append(f"{indent}max_global_threads = {max_global_threads}")
                replaced_threads = True
                continue
            if key == "max_concurrent_tasks" and max_concurrent_tasks is not None:
                indent = raw_line[: len(raw_line) - len(raw_line.lstrip())]
                new_lines.append(f"{indent}max_concurrent_tasks = {max_concurrent_tasks}")
                replaced_concurrent = True
                continue

        new_lines.append(raw_line)

    if max_global_threads is not None and not replaced_threads:
        return False, "未在 [download] 段中找到 max_global_threads"
    if max_concurrent_tasks is not None and not replaced_concurrent:
        return False, "未在 [download] 段中找到 max_concurrent_tasks"

    BACKEND_CONFIG_FILE.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return True, "下载设置已保存到 app.toml，新任务建议重启后端后生效。"


def extract_data_url_bytes(data_url: str) -> bytes:
    if "," not in data_url:
        raise ValueError("二维码数据格式不正确")
    _, encoded = data_url.split(",", 1)
    return base64.b64decode(encoded)


def describe_backend_user(user: dict[str, Any] | None) -> str:
    if not user:
        return "未登录"
    vip_map = {0: "普通用户", 1: "SVIP", 2: "SVIP"}
    nickname = user.get("nickname") or user.get("username") or "未知用户"
    return f"{nickname} · {vip_map.get(user.get('vip_type'), '已登录')}"


def make_system_status_text(*, queue_paused: bool, queue_size: int) -> str:
    user = get_backend_user()
    settings = read_download_settings()
    status = [
        "📊 系统状态",
        f"后端: {'在线' if check_backend() else '离线'}",
        f"登录: {describe_backend_user(user)}",
        f"队列: {'已暂停' if queue_paused else '运行中'}",
        f"待处理任务: {queue_size}",
        f"下载线程: {settings.get('max_global_threads')}",
        f"同时下载文件数: {settings.get('max_concurrent_tasks')}",
        f"下载目录: {settings.get('download_dir')}",
        f"控制台: {DASHBOARD_PUBLIC_URL}",
    ]
    return "\n".join(status)


def send_login_qrcode_to_tg(chat_id: int) -> tuple[bool, str, dict[str, Any] | None]:
    if not check_backend():
        return False, "后端未启动，无法生成登录二维码", None
    data = generate_login_qrcode()
    image_bytes = extract_data_url_bytes(data.get("image_base64", ""))
    send_tg_photo_safe(
        chat_id,
        image_bytes,
        caption=(
            "请使用百度网盘 APP 扫码登录。\n"
            "扫码后如果未自动生效，可点击“🔐 登录状态”或“🖼 获取登录二维码”再次检查。"
        ),
    )
    return True, "二维码已发送到当前 TG 对话", data
