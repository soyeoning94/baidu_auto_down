#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
import platform
import queue
import re
import requests
import subprocess
import threading
from pathlib import Path

try:
    from dotenv import load_dotenv
    _dotenv_path = Path(__file__).resolve().parent / ".env"
    if _dotenv_path.exists():
        load_dotenv(_dotenv_path)
except ImportError:
    pass
import time
from datetime import datetime
from typing import Any

from backend_control import (
    BACKEND_URL,
    BOT_RUNTIME_FILE,
    BOT_TOKEN,
    DASHBOARD_PORT,
    DASHBOARD_PUBLIC_URL,
    DEFAULT_LOCAL_PATH,
    DEFAULT_SAVE_PATH,
    MY_USER_ID,
    POLL_INTERVAL,
    SCRIPT_DIR,
    TASKS_FILE,
    TELEGRAM_API,
    TG_PROXIES,
    backend_api,
    check_backend as raw_check_backend,
    clear_completed_downloads,
    clear_failed_downloads,
    describe_backend_user,
    extract_data_url_bytes,
    generate_login_qrcode as raw_generate_login_qrcode,
    get_backend_user as raw_get_backend_user,
    get_updates,
    load_state,
    logout_backend as raw_logout_backend,
    main_menu_markup,
    make_system_status_text,
    notify,
    pause_all_downloads,
    poll_login_qrcode_status as raw_poll_login_qrcode_status,
    read_download_settings,
    resume_all_downloads,
    save_state,
    send_login_qrcode_to_tg as raw_send_login_qrcode_to_tg,
    send_tg_safe,
    settings_menu_markup,
    write_download_settings,
    _save_json,
    env_int,
    env_str,
)
from dashboard import FLASK_AVAILABLE, create_dashboard_app
from extractor import maybe_extract_archives
from task_store import TaskStore, parse_baidu_text

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8:replace")

TASKS: dict[str, dict[str, Any]] = {}
TASKS_LOCK = threading.Lock()
TASK_QUEUE: queue.Queue[tuple[str, dict[str, Any], int]] = queue.Queue()
REMOTE_STATUS_BUFFER: dict[str, dict[str, Any]] = {}
REMOTE_STATUS_LOCK = threading.Lock()

RUNTIME_STATE = {
    "queue_paused": False,
    "current_task_id": "",
    "current_action": "",
}
RUNTIME_LOCK = threading.Lock()

USER_STATE = {
    "awaiting_settings": False,
    "pending_threads": None,
    "pending_concurrent": None,
}
USER_STATE_LOCK = threading.Lock()

QR_LOGIN_STATE = {
    "sign": "",
    "image_base64": "",
    "qrcode_url": "",
    "created_at": 0,
    "last_status": "",
    "last_payload": None,
}
QR_LOCK = threading.Lock()

APP_ROLE = env_str("APP_ROLE", "all").lower()
ENABLE_TG_BOT = env_int("ENABLE_TG_BOT", 0)
WEB_PASSWORD = env_str("WEB_PASSWORD", "666666")
WEB_SECRET_KEY = env_str("WEB_SECRET_KEY", "change-me")
AGENT_TOKEN = env_str("AGENT_TOKEN", "change-me")
AGENT_SERVER_URL = env_str("AGENT_SERVER_URL", "").rstrip("/")
AGENT_WORKER_ID = env_str("AGENT_WORKER_ID", os.uname().nodename if hasattr(os, "uname") else "windows-worker")
AGENT_POLL_INTERVAL = env_int("AGENT_POLL_INTERVAL", 10)
AGENT_COMMAND_POLL_INTERVAL = env_int("AGENT_COMMAND_POLL_INTERVAL", 2)
TASK_DB_FILE = Path(env_str("TASK_DB_FILE", str(SCRIPT_DIR / "tasks.sqlite3"))).expanduser()
TASK_STORE = TaskStore(TASK_DB_FILE)
REMOTE_REPORT_TASK_ID = ""
TASK_HEARTBEAT_INTERVAL = 30


def parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value or "").strip().lower()
    return text in {"1", "true", "yes", "on", "auto", "enabled"}


def normalize_netdisk_path(path: str | None) -> str:
    raw = str(path or "/").strip() or "/"
    normalized = "/" + raw.strip("/")
    normalized = re.sub(r"/{2,}", "/", normalized)
    return normalized or "/"


def join_netdisk_path(parent_path: str, folder_name: str) -> str:
    parent = normalize_netdisk_path(parent_path)
    child = folder_name.strip().strip("/")
    return f"{parent.rstrip('/')}/{child}" if parent != "/" else f"/{child}"


def netdisk_parent_path(path: str) -> str | None:
    normalized = normalize_netdisk_path(path)
    if normalized == "/":
        return None
    parent = normalized.rsplit("/", 1)[0]
    return parent or "/"


def normalize_local_path(path: str | None) -> Path:
    raw = str(path or "").strip()
    if os.name != "nt" and re.match(r"^[A-Za-z]:[\\/]", raw):
        raw = DEFAULT_LOCAL_PATH if APP_ROLE != "server" else "/"
    if not raw:
        raw = DEFAULT_LOCAL_PATH if APP_ROLE != "server" else "/"
    candidate = Path(raw).expanduser()
    if os.name != "nt" and not candidate.is_absolute():
        candidate = Path("/") / raw.lstrip("/").lstrip("\\")
    return candidate.resolve(strict=False)


def local_root_path(path: Path) -> Path:
    if os.name == "nt":
        drive = path.drive or Path.cwd().drive
        return Path(f"{drive}\\") if drive else path.anchor and Path(path.anchor) or path
    return Path("/")


def ensure_valid_folder_name(name: str) -> str:
    cleaned = str(name or "").strip()
    if not cleaned:
        raise RuntimeError("请输入新建文件夹名称")
    if any(char in cleaned for char in ('/', '\\', ':', '*', '?', '"', '<', '>', '|')):
        raise RuntimeError("文件夹名称不能包含非法字符")
    if cleaned in {".", ".."}:
        raise RuntimeError("文件夹名称不能为 . 或 ..")
    return cleaned


def list_netdisk_directories(path: str | None = None, *, page: int = 1, page_size: int = 100) -> dict[str, Any]:
    normalized = normalize_netdisk_path(path)
    if APP_ROLE == "server" and not raw_check_backend():
        return run_remote_agent_command(
            "browse_netdisk_dirs",
            {"path": normalized, "page": page, "page_size": page_size},
            25,
        )

    resp = backend_api("GET", "/files", params={"dir": normalized, "page": page, "page_size": page_size}, timeout=15)
    payload = resp.json()
    if resp.status_code != 200 or payload.get("code") != 0 or not payload.get("data"):
        raise RuntimeError(payload.get("message") or "读取网盘目录失败")
    data = payload["data"]
    items = []
    for item in data.get("list", []):
        if item.get("isdir") != 1:
            continue
        items.append(
            {
                "name": item.get("server_filename") or item.get("path", "").split("/")[-1] or "/",
                "path": normalize_netdisk_path(item.get("path") or normalized),
                "fs_id": item.get("fs_id") or 0,
            }
        )
    return {
        "path": normalized,
        "parent_path": netdisk_parent_path(normalized),
        "root_path": "/",
        "root_label": "根目录",
        "entries": items,
        "page": data.get("page", page),
        "has_more": bool(data.get("has_more")),
    }


def create_netdisk_directory(parent_path: str, folder_name: str) -> dict[str, Any]:
    name = ensure_valid_folder_name(folder_name)
    normalized_parent = normalize_netdisk_path(parent_path)
    target_path = join_netdisk_path(normalized_parent, name)
    if APP_ROLE == "server" and not raw_check_backend():
        return run_remote_agent_command(
            "mkdir_netdisk_dir",
            {"parent_path": normalized_parent, "folder_name": name},
            25,
        )

    resp = backend_api("POST", "/files/folder", json={"path": target_path}, timeout=15)
    payload = resp.json()
    if resp.status_code != 200 or payload.get("code") != 0:
        raise RuntimeError(payload.get("message") or "创建网盘文件夹失败")
    return {"path": target_path, "name": name}


def list_local_directories(path: str | None = None) -> dict[str, Any]:
    if APP_ROLE == "server":
        return run_remote_agent_command("browse_local_dirs", {"path": path or ""}, 20)

    current = normalize_local_path(path)
    if not current.exists():
        raise RuntimeError(f"目录不存在: {current}")
    if not current.is_dir():
        raise RuntimeError(f"不是目录: {current}")

    entries: list[dict[str, Any]] = []
    try:
        children = sorted((child for child in current.iterdir() if child.is_dir()), key=lambda item: item.name.lower())
    except PermissionError as exc:
        raise RuntimeError(f"没有权限访问目录: {current}") from exc

    for child in children:
        try:
            stat = child.stat()
            updated_at = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        except OSError:
            updated_at = ""
        entries.append({"name": child.name, "path": str(child), "updated_at": updated_at})

    root = local_root_path(current)
    parent = None if current == root else str(current.parent)
    return {
        "path": str(current),
        "parent_path": parent,
        "root_path": str(root),
        "root_label": str(root),
        "entries": entries,
        "page": 1,
        "has_more": False,
    }


def create_local_directory(parent_path: str, folder_name: str) -> dict[str, Any]:
    if APP_ROLE == "server":
        return run_remote_agent_command(
            "mkdir_local_dir",
            {"parent_path": parent_path, "folder_name": folder_name},
            20,
        )

    name = ensure_valid_folder_name(folder_name)
    parent = normalize_local_path(parent_path)
    if not parent.exists() or not parent.is_dir():
        raise RuntimeError(f"父目录不存在: {parent}")
    target = parent / name
    if target.exists():
        raise RuntimeError("该文件夹已存在")
    target.mkdir(parents=False, exist_ok=False)
    return {"path": str(target), "name": name}


def save_runtime_state() -> None:
    with RUNTIME_LOCK:
        _save_json(BOT_RUNTIME_FILE, RUNTIME_STATE)


def load_runtime_state() -> None:
    if not BOT_RUNTIME_FILE.exists():
        return
    try:
        data = json.loads(BOT_RUNTIME_FILE.read_text(encoding="utf-8"))
    except Exception:
        return
    with RUNTIME_LOCK:
        RUNTIME_STATE.update({k: data.get(k, RUNTIME_STATE[k]) for k in RUNTIME_STATE})


def _save_tasks_file() -> None:
    try:
        with TASKS_FILE.open("w", encoding="utf-8") as f:
            json.dump(TASKS, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[任务持久化] 写入失败: {exc}")


def load_tasks() -> None:
    if not TASKS_FILE.exists():
        return
    try:
        data = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
        with TASKS_LOCK:
            TASKS.update(data)
        print(f"[任务持久化] 已加载 {len(data)} 条历史任务")
    except Exception as exc:
        print(f"[任务持久化] 加载失败: {exc}")


def new_task(
    url: str,
    password: str,
    extract_code: str,
    save_path: str,
    local_path: str,
    auto_extract: bool = False,
    remark: str = "",
) -> str:
    stored = TASK_STORE.create_task(
        url=url,
        share_code=password,
        extract_code=extract_code,
        auto_extract=auto_extract,
        remark=remark,
        save_path=save_path,
        local_path=local_path,
    )
    tid = stored["id"]
    extract_status = "待自动解压" if auto_extract else "未启用"
    with TASKS_LOCK:
        TASKS[tid] = {
            "id": tid,
            "url": url,
            "password": password,
            "share_code": password,
            "extract_code": extract_code,
            "auto_extract": auto_extract,
            "remark": remark,
            "save_path": save_path,
            "local_path": local_path,
            "file_name": "",
            "status": "queued",
            "bot_received": True,
            "transfer_status": "",
            "downloading": False,
            "notify_downloading": False,
            "download_done": False,
            "notify_done": False,
            "extract_status": extract_status,
            "extract_target": "",
            "extract_error": "",
            "archive_files": [],
            "error": "",
            "elapsed": "",
            "progress": None,
            "_dl_task_id": "",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        _save_tasks_file()
    return tid


def update_task(tid: str, **kwargs: Any) -> None:
    global REMOTE_REPORT_TASK_ID
    TASK_STORE.update_task(tid, **kwargs)
    if REMOTE_REPORT_TASK_ID == tid and AGENT_SERVER_URL:
        try:
            requests.post(
                f"{AGENT_SERVER_URL}/api/agent/tasks/{tid}/status",
                json=kwargs,
                headers={"X-Agent-Token": AGENT_TOKEN},
                timeout=10,
            )
            with REMOTE_STATUS_LOCK:
                REMOTE_STATUS_BUFFER.pop(tid, None)
        except Exception as exc:
            print(f"[Agent] 状态回传失败: {exc}")
            with REMOTE_STATUS_LOCK:
                pending = REMOTE_STATUS_BUFFER.setdefault(tid, {})
                pending.update(kwargs)
    with TASKS_LOCK:
        if tid not in TASKS:
            return
        TASKS[tid].update(kwargs)
        TASKS[tid]["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _save_tasks_file()


def flush_remote_status_updates() -> None:
    if not AGENT_SERVER_URL:
        return
    with REMOTE_STATUS_LOCK:
        pending_items = [(tid, dict(payload)) for tid, payload in REMOTE_STATUS_BUFFER.items() if payload]
    for tid, payload in pending_items:
        try:
            requests.post(
                f"{AGENT_SERVER_URL}/api/agent/tasks/{tid}/status",
                json=payload,
                headers={"X-Agent-Token": AGENT_TOKEN},
                timeout=10,
            )
            with REMOTE_STATUS_LOCK:
                current = REMOTE_STATUS_BUFFER.get(tid)
                if current is not None:
                    current.clear()
                    REMOTE_STATUS_BUFFER.pop(tid, None)
        except Exception as exc:
            print(f"[Agent] 补发状态失败: {exc}")


def heartbeat_claimed_task(tid: str) -> None:
    if AGENT_SERVER_URL and REMOTE_REPORT_TASK_ID == tid:
        remote_agent_request("POST", f"/api/agent/tasks/{tid}/heartbeat", json={"worker_id": AGENT_WORKER_ID})
        return
    TASK_STORE.heartbeat(tid, worker_id=AGENT_WORKER_ID)


def latest_online_agent() -> dict[str, Any] | None:
    agent = TASK_STORE.latest_agent()
    if not agent:
        return None
    try:
        heartbeat_ts = datetime.strptime(agent["heartbeat_at"], "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return None
    return agent if time.time() - heartbeat_ts < 90 else None


def run_remote_agent_command(command_type: str, payload: dict[str, Any] | None = None, wait_timeout: int = 20) -> dict[str, Any]:
    agent = latest_online_agent()
    if not agent:
        raise RuntimeError("下载主机当前不在线")
    command = TASK_STORE.create_agent_command(agent["id"], command_type, payload or {})
    deadline = time.time() + wait_timeout
    while time.time() < deadline:
        current = TASK_STORE.get_agent_command(command["id"])
        if not current:
            break
        if current["status"] == "completed":
            return current["result"]
        if current["status"] == "failed":
            raise RuntimeError(current["error"] or "下载主机执行命令失败")
        time.sleep(1)
    raise RuntimeError("等待下载主机处理超时")


def queue_pause() -> None:
    with RUNTIME_LOCK:
        RUNTIME_STATE["queue_paused"] = True
    save_runtime_state()


def queue_resume() -> None:
    with RUNTIME_LOCK:
        RUNTIME_STATE["queue_paused"] = False
    save_runtime_state()


def is_queue_paused() -> bool:
    with RUNTIME_LOCK:
        return bool(RUNTIME_STATE["queue_paused"])


def wait_if_queue_paused() -> None:
    while is_queue_paused():
        time.sleep(1)


def poll_login_qrcode_status(sign: str | None = None, wait_timeout: int = 8) -> dict[str, Any]:
    with QR_LOCK:
        sign = sign or QR_LOGIN_STATE.get("sign", "")
    if APP_ROLE == "server" and not raw_check_backend():
        result = run_remote_agent_command("auth_qrcode_status", {"sign": sign, "wait_timeout": wait_timeout}, wait_timeout + 12)
    else:
        result = raw_poll_login_qrcode_status(sign, wait_timeout)
    with QR_LOCK:
        QR_LOGIN_STATE["last_payload"] = result.get("payload")
        QR_LOGIN_STATE["last_status"] = result.get("message", "状态已更新")
    return result


def send_login_qrcode_to_tg(chat_id: int) -> tuple[bool, str, dict[str, Any] | None]:
    ok, message, data = raw_send_login_qrcode_to_tg(chat_id)
    if data:
        with QR_LOCK:
            QR_LOGIN_STATE.update(
                {
                    "sign": data.get("sign", ""),
                    "image_base64": data.get("image_base64", ""),
                    "qrcode_url": data.get("qrcode_url", ""),
                    "created_at": data.get("created_at", int(time.time())),
                    "last_status": "等待扫码",
                    "last_payload": None,
                }
            )
    return ok, message, data


def generate_login_qrcode_and_store() -> dict[str, Any]:
    if APP_ROLE == "server" and not raw_check_backend():
        data = run_remote_agent_command("auth_generate_qrcode", {}, 25)
    else:
        data = raw_generate_login_qrcode()
    with QR_LOCK:
        QR_LOGIN_STATE.update(
            {
                "sign": data.get("sign", ""),
                "image_base64": data.get("image_base64", ""),
                "qrcode_url": data.get("qrcode_url", ""),
                "created_at": data.get("created_at", int(time.time())),
                "last_status": "等待扫码",
                "last_payload": None,
            }
        )
    return data


def check_backend() -> bool:
    if APP_ROLE == "server" and not raw_check_backend():
        agent = latest_online_agent()
        return bool(agent and agent.get("backend_healthy"))
    return raw_check_backend()


def get_backend_user() -> dict[str, Any] | None:
    if APP_ROLE == "server" and not raw_check_backend():
        return None
    return raw_get_backend_user()


def logout_backend() -> tuple[bool, str]:
    if APP_ROLE == "server" and not raw_check_backend():
        try:
            result = run_remote_agent_command("auth_logout", {}, 20)
            return bool(result.get("ok")), str(result.get("message") or "")
        except Exception as exc:
            return False, str(exc)
    return raw_logout_backend()


def parse_baidu_link(text: str) -> dict[str, Any] | None:
    parsed = parse_baidu_text(text)
    if not parsed.get("url"):
        return None

    save_path = DEFAULT_SAVE_PATH
    match = re.search(r"保存到[：:]\s*(\S+)", text)
    if match:
        save_path = match.group(1)

    local_path = DEFAULT_LOCAL_PATH
    match = re.search(r"本地[：:]\s*(\S+)", text)
    if match:
        local_path = match.group(1)

    return {
        "url": parsed["url"],
        "password": parsed.get("share_code", ""),
        "extract_code": parsed.get("extract_code", ""),
        "save_path": save_path,
        "local_path": local_path,
    }


def handle_settings_command(text: str, chat_id: int) -> bool:
    with USER_STATE_LOCK:
        awaiting = USER_STATE["awaiting_settings"]
    if text == "⚙️ 下载设置":
        settings = read_download_settings()
        with USER_STATE_LOCK:
            USER_STATE["awaiting_settings"] = True
            USER_STATE["pending_threads"] = settings.get("max_global_threads")
            USER_STATE["pending_concurrent"] = settings.get("max_concurrent_tasks")
        send_tg_safe(
            chat_id,
            (
                "⚙️ 下载设置\n"
                f"当前线程数: `{settings.get('max_global_threads')}`\n"
                f"当前同时下载数: `{settings.get('max_concurrent_tasks')}`\n"
                "先点选线程/并发，再点击“✅ 保存设置”。"
            ),
            reply_markup=settings_menu_markup(),
        )
        return True

    if not awaiting:
        return False

    if text == "↩️ 返回主菜单":
        with USER_STATE_LOCK:
            USER_STATE["awaiting_settings"] = False
        send_tg_safe(chat_id, "已返回主菜单。", reply_markup=main_menu_markup())
        return True

    match_threads = re.fullmatch(r"线程\s+(\d+)", text.strip())
    if match_threads:
        with USER_STATE_LOCK:
            USER_STATE["pending_threads"] = int(match_threads.group(1))
            pending_concurrent = USER_STATE["pending_concurrent"]
        send_tg_safe(
            chat_id,
            f"已选择线程数: `{match_threads.group(1)}`\n当前并发文件数: `{pending_concurrent}`",
            reply_markup=settings_menu_markup(),
        )
        return True

    match_concurrent = re.fullmatch(r"并发\s+(\d+)", text.strip())
    if match_concurrent:
        with USER_STATE_LOCK:
            USER_STATE["pending_concurrent"] = int(match_concurrent.group(1))
            pending_threads = USER_STATE["pending_threads"]
        send_tg_safe(
            chat_id,
            f"已选择同时下载文件数: `{match_concurrent.group(1)}`\n当前线程数: `{pending_threads}`",
            reply_markup=settings_menu_markup(),
        )
        return True

    if text == "✅ 保存设置":
        with USER_STATE_LOCK:
            threads = USER_STATE["pending_threads"]
            concurrent = USER_STATE["pending_concurrent"]
        ok, message = write_download_settings(threads, concurrent)
        if ok:
            with USER_STATE_LOCK:
                USER_STATE["awaiting_settings"] = False
            send_tg_safe(
                chat_id,
                f"✅ {message}\n线程数: `{threads}`\n同时下载文件数: `{concurrent}`",
                reply_markup=main_menu_markup(),
            )
        else:
            send_tg_safe(chat_id, f"❌ {message}", reply_markup=settings_menu_markup())
        return True
    return False


def handle_menu_command(text: str, chat_id: int) -> bool:
    if handle_settings_command(text, chat_id):
        return True

    if text in ("/start", "/help", "❓ 帮助"):
        send_tg_safe(
            chat_id,
            (
                "🤖 *百度网盘自动转存 Bot*\n\n"
                "直接发送百度网盘分享链接即可。\n\n"
                f"默认网盘路径: `{DEFAULT_SAVE_PATH}`\n"
                f"默认本地路径: `{DEFAULT_LOCAL_PATH}`\n\n"
                "支持格式示例：\n"
                "`https://pan.baidu.com/s/1xxx?pwd=1234`\n"
                "`https://pan.baidu.com/s/1xxx?pwd=1234 保存到:/电影`\n"
                "`https://pan.baidu.com/s/1xxx?pwd=1234 本地:/downloads/movie`\n"
                "`https://pan.baidu.com/s/1xxx?pwd=1234 解压码: 1234`\n"
                "`https://pan.baidu.com/s/1xxx?pwd=1234 {1234}`\n\n"
                f"控制台: {DASHBOARD_PUBLIC_URL}"
            ),
            reply_markup=main_menu_markup(),
        )
        return True
    if text == "🖼 获取登录二维码":
        ok, message, _ = send_login_qrcode_to_tg(chat_id)
        send_tg_safe(chat_id, ("✅ " if ok else "❌ ") + message, markdown=False, reply_markup=main_menu_markup())
        return True
    if text == "🔐 登录状态":
        qr_state = poll_login_qrcode_status(wait_timeout=5)
        user = get_backend_user()
        if user:
            send_tg_safe(
                chat_id,
                f"✅ 当前已登录: *{user.get('nickname') or user.get('username') or '未知用户'}*",
                reply_markup=main_menu_markup(),
            )
        elif qr_state.get("pending"):
            send_tg_safe(chat_id, "⌛ 二维码仍在等待扫码或确认。", markdown=False, reply_markup=main_menu_markup())
        else:
            send_tg_safe(chat_id, "⚠️ 当前未登录百度网盘。", markdown=False, reply_markup=main_menu_markup())
        return True
    if text == "🚪 退出登录":
        ok, message = logout_backend()
        send_tg_safe(chat_id, ("✅ " if ok else "❌ ") + message, markdown=False, reply_markup=main_menu_markup())
        return True
    if text == "⏸ 暂停全部任务":
        queue_pause()
        ok, message = pause_all_downloads()
        suffix = f"下载器: {'已暂停' if ok else '暂停失败'}"
        send_tg_safe(chat_id, f"⏸ 已暂停任务队列。\n{suffix}\n{message}", markdown=False, reply_markup=main_menu_markup())
        return True
    if text == "▶️ 恢复全部任务":
        queue_resume()
        ok, message = resume_all_downloads()
        suffix = f"下载器: {'已恢复' if ok else '恢复失败'}"
        send_tg_safe(chat_id, f"▶️ 已恢复任务队列。\n{suffix}\n{message}", markdown=False, reply_markup=main_menu_markup())
        return True
    if text == "📊 系统状态":
        send_tg_safe(chat_id, make_system_status_text(queue_paused=is_queue_paused(), queue_size=TASK_QUEUE.qsize()), markdown=False, reply_markup=main_menu_markup())
        return True
    if text == "🌐 打开控制台":
        send_tg_safe(chat_id, f"控制台地址：{DASHBOARD_PUBLIC_URL}", markdown=False, reply_markup=main_menu_markup())
        return True
    return False


def send_task_message(chat_id: int | None, text: str, *, markdown: bool = True) -> None:
    if chat_id:
        send_tg_safe(chat_id, text, markdown=markdown)


def do_transfer(tid: str, parsed: dict[str, Any], chat_id: int | None = None) -> None:
    wait_if_queue_paused()
    url = parsed["url"]
    password = parsed["password"]
    extract_code = parsed.get("extract_code", "")
    auto_extract = parse_bool(parsed.get("auto_extract"))
    remark = str(parsed.get("remark") or "").strip()
    save_path = parsed["save_path"]
    local_path = parsed["local_path"]
    task_started_at = time.time()
    started_clock = datetime.now()

    with RUNTIME_LOCK:
        RUNTIME_STATE["current_task_id"] = tid
        RUNTIME_STATE["current_action"] = "转存中"
    save_runtime_state()

    update_task(tid, status="running", transfer_status="提交中")
    print(f"\n{'=' * 60}")
    print(f"[{started_clock.strftime('%H:%M:%S')}] 开始处理任务 {tid}")
    print(f"  链接: {url}")
    print(f"  提取码: {password}")
    if extract_code:
        print(f"  解压码: {extract_code}")
    print(f"  自动解压: {'开启' if auto_extract else '关闭'}")
    print(f"  网盘路径: {save_path}")
    print(f"  本地路径: {local_path}")
    if remark:
        print(f"  备注: {remark}")
    print(f"{'=' * 60}")

    if not check_backend():
        backend_name = "baidu-netdisk-rust.exe" if platform.system() == "Windows" else "baidu-netdisk-rust"
        msg = f"后端服务未运行，请先启动 {backend_name}"
        update_task(tid, status="failed", error=msg)
        notify("❌ 转存失败", msg)
        send_task_message(chat_id, f"❌ {msg}", markdown=False)
        return

    task_id = None
    is_windows = platform.system() == "Windows"
    if is_windows:
        cli_path = SCRIPT_DIR / "cli_transfer.exe"
        if not cli_path.exists():
            update_task(tid, status="failed", error="cli_transfer.exe 不存在")
            notify("❌ 转存失败", "cli_transfer.exe 不存在")
            send_task_message(chat_id, "❌ cli_transfer.exe 不存在", markdown=False)
            return
        cmd = [str(cli_path), url, password, save_path]
        if local_path:
            cmd += ["--download", local_path]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(result.stdout.strip())
        if result.returncode != 0:
            err = result.stderr.strip() or result.stdout.strip() or "CLI 转存失败"
            update_task(tid, status="failed", error=err)
            notify("❌ 转存失败", f"链接: {url}\n错误: {err}")
            send_task_message(chat_id, f"❌ 转存失败\n`{err}`")
            return
        for line in result.stdout.splitlines():
            if "任务ID:" in line:
                task_id = line.split("任务ID:")[-1].strip()
                break
    else:
        body = {"share_url": url, "password": password, "save_path": save_path, "auto_download": True, "save_fs_id": 0}
        if local_path:
            body["local_download_path"] = local_path
        try:
            resp = backend_api("POST", "/transfers", json=body, timeout=30)
            payload = resp.json()
            if resp.status_code != 200 or payload.get("code") != 0:
                err = payload.get("message", "API 转存失败")
                update_task(tid, status="failed", error=err)
                notify("❌ 转存失败", f"链接: {url}\n错误: {err}")
                send_task_message(chat_id, f"❌ 转存失败\n`{err}`")
                return
            task_id = payload.get("data", {}).get("task_id") or payload.get("task_id")
        except Exception as exc:
            err = f"API 转存请求异常: {exc}"
            update_task(tid, status="failed", error=err)
            notify("❌ 转存失败", err)
            send_task_message(chat_id, f"❌ {err}", markdown=False)
            return

    if not task_id:
        update_task(tid, status="failed", error="未获取到任务ID")
        return

    update_task(tid, transfer_status="轮询中")
    transfer_url = f"{BACKEND_URL}/api/v1/transfers/{task_id}"
    file_name = save_path.split("/")[-1]
    download_task_id = None
    download_notified = False
    last_status = ""
    last_heartbeat_at = 0.0
    status_zh = {
        "checking_share": "检查链接",
        "transferring": "转存中",
        "transferred": "转存完成",
        "downloading": "下载中",
        "completed": "完成",
        "failed": "失败",
        "transfer_failed": "转存失败",
    }

    while True:
        wait_if_queue_paused()
        elapsed = int(time.time() - task_started_at)
        now_ts = time.time()
        flush_remote_status_updates()
        if now_ts - last_heartbeat_at >= TASK_HEARTBEAT_INTERVAL:
            try:
                heartbeat_claimed_task(tid)
                last_heartbeat_at = now_ts
            except Exception as exc:
                print(f"[任务心跳异常] {exc}")
        if elapsed > 1800:
            update_task(tid, status="failed", error="等待超过30分钟")
            notify(f"❌ {file_name} 超时", "等待超过30分钟")
            send_task_message(chat_id, f"❌ {file_name} 超时", markdown=False)
            return

        try:
            resp = backend_api("GET", f"/transfers/{task_id}", timeout=10)
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                status = data.get("status", "")
                file_name = data.get("file_name") or file_name
                update_task(tid, file_name=file_name)

                if status != last_status:
                    update_task(tid, transfer_status=status_zh.get(status, status))
                    last_status = status

                if status in ("failed", "transfer_failed"):
                    err = data.get("error", "转存失败")
                    update_task(tid, status="failed", error=err)
                    notify(f"❌ {file_name} 转存失败", err)
                    send_task_message(chat_id, f"❌ *{file_name}* 转存失败\n`{err}`")
                    return

                ids = data.get("download_task_ids", [])
                if ids and not download_task_id:
                    raw_id = ids[0]
                    download_task_id = raw_id.split(":", 1)[-1] if ":" in raw_id else raw_id
                    update_task(tid, status="running", downloading=True, notify_downloading=True, _dl_task_id=download_task_id)
                    notify(f"⏬ {file_name} 正在下载", f"保存到: {local_path}\n时间: {started_clock:%H:%M:%S}")
                    send_task_message(chat_id, f"⏬ *{file_name}* 正在下载\n保存到: `{local_path}`")

                if status == "completed" and not ids and not download_task_id:
                    elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                    update_task(tid, status="completed", elapsed=elapsed_str, download_done=False, notify_done=False)
                    notify(f"✅ {file_name} 转存完成", f"已保存到网盘: {save_path}\n耗时: {elapsed_str}")
                    send_task_message(chat_id, f"✅ *{file_name}* 转存完成\n耗时: {elapsed_str}")
                    return
        except Exception as exc:
            print(f"[轮询异常-transfer] {exc}")

        if download_task_id:
            try:
                dl_resp = backend_api("GET", "/downloads", timeout=10)
                if dl_resp.status_code == 200:
                    dl_list = dl_resp.json().get("data", [])
                    group_tasks = [t for t in dl_list if t.get("group_id") == download_task_id or t.get("id") == download_task_id]
                    if group_tasks:
                        statuses = [t.get("status", "") for t in group_tasks]
                        if any(s in ("failed", "cancelled") for s in statuses):
                            err_task = next((t for t in group_tasks if t.get("status") in ("failed", "cancelled")), group_tasks[0])
                            err = err_task.get("error", "下载失败")
                            update_task(tid, status="failed", error=err)
                            notify(f"❌ {file_name} 下载失败", err)
                            send_task_message(chat_id, f"❌ *{file_name}* 下载失败\n`{err}`")
                            return

                        total = sum(t.get("total_size", 0) for t in group_tasks)
                        downloaded = sum(t.get("downloaded_size", 0) for t in group_tasks)
                        speed = sum(t.get("speed", 0) for t in group_tasks)
                        pct = round(downloaded / total * 100, 1) if total > 0 else 0
                        remaining_sec = int((total - downloaded) / speed) if speed > 0 and downloaded < total else 0
                        update_task(
                            tid,
                            progress={
                                "total": total,
                                "downloaded": downloaded,
                                "speed": speed,
                                "percent": pct,
                                "remaining_sec": remaining_sec,
                                "file_count": len(group_tasks),
                            },
                        )

                        if all(s == "completed" for s in statuses) and not download_notified:
                            download_notified = True
                            elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                            if auto_extract:
                                extraction = maybe_extract_archives(
                                    update_task=update_task,
                                    tid=tid,
                                    file_name=file_name,
                                    local_path=local_path,
                                    extract_code=extract_code,
                                    task_started_at=task_started_at,
                                )
                            else:
                                extraction = {"status": "未启用", "target": "", "error": ""}
                                update_task(tid, extract_status="未启用")
                            update_task(tid, status="completed", download_done=True, notify_done=True, elapsed=elapsed_str)

                            if extraction["status"] == "已解压":
                                notify(f"✅ {file_name} 下载并解压完成", f"保存位置: {local_path}\n解压目录: {extraction['target']}\n耗时: {elapsed_str}")
                                send_task_message(chat_id, f"✅ *{file_name}* 下载并解压完成\n解压到: `{extraction['target']}`\n耗时: {elapsed_str}")
                            elif extraction["status"] in ("解压失败", "部分解压失败"):
                                notify(f"⚠️ {file_name} 下载完成，但解压异常", f"保存位置: {local_path}\n状态: {extraction['status']}\n错误: {extraction['error']}")
                                send_task_message(chat_id, f"⚠️ *{file_name}* 下载完成，但自动解压异常\n状态: `{extraction['status']}`\n错误: `{extraction['error']}`")
                            else:
                                notify(f"✅ {file_name} 下载完成", f"保存位置: {local_path}\n耗时: {elapsed_str}\n完成时间: {datetime.now():%H:%M:%S}")
                                send_task_message(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
                            return
                    else:
                        tr_resp = backend_api("GET", f"/transfers/{task_id}", timeout=10)
                        if tr_resp.status_code == 200:
                            tr_data = tr_resp.json().get("data", {})
                            if tr_data.get("status") == "completed" and not download_notified:
                                download_notified = True
                                elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                                if auto_extract:
                                    extraction = maybe_extract_archives(
                                        update_task=update_task,
                                        tid=tid,
                                        file_name=file_name,
                                        local_path=local_path,
                                        extract_code=extract_code,
                                        task_started_at=task_started_at,
                                    )
                                else:
                                    extraction = {"status": "未启用", "target": "", "error": ""}
                                    update_task(tid, extract_status="未启用")
                                update_task(tid, status="completed", download_done=True, notify_done=True, elapsed=elapsed_str)
                                if extraction["status"] == "已解压":
                                    send_task_message(chat_id, f"✅ *{file_name}* 下载并解压完成\n解压到: `{extraction['target']}`\n耗时: {elapsed_str}")
                                elif extraction["status"] in ("解压失败", "部分解压失败"):
                                    send_task_message(chat_id, f"⚠️ *{file_name}* 下载完成，但自动解压异常\n状态: `{extraction['status']}`\n错误: `{extraction['error']}`")
                                else:
                                    send_task_message(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
                                return
            except Exception as exc:
                print(f"[轮询异常-download] {exc}")
        time.sleep(3)


def process_message(message: dict[str, Any]) -> None:
    chat_id = message.get("chat", {}).get("id")
    from_id = message.get("from", {}).get("id")
    text = (message.get("text") or "").strip()
    if from_id != MY_USER_ID or not chat_id:
        return

    print(f"[{datetime.now():%H:%M:%S}] 收到: {text[:120]}")
    if handle_menu_command(text, chat_id):
        return

    parsed = parse_baidu_link(text)
    if parsed:
        tid = new_task(parsed["url"], parsed["password"], parsed.get("extract_code", ""), parsed["save_path"], parsed["local_path"])
        update_task(tid, status="queued")
        queue_size = TASK_QUEUE.qsize()
        TASK_QUEUE.put((tid, parsed, chat_id))
        message_text = (
            ("✅ 已收到，开始处理\n" if queue_size == 0 and not is_queue_paused() else f"📋 已加入队列（第{queue_size + 1}个）\n")
            + f"🔗 `{parsed['url']}`\n"
            + f"🔑 提取码: `{parsed['password']}`\n"
            + f"🗜️ 解压码: `{parsed.get('extract_code') or '-'} `"
        )
        send_tg_safe(chat_id, message_text)
        return

    send_tg_safe(chat_id, "❌ 未识别到百度网盘链接，发送 /help 查看格式。", markdown=False, reply_markup=main_menu_markup())


def queue_worker() -> None:
    while True:
        tid, parsed, chat_id = TASK_QUEUE.get()
        try:
            wait_if_queue_paused()
            do_transfer(tid, parsed, chat_id)
        except Exception as exc:
            print(f"[队列] 任务异常: {exc}")
            update_task(tid, status="failed", error=str(exc))
        finally:
            TASK_QUEUE.task_done()
            with RUNTIME_LOCK:
                if RUNTIME_STATE["current_task_id"] == tid:
                    RUNTIME_STATE["current_task_id"] = ""
                    RUNTIME_STATE["current_action"] = ""
            save_runtime_state()


def create_web_task(payload: dict[str, Any]) -> tuple[bool, str, dict[str, Any] | None]:
    url = str(payload.get("url") or "").strip()
    share_code = str(payload.get("share_code") or "").strip()
    extract_code = str(payload.get("extract_code") or "").strip()
    auto_extract = parse_bool(payload.get("auto_extract"))
    remark = str(payload.get("remark") or "").strip()
    save_path = str(payload.get("save_path") or DEFAULT_SAVE_PATH).strip() or DEFAULT_SAVE_PATH
    local_path = str(payload.get("local_path") or DEFAULT_LOCAL_PATH).strip() or DEFAULT_LOCAL_PATH

    parsed = parse_baidu_text(f"{url} pwd={share_code}" if share_code else url)
    if not parsed.get("url"):
        return False, "请输入有效的百度网盘分享链接", None
    if not share_code:
        share_code = parsed.get("share_code", "")

    task = TASK_STORE.create_task(
        url=parsed["url"],
        share_code=share_code,
        extract_code=extract_code,
        auto_extract=auto_extract,
        remark=remark,
        save_path=save_path,
        local_path=local_path,
    )
    return True, "已接收任务", task


def claim_next_task(worker_id: str) -> dict[str, Any] | None:
    return TASK_STORE.claim_next(worker_id=worker_id)


def agent_heartbeat(task_id: str, worker_id: str) -> None:
    TASK_STORE.heartbeat(task_id, worker_id=worker_id)


def agent_ping(payload: dict[str, Any]) -> None:
    TASK_STORE.update_agent(
        str(payload.get("worker_id") or "worker"),
        backend_healthy=bool(payload.get("backend_healthy")),
        backend_user_text=str(payload.get("backend_user_text") or ""),
    )


def agent_update_task(task_id: str, payload: dict[str, Any]) -> None:
    worker_id = str(payload.pop("worker_id", "") or "")
    if worker_id:
        TASK_STORE.heartbeat(task_id, worker_id=worker_id)
    TASK_STORE.update_task(task_id, **payload)


def agent_next_command(worker_id: str) -> dict[str, Any] | None:
    return TASK_STORE.claim_agent_command(worker_id)


def agent_finish_command(command_id: str, payload: dict[str, Any]) -> None:
    TASK_STORE.finish_agent_command(
        command_id,
        ok=bool(payload.get("ok")),
        result=payload.get("result") or {},
        error=str(payload.get("error") or ""),
    )


def task_counts(tasks: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"queued": 0, "claimed": 0, "running": 0, "completed": 0, "failed": 0, "cancelled": 0, "stale": 0}
    for task in tasks:
        status = task.get("status") or "queued"
        counts[status] = counts.get(status, 0) + 1
    return counts


def build_state_payload() -> dict[str, Any]:
    tasks = TASK_STORE.list_tasks()
    user = get_backend_user()
    settings = read_download_settings()
    with QR_LOCK:
        qr_state = dict(QR_LOGIN_STATE)
    with RUNTIME_LOCK:
        runtime = dict(RUNTIME_STATE)
    latest_agent = TASK_STORE.latest_agent()
    last_heartbeat = latest_agent.get("heartbeat_at", "") if latest_agent else max((task.get("heartbeat_at") or "" for task in tasks), default="")
    agent_online = False
    if last_heartbeat:
        try:
            heartbeat_ts = datetime.strptime(last_heartbeat, "%Y-%m-%d %H:%M:%S").timestamp()
            agent_online = time.time() - heartbeat_ts < 90
        except ValueError:
            agent_online = False
    latest_task = tasks[0] if tasks else None
    default_save_path = (latest_task or {}).get("save_path") or DEFAULT_SAVE_PATH
    default_local_path = (latest_task or {}).get("local_path") or DEFAULT_LOCAL_PATH
    return {
        "tasks": tasks,
        "queue_size": task_counts(tasks).get("queued", 0),
        "queue_paused": runtime["queue_paused"],
        "current_task_id": runtime["current_task_id"],
        "current_action": runtime["current_action"],
        "backend_healthy": latest_agent.get("backend_healthy") if latest_agent else check_backend(),
        "backend_user": user,
        "backend_user_text": latest_agent.get("backend_user_text") if latest_agent else describe_backend_user(user),
        "settings": settings,
        "qr_state": qr_state,
        "counts": task_counts(tasks),
        "agent_online": agent_online,
        "agent": latest_agent,
        "defaults": {"save_path": default_save_path, "local_path": default_local_path},
        "dashboard_url": DASHBOARD_PUBLIC_URL,
        "updated_at": datetime.now().strftime("%H:%M:%S"),
    }


def delete_web_task(task_id: str) -> tuple[bool, str]:
    return TASK_STORE.delete_task(task_id)


def start_dashboard() -> None:
    app = create_dashboard_app(
        build_state_payload=build_state_payload,
        parse_text=parse_baidu_text,
        create_web_task=create_web_task,
        delete_web_task=delete_web_task,
        claim_next_task=claim_next_task,
        agent_heartbeat=agent_heartbeat,
        agent_ping=agent_ping,
        agent_update_task=agent_update_task,
        agent_next_command=agent_next_command,
        agent_finish_command=agent_finish_command,
        generate_login_qrcode=generate_login_qrcode_and_store,
        poll_login_qrcode_status=poll_login_qrcode_status,
        get_backend_user=get_backend_user,
        logout_backend=logout_backend,
        list_netdisk_dirs=list_netdisk_directories,
        create_netdisk_dir=create_netdisk_directory,
        list_local_dirs=list_local_directories,
        create_local_dir=create_local_directory,
        web_password=WEB_PASSWORD,
        secret_key=WEB_SECRET_KEY,
        agent_token=AGENT_TOKEN,
    )
    if app is None:
        print("[控制台] 未安装 Flask，网页控制台不可用。可执行: python -m pip install -r requirements.txt")
        return
    import logging

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app.run(host="0.0.0.0", port=DASHBOARD_PORT, debug=False, use_reloader=False)


def remote_agent_request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    headers = kwargs.pop("headers", {})
    headers["X-Agent-Token"] = AGENT_TOKEN
    resp = requests.request(method, f"{AGENT_SERVER_URL}{path}", headers=headers, timeout=20, **kwargs)
    resp.raise_for_status()
    return resp.json()


def run_claimed_task(task: dict[str, Any]) -> None:
    global REMOTE_REPORT_TASK_ID
    parsed = {
        "url": task["url"],
        "password": task.get("share_code") or task.get("password") or "",
        "extract_code": task.get("extract_code") or "",
        "auto_extract": bool(task.get("auto_extract")),
        "remark": task.get("remark") or "",
        "save_path": task.get("save_path") or DEFAULT_SAVE_PATH,
        "local_path": task.get("local_path") or DEFAULT_LOCAL_PATH,
    }
    REMOTE_REPORT_TASK_ID = task["id"] if AGENT_SERVER_URL else ""
    try:
        update_task(task["id"], status="running", worker_id=AGENT_WORKER_ID)
        do_transfer(task["id"], parsed, None)
    finally:
        REMOTE_REPORT_TASK_ID = ""


def local_worker_loop() -> None:
    while True:
        user = get_backend_user()
        TASK_STORE.update_agent(
            AGENT_WORKER_ID,
            backend_healthy=check_backend(),
            backend_user_text=describe_backend_user(user),
        )
        task = TASK_STORE.claim_next(worker_id=AGENT_WORKER_ID)
        if not task:
            time.sleep(AGENT_POLL_INTERVAL)
            continue
        run_claimed_task(task)


def remote_worker_loop() -> None:
    while True:
        try:
            user = get_backend_user()
            flush_remote_status_updates()
            remote_agent_request(
                "POST",
                "/api/agent/ping",
                json={
                    "worker_id": AGENT_WORKER_ID,
                    "backend_healthy": check_backend(),
                    "backend_user_text": describe_backend_user(user),
                },
            )
            payload = remote_agent_request("GET", f"/api/agent/tasks/next?worker_id={AGENT_WORKER_ID}")
            task = payload.get("task")
            command_payload = remote_agent_request("GET", f"/api/agent/commands/next?worker_id={AGENT_WORKER_ID}")
            command = command_payload.get("command")
            if command:
                result: dict[str, Any] = {}
                ok = True
                error = ""
                try:
                    if command["command_type"] == "auth_generate_qrcode":
                        result = raw_generate_login_qrcode()
                    elif command["command_type"] == "auth_qrcode_status":
                        result = raw_poll_login_qrcode_status(
                            str((command.get("payload") or {}).get("sign") or ""),
                            int((command.get("payload") or {}).get("wait_timeout") or 8),
                        )
                    elif command["command_type"] == "auth_logout":
                        ok, message = raw_logout_backend()
                        result = {"ok": ok, "message": message}
                        error = "" if ok else message
                    elif command["command_type"] == "browse_netdisk_dirs":
                        result = list_netdisk_directories(
                            str((command.get("payload") or {}).get("path") or "/"),
                            page=int((command.get("payload") or {}).get("page") or 1),
                            page_size=int((command.get("payload") or {}).get("page_size") or 100),
                        )
                    elif command["command_type"] == "mkdir_netdisk_dir":
                        result = create_netdisk_directory(
                            str((command.get("payload") or {}).get("parent_path") or "/"),
                            str((command.get("payload") or {}).get("folder_name") or ""),
                        )
                    elif command["command_type"] == "browse_local_dirs":
                        result = list_local_directories(str((command.get("payload") or {}).get("path") or ""))
                    elif command["command_type"] == "mkdir_local_dir":
                        result = create_local_directory(
                            str((command.get("payload") or {}).get("parent_path") or ""),
                            str((command.get("payload") or {}).get("folder_name") or ""),
                        )
                    else:
                        ok = False
                        error = f"unknown command type: {command['command_type']}"
                except Exception as exc:
                    ok = False
                    error = str(exc)
                remote_agent_request(
                    "POST",
                    f"/api/agent/commands/{command['id']}/result",
                    json={"ok": ok, "result": result, "error": error},
                )
            if not task:
                time.sleep(AGENT_COMMAND_POLL_INTERVAL)
                continue
            remote_agent_request("POST", f"/api/agent/tasks/{task['id']}/heartbeat", json={"worker_id": AGENT_WORKER_ID})
            run_claimed_task(task)
        except Exception as exc:
            print(f"[Agent] 拉取/执行任务失败: {exc}")
            time.sleep(AGENT_COMMAND_POLL_INTERVAL)


def main() -> None:
    if ENABLE_TG_BOT:
        load_tasks()
    load_runtime_state()

    print("=" * 60)
    print("百度网盘任务中心启动")
    print("=" * 60)
    print(f"运行角色: {APP_ROLE}")
    print(f"TG提交入口: {'启用' if ENABLE_TG_BOT else '停用'}")
    print(f"默认网盘路径: {DEFAULT_SAVE_PATH}")
    print(f"默认本地路径: {DEFAULT_LOCAL_PATH}")
    print(f"后端地址: {BACKEND_URL}")
    print(f"任务数据库: {TASK_DB_FILE}")
    if FLASK_AVAILABLE:
        print(f"控制台地址: {DASHBOARD_PUBLIC_URL}")
    else:
        print("控制台地址: Flask 未安装，网页控制台当前不可用")
    print("=" * 60)
    print("等待网页提交或下载主机拉取任务... (Ctrl+C 停止)\n")

    if APP_ROLE in ("all", "server"):
        threading.Thread(target=start_dashboard, daemon=True).start()
    if APP_ROLE in ("all", "worker"):
        worker_target = remote_worker_loop if AGENT_SERVER_URL else local_worker_loop
        threading.Thread(target=worker_target, daemon=True).start()
    if ENABLE_TG_BOT:
        threading.Thread(target=queue_worker, daemon=True).start()

    if ENABLE_TG_BOT:
        try:
            send_tg_safe(
                MY_USER_ID,
                "🤖 Bot 已启动，等待接收百度网盘链接...",
                markdown=False,
                reply_markup=main_menu_markup(),
            )
        except Exception:
            pass

    if not ENABLE_TG_BOT:
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            print("\n任务中心已停止")
        return

    last_update_id = load_state()
    while True:
        try:
            updates = get_updates(last_update_id + 1)
            for update in updates:
                update_id = update.get("update_id", 0)
                last_update_id = max(last_update_id, update_id)
                message = update.get("message")
                if message:
                    process_message(message)
            if updates:
                save_state(last_update_id)
            time.sleep(POLL_INTERVAL)
        except KeyboardInterrupt:
            print("\n👋 Bot 已停止")
            save_state(last_update_id)
            break
        except Exception as exc:
            print(f"[异常] {exc}")
            time.sleep(5)
