#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
百度网盘 TG Bot - 一体化脚本
功能：
1. 监听 Telegram 消息，自动转存 + 下载
2. 通过 TG / Web 页面辅助二维码登录
3. 提供 TG 菜单和 Web 控制台
4. 下载完成后自动尝试解压压缩包
"""
from __future__ import annotations

import base64
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

try:
    from flask import Flask, jsonify, render_template_string, request

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    Flask = None  # type: ignore[assignment]
    jsonify = render_template_string = request = None  # type: ignore[assignment]
    FLASK_AVAILABLE = False

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8:replace")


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
BACKEND_CONFIG_FILE = BACKEND_DIR / "config" / "app.toml"
STATE_FILE = SCRIPT_DIR / ".tg_bot_state.json"
TASKS_FILE = SCRIPT_DIR / ".tg_bot_tasks.json"
BOT_RUNTIME_FILE = SCRIPT_DIR / ".bot_runtime.json"

# ========== 配置 ==========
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
ARCHIVE_EXTENSIONS = (
    ".zip",
    ".rar",
    ".7z",
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.bz2",
    ".tbz2",
    ".tar.xz",
    ".txz",
)

# ========== 运行时状态 ==========
TASKS: dict[str, dict[str, Any]] = {}
TASKS_LOCK = threading.Lock()
TASK_QUEUE: queue.Queue[tuple[str, dict[str, Any], int]] = queue.Queue()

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


def new_task(url: str, password: str, extract_code: str, save_path: str, local_path: str) -> str:
    tid = str(int(time.time() * 1000))[-8:]
    with TASKS_LOCK:
        TASKS[tid] = {
            "id": tid,
            "url": url,
            "password": password,
            "extract_code": extract_code,
            "save_path": save_path,
            "local_path": local_path,
            "file_name": "",
            "status": "等待中",
            "bot_received": True,
            "transfer_status": "",
            "downloading": False,
            "notify_downloading": False,
            "download_done": False,
            "notify_done": False,
            "extract_status": "未处理",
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
    with TASKS_LOCK:
        if tid not in TASKS:
            return
        TASKS[tid].update(kwargs)
        TASKS[tid]["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _save_tasks_file()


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
    try:
        requests.post(
            f"{TELEGRAM_API}/sendMessage",
            json=payload,
            timeout=15,
            proxies=TG_PROXIES,
        )
    except Exception as exc:
        print(f"[TG] 发送失败: {exc}")


def send_tg_photo(chat_id: int, image_bytes: bytes, caption: str = "") -> None:
    try:
        requests.post(
            f"{TELEGRAM_API}/sendPhoto",
            data={"chat_id": chat_id, "caption": caption},
            files={"photo": ("login_qr.png", image_bytes, "image/png")},
            timeout=30,
            proxies=TG_PROXIES,
        )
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
    data = payload.get("data") or {}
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


def poll_login_qrcode_status(sign: str | None = None, wait_timeout: int = 8) -> dict[str, Any]:
    with QR_LOCK:
        sign = sign or QR_LOGIN_STATE.get("sign", "")
    if not sign:
        return {"ok": False, "message": "当前没有可用的登录二维码"}

    try:
        resp = backend_api("GET", "/auth/qrcode/status", params={"sign": sign}, timeout=wait_timeout)
        payload = resp.json()
        with QR_LOCK:
            QR_LOGIN_STATE["last_payload"] = payload
            QR_LOGIN_STATE["last_status"] = "状态已更新"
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


def parse_baidu_link(text: str) -> dict[str, Any] | None:
    url_match = re.search(r"https?://pan\.baidu\.com/s/[\w\-\?=&]+", text)
    if not url_match:
        return None
    url = url_match.group(0).strip()

    pwd_in_url = re.search(r"[?&]pwd=([a-zA-Z0-9]+)", url)
    password = pwd_in_url.group(1) if pwd_in_url else None

    if not password:
        for pattern in [
            r"提取码[：:]\s*([a-zA-Z0-9]{4})",
            r"pwd=([a-zA-Z0-9]{4})",
            r"密码[：:]\s*([a-zA-Z0-9]{4})",
        ]:
            match = re.search(pattern, text)
            if match:
                password = match.group(1)
                break

    if not password:
        text_no_url = text.replace(url_match.group(0), "")
        match = re.search(r"\b([a-zA-Z0-9]{4})\b", text_no_url)
        if match:
            password = match.group(1)

    url_clean = re.sub(r"[?&]pwd=[a-zA-Z0-9]+", "", url).rstrip("?&")

    save_path = DEFAULT_SAVE_PATH
    match = re.search(r"保存到[：:]\s*(\S+)", text)
    if match:
        save_path = match.group(1)

    local_path = DEFAULT_LOCAL_PATH
    match = re.search(r"本地[：:]\s*(\S+)", text)
    if match:
        local_path = match.group(1)

    extract_code = ""
    match = re.search(r"\{([^}]+)\}", text)
    if match:
        extract_code = match.group(1).strip()
    else:
        match = re.search(r"(?:解压码|压缩密码|解压密码)[：:]\s*(\S+)", text)
        if match:
            extract_code = match.group(1).strip()

    return {
        "url": url_clean,
        "password": password or "",
        "extract_code": extract_code,
        "save_path": save_path,
        "local_path": local_path,
    }


def is_archive(path: Path) -> bool:
    lower = path.name.lower()
    return any(lower.endswith(ext) for ext in ARCHIVE_EXTENSIONS)


def archive_output_dir(archive_path: Path) -> Path:
    name = archive_path.name
    for ext in sorted(ARCHIVE_EXTENSIONS, key=len, reverse=True):
        if name.lower().endswith(ext):
            return archive_path.parent / f"{name[:-len(ext)]}_extracted"
    return archive_path.parent / f"{archive_path.stem}_extracted"


def find_archive_candidates(local_path: str, file_name: str, task_started_at: float) -> list[Path]:
    base = Path(local_path)
    candidates: list[Path] = []
    explicit = Path(local_path) / file_name if file_name else None

    if explicit and explicit.exists():
        if explicit.is_file() and is_archive(explicit):
            candidates.append(explicit)
        elif explicit.is_dir():
            for file in explicit.rglob("*"):
                if file.is_file() and is_archive(file):
                    candidates.append(file)

    if base.exists():
        if base.is_file() and is_archive(base):
            candidates.append(base)
        elif base.is_dir():
            for file in base.rglob("*"):
                if not file.is_file() or not is_archive(file):
                    continue
                try:
                    mtime = file.stat().st_mtime
                except OSError:
                    continue
                if mtime >= task_started_at - 3600:
                    candidates.append(file)

    dedup: list[Path] = []
    seen = set()
    for item in sorted(candidates, key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
        key = str(item.resolve())
        if key not in seen:
            seen.add(key)
            dedup.append(item)
    return dedup


def find_extractor() -> str | None:
    for name in ("7z", "7zz", "7za"):
        found = shutil.which(name)
        if found:
            return found

    windows_candidates = [
        Path(r"C:\Program Files\7-Zip\7z.exe"),
        Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
    ]
    for candidate in windows_candidates:
        if candidate.exists():
            return str(candidate)
    return None


def extract_data_url_bytes(data_url: str) -> bytes:
    if "," not in data_url:
        raise ValueError("二维码数据格式不正确")
    _, encoded = data_url.split(",", 1)
    return base64.b64decode(encoded)


def maybe_extract_archives(
    tid: str,
    *,
    file_name: str,
    local_path: str,
    extract_code: str,
    task_started_at: float,
) -> dict[str, Any]:
    archives = find_archive_candidates(local_path, file_name, task_started_at)
    if not archives:
        result = {"status": "无压缩包", "target": "", "error": "", "archives": []}
        update_task(tid, extract_status=result["status"], archive_files=result["archives"])
        return result

    extractor = find_extractor()
    archive_names = [str(p) for p in archives]
    if not extractor:
        msg = "未找到 7z/7zz/7za，无法自动解压"
        result = {"status": "解压失败", "target": "", "error": msg, "archives": archive_names}
        update_task(tid, extract_status=result["status"], extract_error=msg, archive_files=archive_names)
        return result

    extracted_targets: list[str] = []
    errors: list[str] = []
    for archive in archives:
        target_dir = archive_output_dir(archive)
        target_dir.mkdir(parents=True, exist_ok=True)
        cmd = [extractor, "x", str(archive), "-y", f"-o{target_dir}"]
        if extract_code:
            cmd.append(f"-p{extract_code}")

        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if proc.returncode == 0:
            extracted_targets.append(str(target_dir))
        else:
            errors.append(f"{archive.name}: {combined.strip()[:300] or '未知错误'}")

    if errors and not extracted_targets:
        result = {
            "status": "解压失败",
            "target": "",
            "error": " | ".join(errors)[:500],
            "archives": archive_names,
        }
    elif errors:
        result = {
            "status": "部分解压失败",
            "target": "；".join(extracted_targets),
            "error": " | ".join(errors)[:500],
            "archives": archive_names,
        }
    else:
        result = {
            "status": "已解压",
            "target": "；".join(extracted_targets),
            "error": "",
            "archives": archive_names,
        }

    update_task(
        tid,
        extract_status=result["status"],
        extract_target=result["target"],
        extract_error=result["error"],
        archive_files=result["archives"],
    )
    return result


def describe_backend_user(user: dict[str, Any] | None) -> str:
    if not user:
        return "未登录"
    vip_map = {0: "普通用户", 1: "SVIP", 2: "SVIP"}
    nickname = user.get("nickname") or user.get("username") or "未知用户"
    return f"{nickname} · {vip_map.get(user.get('vip_type'), '已登录')}"


def send_login_qrcode_to_tg(chat_id: int) -> tuple[bool, str]:
    if not check_backend():
        return False, "后端未启动，无法生成登录二维码"
    data = generate_login_qrcode()
    image_bytes = extract_data_url_bytes(data.get("image_base64", ""))
    send_tg_photo(
        chat_id,
        image_bytes,
        caption=(
            "请使用百度网盘 APP 扫码登录。\n"
            "扫码后如果未自动生效，可点击“🔐 登录状态”或“🖼 获取登录二维码”再次检查。"
        ),
    )
    return True, "二维码已发送到当前 TG 对话"


def system_status_text() -> str:
    user = get_backend_user()
    settings = read_download_settings()
    status = [
        "📊 系统状态",
        f"后端: {'在线' if check_backend() else '离线'}",
        f"登录: {describe_backend_user(user)}",
        f"队列: {'已暂停' if is_queue_paused() else '运行中'}",
        f"待处理任务: {TASK_QUEUE.qsize()}",
        f"下载线程: {settings.get('max_global_threads')}",
        f"同时下载文件数: {settings.get('max_concurrent_tasks')}",
        f"下载目录: {settings.get('download_dir')}",
        f"控制台: {DASHBOARD_PUBLIC_URL}",
    ]
    return "\n".join(status)


def handle_settings_command(text: str, chat_id: int) -> bool:
    with USER_STATE_LOCK:
        awaiting = USER_STATE["awaiting_settings"]
    if text == "⚙️ 下载设置":
        settings = read_download_settings()
        with USER_STATE_LOCK:
            USER_STATE["awaiting_settings"] = True
            USER_STATE["pending_threads"] = settings.get("max_global_threads")
            USER_STATE["pending_concurrent"] = settings.get("max_concurrent_tasks")
        send_tg(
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
        send_tg(chat_id, "已返回主菜单。", reply_markup=main_menu_markup())
        return True

    match_threads = re.fullmatch(r"线程\s+(\d+)", text.strip())
    if match_threads:
        with USER_STATE_LOCK:
            USER_STATE["pending_threads"] = int(match_threads.group(1))
            pending_concurrent = USER_STATE["pending_concurrent"]
        send_tg(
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
        send_tg(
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
            send_tg(
                chat_id,
                f"✅ {message}\n线程数: `{threads}`\n同时下载文件数: `{concurrent}`",
                reply_markup=main_menu_markup(),
            )
        else:
            send_tg(chat_id, f"❌ {message}", reply_markup=settings_menu_markup())
        return True

    return False


def handle_menu_command(text: str, chat_id: int) -> bool:
    if handle_settings_command(text, chat_id):
        return True

    if text in ("/start", "/help", "❓ 帮助"):
        send_tg(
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
        ok, message = send_login_qrcode_to_tg(chat_id)
        send_tg(chat_id, ("✅ " if ok else "❌ ") + message, markdown=False, reply_markup=main_menu_markup())
        return True

    if text == "🔐 登录状态":
        qr_state = poll_login_qrcode_status(wait_timeout=5)
        user = get_backend_user()
        if user:
            send_tg(
                chat_id,
                f"✅ 当前已登录: *{user.get('nickname') or user.get('username') or '未知用户'}*",
                reply_markup=main_menu_markup(),
            )
        elif qr_state.get("pending"):
            send_tg(chat_id, "⌛ 二维码仍在等待扫码或确认。", markdown=False, reply_markup=main_menu_markup())
        else:
            send_tg(chat_id, "⚠️ 当前未登录百度网盘。", markdown=False, reply_markup=main_menu_markup())
        return True

    if text == "🚪 退出登录":
        ok, message = logout_backend()
        send_tg(chat_id, ("✅ " if ok else "❌ ") + message, markdown=False, reply_markup=main_menu_markup())
        return True

    if text == "⏸ 暂停全部任务":
        queue_pause()
        ok, message = pause_all_downloads()
        suffix = f"下载器: {'已暂停' if ok else '暂停失败'}"
        send_tg(chat_id, f"⏸ 已暂停任务队列。\n{suffix}\n{message}", markdown=False, reply_markup=main_menu_markup())
        return True

    if text == "▶️ 恢复全部任务":
        queue_resume()
        ok, message = resume_all_downloads()
        suffix = f"下载器: {'已恢复' if ok else '恢复失败'}"
        send_tg(chat_id, f"▶️ 已恢复任务队列。\n{suffix}\n{message}", markdown=False, reply_markup=main_menu_markup())
        return True

    if text == "📊 系统状态":
        send_tg(chat_id, system_status_text(), markdown=False, reply_markup=main_menu_markup())
        return True

    if text == "🌐 打开控制台":
        send_tg(chat_id, f"控制台地址：{DASHBOARD_PUBLIC_URL}", markdown=False, reply_markup=main_menu_markup())
        return True

    return False


def do_transfer(tid: str, parsed: dict[str, Any], chat_id: int) -> None:
    wait_if_queue_paused()

    url = parsed["url"]
    password = parsed["password"]
    extract_code = parsed.get("extract_code", "")
    save_path = parsed["save_path"]
    local_path = parsed["local_path"]
    task_started_at = time.time()
    started_clock = datetime.now()

    with RUNTIME_LOCK:
        RUNTIME_STATE["current_task_id"] = tid
        RUNTIME_STATE["current_action"] = "转存中"
    save_runtime_state()

    update_task(tid, status="转存中", transfer_status="提交中")
    print(f"\n{'=' * 60}")
    print(f"[{started_clock.strftime('%H:%M:%S')}] 开始处理任务 {tid}")
    print(f"  链接: {url}")
    print(f"  提取码: {password}")
    if extract_code:
        print(f"  解压码: {extract_code}")
    print(f"  网盘路径: {save_path}")
    print(f"  本地路径: {local_path}")
    print(f"{'=' * 60}")

    if not check_backend():
        msg = "后端服务未运行，请先启动 baidu-netdisk-rust.exe"
        update_task(tid, status="错误", error=msg)
        notify("❌ 转存失败", msg)
        send_tg(chat_id, f"❌ {msg}", markdown=False)
        return

    cmd = [str(SCRIPT_DIR / "cli_transfer.exe"), url, password, save_path]
    if local_path:
        cmd += ["--download", local_path]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(result.stdout.strip())

    if result.returncode != 0:
        err = result.stderr.strip() or result.stdout.strip() or "CLI 转存失败"
        update_task(tid, status="错误", error=err)
        notify("❌ 转存失败", f"链接: {url}\n错误: {err}")
        send_tg(chat_id, f"❌ 转存失败\n`{err}`")
        return

    task_id = None
    for line in result.stdout.splitlines():
        if "任务ID:" in line:
            task_id = line.split("任务ID:")[-1].strip()
            break
    if not task_id:
        update_task(tid, status="错误", error="未获取到任务ID")
        return

    update_task(tid, transfer_status="轮询中")
    transfer_url = f"{BACKEND_URL}/api/v1/transfers/{task_id}"
    file_name = save_path.split("/")[-1]
    download_task_id = None
    download_notified = False
    last_status = ""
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
        if elapsed > 1800:
            update_task(tid, status="超时", error="等待超过30分钟")
            notify(f"❌ {file_name} 超时", "等待超过30分钟")
            send_tg(chat_id, f"❌ {file_name} 超时", markdown=False)
            return

        try:
            resp = requests.get(transfer_url, timeout=10)
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                status = data.get("status", "")
                file_name = data.get("file_name") or file_name
                update_task(tid, file_name=file_name)

                if status != last_status:
                    zh = status_zh.get(status, status)
                    print(f"   状态: {zh}")
                    update_task(tid, transfer_status=zh)
                    last_status = status

                if status in ("failed", "transfer_failed"):
                    err = data.get("error", "转存失败")
                    update_task(tid, status="转存失败", error=err)
                    notify(f"❌ {file_name} 转存失败", err)
                    send_tg(chat_id, f"❌ *{file_name}* 转存失败\n`{err}`")
                    return

                ids = data.get("download_task_ids", [])
                if ids and not download_task_id:
                    raw_id = ids[0]
                    download_task_id = raw_id.split(":", 1)[-1] if ":" in raw_id else raw_id
                    update_task(
                        tid,
                        status="下载中",
                        downloading=True,
                        notify_downloading=True,
                        _dl_task_id=download_task_id,
                    )
                    notify(f"⏬ {file_name} 正在下载", f"保存到: {local_path}\n时间: {started_clock:%H:%M:%S}")
                    send_tg(chat_id, f"⏬ *{file_name}* 正在下载\n保存到: `{local_path}`")

                if status == "completed" and not ids and not download_task_id:
                    elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                    update_task(tid, status="已完成", elapsed=elapsed_str, download_done=False, notify_done=False)
                    notify(f"✅ {file_name} 转存完成", f"已保存到网盘: {save_path}\n耗时: {elapsed_str}")
                    send_tg(chat_id, f"✅ *{file_name}* 转存完成\n耗时: {elapsed_str}")
                    return
        except Exception as exc:
            print(f"[轮询异常-transfer] {exc}")

        if download_task_id:
            try:
                dl_resp = backend_api("GET", "/downloads", timeout=10)
                if dl_resp.status_code == 200:
                    dl_list = dl_resp.json().get("data", [])
                    group_tasks = [
                        t for t in dl_list
                        if t.get("group_id") == download_task_id or t.get("id") == download_task_id
                    ]
                    if group_tasks:
                        statuses = [t.get("status", "") for t in group_tasks]
                        if any(s in ("failed", "cancelled") for s in statuses):
                            err_task = next(
                                (t for t in group_tasks if t.get("status") in ("failed", "cancelled")),
                                group_tasks[0],
                            )
                            err = err_task.get("error", "下载失败")
                            update_task(tid, status="下载失败", error=err)
                            notify(f"❌ {file_name} 下载失败", err)
                            send_tg(chat_id, f"❌ *{file_name}* 下载失败\n`{err}`")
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
                            extraction = maybe_extract_archives(
                                tid,
                                file_name=file_name,
                                local_path=local_path,
                                extract_code=extract_code,
                                task_started_at=task_started_at,
                            )
                            update_task(
                                tid,
                                status="已完成",
                                download_done=True,
                                notify_done=True,
                                elapsed=elapsed_str,
                            )

                            if extraction["status"] == "已解压":
                                notify(
                                    f"✅ {file_name} 下载并解压完成",
                                    f"保存位置: {local_path}\n解压目录: {extraction['target']}\n耗时: {elapsed_str}",
                                )
                                send_tg(
                                    chat_id,
                                    f"✅ *{file_name}* 下载并解压完成\n解压到: `{extraction['target']}`\n耗时: {elapsed_str}",
                                )
                            elif extraction["status"] in ("解压失败", "部分解压失败"):
                                notify(
                                    f"⚠️ {file_name} 下载完成，但解压异常",
                                    f"保存位置: {local_path}\n状态: {extraction['status']}\n错误: {extraction['error']}",
                                )
                                send_tg(
                                    chat_id,
                                    f"⚠️ *{file_name}* 下载完成，但自动解压异常\n状态: `{extraction['status']}`\n错误: `{extraction['error']}`",
                                )
                            else:
                                notify(
                                    f"✅ {file_name} 下载完成",
                                    f"保存位置: {local_path}\n耗时: {elapsed_str}\n完成时间: {datetime.now():%H:%M:%S}",
                                )
                                send_tg(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
                            return

                    else:
                        tr_resp = requests.get(f"{BACKEND_URL}/api/v1/transfers/{task_id}", timeout=10)
                        if tr_resp.status_code == 200:
                            tr_data = tr_resp.json().get("data", {})
                            if tr_data.get("status") == "completed" and not download_notified:
                                download_notified = True
                                elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                                extraction = maybe_extract_archives(
                                    tid,
                                    file_name=file_name,
                                    local_path=local_path,
                                    extract_code=extract_code,
                                    task_started_at=task_started_at,
                                )
                                update_task(
                                    tid,
                                    status="已完成",
                                    download_done=True,
                                    notify_done=True,
                                    elapsed=elapsed_str,
                                )
                                if extraction["status"] == "已解压":
                                    send_tg(
                                        chat_id,
                                        f"✅ *{file_name}* 下载并解压完成\n解压到: `{extraction['target']}`\n耗时: {elapsed_str}",
                                    )
                                elif extraction["status"] in ("解压失败", "部分解压失败"):
                                    send_tg(
                                        chat_id,
                                        f"⚠️ *{file_name}* 下载完成，但自动解压异常\n状态: `{extraction['status']}`\n错误: `{extraction['error']}`",
                                    )
                                else:
                                    send_tg(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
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
        update_task(tid, status="待下载")
        queue_size = TASK_QUEUE.qsize()
        TASK_QUEUE.put((tid, parsed, chat_id))
        if queue_size == 0 and not is_queue_paused():
            send_tg(
                chat_id,
                (
                    "✅ 已收到，开始处理\n"
                    f"🔗 `{parsed['url']}`\n"
                    f"🔑 提取码: `{parsed['password']}`\n"
                    f"🗜️ 解压码: `{parsed.get('extract_code') or '-'} `"
                ),
            )
        else:
            send_tg(
                chat_id,
                (
                    f"📋 已加入队列（第{queue_size + 1}个）\n"
                    f"🔗 `{parsed['url']}`\n"
                    f"🔑 提取码: `{parsed['password']}`\n"
                    f"🗜️ 解压码: `{parsed.get('extract_code') or '-'} `"
                ),
            )
        return

    send_tg(chat_id, "❌ 未识别到百度网盘链接，发送 /help 查看格式。", markdown=False, reply_markup=main_menu_markup())


def queue_worker() -> None:
    while True:
        tid, parsed, chat_id = TASK_QUEUE.get()
        try:
            wait_if_queue_paused()
            do_transfer(tid, parsed, chat_id)
        except Exception as exc:
            print(f"[队列] 任务异常: {exc}")
            update_task(tid, status="错误", error=str(exc))
        finally:
            TASK_QUEUE.task_done()
            with RUNTIME_LOCK:
                if RUNTIME_STATE["current_task_id"] == tid:
                    RUNTIME_STATE["current_task_id"] = ""
                    RUNTIME_STATE["current_action"] = ""
            save_runtime_state()


def build_state_payload() -> dict[str, Any]:
    with TASKS_LOCK:
        tasks = [dict(item) for item in TASKS.values()]

    user = get_backend_user()
    settings = read_download_settings()
    with QR_LOCK:
        qr_state = dict(QR_LOGIN_STATE)
    with RUNTIME_LOCK:
        runtime = dict(RUNTIME_STATE)

    tasks.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return {
        "tasks": tasks,
        "queue_size": TASK_QUEUE.qsize(),
        "queue_paused": runtime["queue_paused"],
        "current_task_id": runtime["current_task_id"],
        "current_action": runtime["current_action"],
        "backend_healthy": check_backend(),
        "backend_user": user,
        "backend_user_text": describe_backend_user(user),
        "settings": settings,
        "qr_state": qr_state,
        "dashboard_url": DASHBOARD_PUBLIC_URL,
        "updated_at": datetime.now().strftime("%H:%M:%S"),
    }


DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Baidu Bot Console</title>
  <style>
    :root {
      --bg: #09101b;
      --bg2: #0f172a;
      --panel: rgba(15, 23, 42, 0.58);
      --line: rgba(255, 255, 255, 0.1);
      --text: #e5eefb;
      --sub: #9fb2cf;
      --mint: #6ee7b7;
      --blue: #7dd3fc;
      --rose: #fda4af;
      --violet: #c4b5fd;
      --amber: #fcd34d;
      --shadow: 0 24px 80px rgba(0, 0, 0, 0.35);
      --radius: 24px;
    }
    * { box-sizing: border-box; }
    html, body { margin: 0; min-height: 100%; font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; color: var(--text); }
    body {
      background:
        radial-gradient(circle at top left, rgba(56, 189, 248, 0.18), transparent 30%),
        radial-gradient(circle at top right, rgba(196, 181, 253, 0.18), transparent 28%),
        radial-gradient(circle at bottom left, rgba(110, 231, 183, 0.12), transparent 30%),
        linear-gradient(145deg, var(--bg) 0%, #111827 48%, var(--bg2) 100%);
      padding: 28px;
    }
    .shell {
      max-width: 1500px;
      margin: 0 auto;
      display: grid;
      gap: 22px;
    }
    .glass {
      background: var(--panel);
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      box-shadow: var(--shadow);
    }
    .hero {
      padding: 28px;
      display: grid;
      grid-template-columns: 2.2fr 1fr;
      gap: 18px;
    }
    .title {
      font-size: 34px;
      font-weight: 700;
      letter-spacing: 0.3px;
      margin-bottom: 10px;
    }
    .subtitle {
      color: var(--sub);
      font-size: 15px;
      line-height: 1.7;
      max-width: 760px;
    }
    .chips { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 18px; }
    .chip {
      padding: 10px 14px;
      border-radius: 999px;
      font-size: 13px;
      color: #dbeafe;
      border: 1px solid rgba(255,255,255,.08);
      background: rgba(255,255,255,.04);
    }
    .hero-side {
      border-left: 1px solid rgba(255,255,255,.08);
      padding-left: 18px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 14px;
    }
    .meta-label { color: var(--sub); font-size: 12px; text-transform: uppercase; letter-spacing: .12em; }
    .meta-value { font-size: 16px; font-weight: 600; }
    .stats {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 18px;
    }
    .stat-card { padding: 22px; }
    .stat-label { color: var(--sub); font-size: 13px; margin-bottom: 12px; }
    .stat-value { font-size: 34px; font-weight: 700; }
    .mint { color: var(--mint); }
    .blue { color: var(--blue); }
    .rose { color: var(--rose); }
    .violet { color: var(--violet); }
    .grid {
      display: grid;
      grid-template-columns: 1.05fr 1.15fr;
      gap: 22px;
      align-items: start;
    }
    .panel { padding: 22px; }
    .panel h2 {
      margin: 0 0 16px;
      font-size: 18px;
      font-weight: 700;
    }
    .toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }
    button {
      border: 0;
      border-radius: 14px;
      padding: 11px 16px;
      font-size: 14px;
      font-weight: 600;
      color: #eff6ff;
      cursor: pointer;
      transition: transform .16s ease, opacity .16s ease, background .16s ease;
      background: linear-gradient(135deg, rgba(96,165,250,.55), rgba(76, 29, 149, .55));
      box-shadow: 0 14px 30px rgba(15, 23, 42, .25);
    }
    button.secondary { background: rgba(255,255,255,.08); }
    button.warn { background: linear-gradient(135deg, rgba(251,191,36,.65), rgba(234,88,12,.6)); }
    button.danger { background: linear-gradient(135deg, rgba(251,113,133,.65), rgba(190,24,93,.6)); }
    button:hover { transform: translateY(-1px); opacity: .96; }
    .status-box {
      margin-top: 14px;
      padding: 14px 16px;
      border-radius: 18px;
      border: 1px solid rgba(255,255,255,.06);
      background: rgba(255,255,255,.03);
      color: var(--sub);
      font-size: 14px;
      line-height: 1.65;
      min-height: 72px;
      white-space: pre-wrap;
    }
    .qr-wrap {
      display: grid;
      grid-template-columns: 190px 1fr;
      gap: 18px;
      align-items: center;
    }
    .qr-box {
      width: 190px;
      height: 190px;
      border-radius: 24px;
      background: rgba(255,255,255,.06);
      border: 1px solid rgba(255,255,255,.08);
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }
    .qr-box img { width: 100%; height: 100%; object-fit: contain; background: white; }
    .qr-empty { color: var(--sub); font-size: 13px; text-align: center; padding: 20px; }
    .kv {
      display: grid;
      gap: 10px;
      margin-top: 8px;
    }
    .kv-row {
      display: grid;
      grid-template-columns: 120px 1fr;
      gap: 10px;
      align-items: start;
      font-size: 14px;
    }
    .kv-row .k { color: var(--sub); }
    .settings-form {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 14px;
      margin-top: 16px;
    }
    .field {
      padding: 14px;
      border-radius: 18px;
      background: rgba(255,255,255,.04);
      border: 1px solid rgba(255,255,255,.06);
    }
    .field label {
      display: block;
      color: var(--sub);
      font-size: 13px;
      margin-bottom: 8px;
    }
    .field input {
      width: 100%;
      border: none;
      outline: none;
      padding: 11px 12px;
      border-radius: 12px;
      background: rgba(255,255,255,.06);
      color: var(--text);
      font-size: 16px;
    }
    .tasks { display: grid; gap: 16px; }
    .task {
      padding: 18px;
      border-radius: 22px;
      border: 1px solid rgba(255,255,255,.08);
      background: rgba(255,255,255,.035);
    }
    .task-top {
      display: flex;
      gap: 12px;
      justify-content: space-between;
      align-items: start;
      margin-bottom: 14px;
    }
    .task-title { font-size: 18px; font-weight: 700; }
    .task-sub { color: var(--sub); font-size: 12px; margin-top: 6px; }
    .pill {
      border-radius: 999px;
      padding: 8px 12px;
      font-size: 12px;
      font-weight: 700;
      color: #fff;
      background: rgba(148,163,184,.2);
      white-space: nowrap;
    }
    .pill.done { background: rgba(34,197,94,.22); color: #86efac; }
    .pill.run { background: rgba(59,130,246,.22); color: #93c5fd; }
    .pill.err { background: rgba(244,63,94,.22); color: #fecdd3; }
    .pill.wait { background: rgba(148,163,184,.18); color: #cbd5e1; }
    .task-grid {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 12px;
      margin-bottom: 14px;
    }
    .mini {
      padding: 12px 14px;
      border-radius: 16px;
      background: rgba(255,255,255,.04);
      border: 1px solid rgba(255,255,255,.05);
    }
    .mini .k {
      color: var(--sub);
      font-size: 11px;
      letter-spacing: .08em;
      text-transform: uppercase;
      margin-bottom: 6px;
    }
    .mini .v {
      font-size: 13px;
      word-break: break-all;
      line-height: 1.5;
    }
    .progress {
      margin-top: 4px;
      border-top: 1px solid rgba(255,255,255,.06);
      padding-top: 14px;
    }
    .bar {
      width: 100%;
      height: 10px;
      border-radius: 999px;
      overflow: hidden;
      background: rgba(255,255,255,.08);
      margin-bottom: 10px;
    }
    .fill {
      height: 100%;
      background: linear-gradient(90deg, #67e8f9, #818cf8, #a78bfa);
      border-radius: 999px;
    }
    .progress-meta {
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      font-size: 13px;
      color: var(--sub);
    }
    .checks {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 14px;
    }
    .check {
      border-radius: 999px;
      padding: 8px 12px;
      font-size: 12px;
      background: rgba(255,255,255,.05);
      color: #b7c8df;
    }
    .check.ok { color: var(--mint); }
    .warn-box {
      margin-top: 14px;
      padding: 12px 14px;
      border-radius: 16px;
      background: rgba(244,63,94,.12);
      color: #fecdd3;
      font-size: 13px;
      line-height: 1.55;
      white-space: pre-wrap;
    }
    .empty {
      color: var(--sub);
      text-align: center;
      padding: 40px 12px;
      font-size: 14px;
    }
    @media (max-width: 1180px) {
      .hero, .grid { grid-template-columns: 1fr; }
      .hero-side { border-left: 0; padding-left: 0; border-top: 1px solid rgba(255,255,255,.08); padding-top: 18px; }
      .task-grid { grid-template-columns: repeat(2, 1fr); }
    }
    @media (max-width: 760px) {
      body { padding: 16px; }
      .stats, .settings-form, .task-grid, .qr-wrap { grid-template-columns: 1fr; }
      .title { font-size: 28px; }
      .qr-box { width: 100%; max-width: 260px; margin: 0 auto; }
      .kv-row { grid-template-columns: 1fr; }
      .task-top { flex-direction: column; }
    }
  </style>
</head>
<body>
  <div class="shell">
    <section class="hero glass">
      <div>
        <div class="title">Baidu Auto Console</div>
        <div class="subtitle">
          这是你的 TG 下载机器人控制台。这里会同时展示后端登录状态、二维码登录、下载并发设置、任务队列、自动解压结果，以及网页侧的一键控制能力。
        </div>
        <div class="chips" id="hero-chips"></div>
      </div>
      <div class="hero-side">
        <div>
          <div class="meta-label">控制台地址</div>
          <div class="meta-value" id="meta-url">-</div>
        </div>
        <div>
          <div class="meta-label">最近刷新</div>
          <div class="meta-value" id="meta-updated">-</div>
        </div>
        <div>
          <div class="meta-label">当前执行</div>
          <div class="meta-value" id="meta-current">空闲</div>
        </div>
      </div>
    </section>

    <section class="stats">
      <div class="stat-card glass"><div class="stat-label">总任务</div><div class="stat-value violet" id="stat-total">0</div></div>
      <div class="stat-card glass"><div class="stat-label">进行中 / 待下载</div><div class="stat-value blue" id="stat-running">0</div></div>
      <div class="stat-card glass"><div class="stat-label">已完成</div><div class="stat-value mint" id="stat-done">0</div></div>
      <div class="stat-card glass"><div class="stat-label">失败 / 超时</div><div class="stat-value rose" id="stat-error">0</div></div>
    </section>

    <section class="grid">
      <div class="panel glass">
        <h2>登录与控制</h2>
        <div class="toolbar">
          <button onclick="generateQr()">生成登录二维码</button>
          <button class="secondary" onclick="checkQrStatus()">检查扫码状态</button>
          <button class="secondary" onclick="sendQrToTelegram()">发到 Telegram</button>
          <button class="danger" onclick="logoutBackend()">退出登录</button>
        </div>
        <div class="status-box" id="auth-status">等待加载登录状态…</div>
        <div class="qr-wrap" style="margin-top:18px;">
          <div class="qr-box" id="qr-box"><div class="qr-empty">点击“生成登录二维码”</div></div>
          <div>
            <div class="kv">
              <div class="kv-row"><div class="k">当前登录状态</div><div id="user-text">-</div></div>
              <div class="kv-row"><div class="k">二维码 sign</div><div id="qr-sign">-</div></div>
              <div class="kv-row"><div class="k">二维码生成时间</div><div id="qr-time">-</div></div>
              <div class="kv-row"><div class="k">最近二维码状态</div><div id="qr-status">-</div></div>
            </div>
          </div>
        </div>
      </div>

      <div class="panel glass">
        <h2>任务队列与下载设置</h2>
        <div class="toolbar">
          <button class="warn" onclick="pauseAll()">暂停全部任务</button>
          <button onclick="resumeAll()">恢复全部任务</button>
          <button class="secondary" onclick="clearCompleted()">清理已完成</button>
          <button class="secondary" onclick="clearFailed()">清理失败</button>
        </div>
        <div class="status-box" id="queue-status">等待加载任务状态…</div>
        <div class="settings-form">
          <div class="field">
            <label>全局下载线程数</label>
            <input id="threads-input" type="number" min="1" max="32" />
          </div>
          <div class="field">
            <label>同时下载文件数</label>
            <input id="concurrent-input" type="number" min="1" max="16" />
          </div>
        </div>
        <div class="toolbar" style="margin-top:14px;">
          <button onclick="saveSettings()">保存下载设置</button>
        </div>
        <div class="status-box" id="settings-status">修改后会写入后端 app.toml。为避免中断当前任务，这里默认不强制重启后端。</div>
      </div>
    </section>

    <section class="panel glass">
      <h2>任务明细</h2>
      <div class="tasks" id="task-list">
        <div class="empty">暂无任务，等待 TG 消息进入队列。</div>
      </div>
    </section>
  </div>

  <script>
    let latestState = null;

    function esc(v) {
      return String(v ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
    }
    function statusPill(status) {
      if (status === "已完成") return "pill done";
      if (["下载中", "转存中", "等待中", "待下载"].includes(status)) return "pill run";
      if (["错误", "转存失败", "下载失败", "超时"].includes(status)) return "pill err";
      return "pill wait";
    }
    function checkChip(ok, label) {
      return `<span class="check ${ok ? "ok" : ""}">${ok ? "✅" : "⬜"} ${esc(label)}</span>`;
    }
    function fmtSize(bytes) {
      const n = Number(bytes || 0);
      if (!n) return "0 B";
      const units = ["B", "KB", "MB", "GB", "TB"];
      const idx = Math.floor(Math.log(n) / Math.log(1024));
      return (n / Math.pow(1024, idx)).toFixed(2) + " " + units[idx];
    }
    function fmtSpeed(v) {
      const n = Number(v || 0);
      return n > 0 ? fmtSize(n) + "/s" : "0 B/s";
    }
    function fmtRemain(sec) {
      const s = Number(sec || 0);
      if (!s) return "-";
      if (s < 60) return `${s}秒`;
      if (s < 3600) return `${Math.floor(s / 60)}分${s % 60}秒`;
      return `${Math.floor(s / 3600)}时${Math.floor((s % 3600) / 60)}分`;
    }
    function renderHero(state) {
      const chips = [
        `后端：${state.backend_healthy ? "在线" : "离线"}`,
        `登录：${esc(state.backend_user_text)}`,
        `队列：${state.queue_paused ? "已暂停" : "运行中"}`,
        `待处理：${state.queue_size}`,
      ];
      document.getElementById("hero-chips").innerHTML = chips.map(v => `<span class="chip">${v}</span>`).join("");
      document.getElementById("meta-url").textContent = state.dashboard_url;
      document.getElementById("meta-updated").textContent = state.updated_at;
      document.getElementById("meta-current").textContent = state.current_task_id ? `${state.current_task_id} · ${state.current_action || "处理中"}` : "空闲";
    }
    function renderStats(tasks) {
      document.getElementById("stat-total").textContent = tasks.length;
      document.getElementById("stat-running").textContent = tasks.filter(t => ["下载中", "转存中", "等待中", "待下载"].includes(t.status)).length;
      document.getElementById("stat-done").textContent = tasks.filter(t => t.status === "已完成").length;
      document.getElementById("stat-error").textContent = tasks.filter(t => ["错误", "转存失败", "下载失败", "超时"].includes(t.status)).length;
    }
    function renderAuth(state) {
      document.getElementById("auth-status").textContent =
        `后端状态：${state.backend_healthy ? "在线" : "离线"}\n` +
        `百度登录：${state.backend_user_text}\n` +
        `提示：Docker 部署时可以直接打开 Web 页面扫码，也可以点“发到 Telegram”把二维码发到当前 Bot 对话。`;

      const qr = state.qr_state || {};
      document.getElementById("user-text").textContent = state.backend_user_text || "-";
      document.getElementById("qr-sign").textContent = qr.sign || "-";
      document.getElementById("qr-time").textContent = qr.created_at ? new Date(qr.created_at * 1000).toLocaleString("zh-CN") : "-";
      document.getElementById("qr-status").textContent = qr.last_status || "-";

      const qrBox = document.getElementById("qr-box");
      if (qr.image_base64) {
        qrBox.innerHTML = `<img alt="qr" src="${qr.image_base64}" />`;
      } else {
        qrBox.innerHTML = `<div class="qr-empty">点击“生成登录二维码”</div>`;
      }
    }
    function renderQueue(state) {
      const current = state.current_task_id ? `${state.current_task_id} · ${state.current_action || "处理中"}` : "空闲";
      document.getElementById("queue-status").textContent =
        `队列状态：${state.queue_paused ? "已暂停" : "运行中"}\n` +
        `排队任务数：${state.queue_size}\n` +
        `当前执行：${current}`;
      document.getElementById("threads-input").value = state.settings.max_global_threads ?? "";
      document.getElementById("concurrent-input").value = state.settings.max_concurrent_tasks ?? "";
    }
    function renderTasks(tasks) {
      const wrap = document.getElementById("task-list");
      if (!tasks.length) {
        wrap.innerHTML = `<div class="empty">暂无任务，等待 TG 消息进入队列。</div>`;
        return;
      }
      wrap.innerHTML = tasks.map(t => {
        const p = t.progress;
        return `
          <article class="task">
            <div class="task-top">
              <div>
                <div class="task-title">${esc(t.file_name || "（等待文件名）")}</div>
                <div class="task-sub">任务ID ${esc(t.id)} · 创建 ${esc(t.created_at)} · 更新 ${esc(t.updated_at)}${t.elapsed ? ` · 耗时 ${esc(t.elapsed)}` : ""}</div>
              </div>
              <div class="${statusPill(t.status)}">${esc(t.status)}</div>
            </div>

            <div class="task-grid">
              <div class="mini"><div class="k">分享链接</div><div class="v">${esc(t.url)}</div></div>
              <div class="mini"><div class="k">网盘保存目录</div><div class="v">${esc(t.save_path)}</div></div>
              <div class="mini"><div class="k">本地保存目录</div><div class="v">${esc(t.local_path)}</div></div>
              <div class="mini"><div class="k">提取码</div><div class="v">${esc(t.password || "-")}</div></div>
              <div class="mini"><div class="k">解压码</div><div class="v">${esc(t.extract_code || "-")}</div></div>
              <div class="mini"><div class="k">解压状态</div><div class="v">${esc(t.extract_status || "未处理")}${t.extract_target ? `<br><span style="color:#9fb2cf">${esc(t.extract_target)}</span>` : ""}</div></div>
            </div>

            ${p ? `
              <div class="progress">
                <div class="bar"><div class="fill" style="width:${Math.min(Number(p.percent || 0), 100)}%"></div></div>
                <div class="progress-meta">
                  <span>进度 ${Number(p.percent || 0).toFixed(1)}%</span>
                  <span>已下载 ${fmtSize(p.downloaded)}</span>
                  <span>总大小 ${fmtSize(p.total)}</span>
                  <span>速度 ${fmtSpeed(p.speed)}</span>
                  <span>剩余 ${fmtRemain(p.remaining_sec)}</span>
                  <span>文件数 ${p.file_count}</span>
                </div>
              </div>
            ` : ""}

            <div class="checks">
              ${checkChip(t.bot_received, "Bot 已收到")}
              ${checkChip(t.downloading, "正在下载")}
              ${checkChip(t.notify_downloading, "已推送下载中")}
              ${checkChip(t.download_done, "下载完成")}
              ${checkChip(t.notify_done, "已推送完成")}
            </div>

            ${(t.error || t.extract_error) ? `
              <div class="warn-box">${esc(t.error || t.extract_error)}</div>
            ` : ""}
          </article>
        `;
      }).join("");
    }
    async function fetchState() {
      const resp = await fetch("/api/state");
      latestState = await resp.json();
      renderHero(latestState);
      renderStats(latestState.tasks || []);
      renderAuth(latestState);
      renderQueue(latestState);
      renderTasks(latestState.tasks || []);
    }
    async function postJson(url, body) {
      const resp = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : "{}"
      });
      return await resp.json();
    }
    async function generateQr() {
      const data = await postJson("/api/auth/qrcode/generate");
      document.getElementById("auth-status").textContent = data.message || "二维码已生成";
      await fetchState();
    }
    async function checkQrStatus() {
      const sign = latestState?.qr_state?.sign;
      const resp = await fetch("/api/auth/qrcode/status" + (sign ? `?sign=${encodeURIComponent(sign)}` : ""));
      const data = await resp.json();
      document.getElementById("auth-status").textContent = data.message || JSON.stringify(data.payload || {}, null, 2);
      await fetchState();
    }
    async function sendQrToTelegram() {
      const data = await postJson("/api/actions/send-qrcode-to-tg");
      document.getElementById("auth-status").textContent = data.message || "已发送";
      await fetchState();
    }
    async function logoutBackend() {
      const data = await postJson("/api/auth/logout");
      document.getElementById("auth-status").textContent = data.message || "已退出登录";
      await fetchState();
    }
    async function pauseAll() {
      const data = await postJson("/api/actions/pause-all");
      document.getElementById("queue-status").textContent = data.message || "已暂停";
      await fetchState();
    }
    async function resumeAll() {
      const data = await postJson("/api/actions/resume-all");
      document.getElementById("queue-status").textContent = data.message || "已恢复";
      await fetchState();
    }
    async function clearCompleted() {
      const data = await postJson("/api/actions/clear-completed");
      document.getElementById("queue-status").textContent = data.message || "已清理";
      await fetchState();
    }
    async function clearFailed() {
      const data = await postJson("/api/actions/clear-failed");
      document.getElementById("queue-status").textContent = data.message || "已清理";
      await fetchState();
    }
    async function saveSettings() {
      const threads = Number(document.getElementById("threads-input").value || 0);
      const concurrent = Number(document.getElementById("concurrent-input").value || 0);
      const data = await postJson("/api/actions/settings", { max_global_threads: threads, max_concurrent_tasks: concurrent });
      document.getElementById("settings-status").textContent = data.message || "设置已保存";
      await fetchState();
    }
    fetchState();
    setInterval(fetchState, 4000);
  </script>
</body>
</html>
"""


flask_app = Flask(__name__) if FLASK_AVAILABLE else None


if FLASK_AVAILABLE:
    @flask_app.route("/")
    def dashboard() -> str:
        return render_template_string(DASHBOARD_HTML)


    @flask_app.route("/api/state")
    def api_state():
        return jsonify(build_state_payload())


    @flask_app.route("/api/auth/qrcode/generate", methods=["POST"])
    def api_auth_qrcode_generate():
        try:
            data = generate_login_qrcode()
            return jsonify({"ok": True, "message": "二维码已生成", "data": data})
        except Exception as exc:
            return jsonify({"ok": False, "message": f"生成二维码失败: {exc}"}), 500


    @flask_app.route("/api/auth/qrcode/status")
    def api_auth_qrcode_status():
        sign = request.args.get("sign") or None
        result = poll_login_qrcode_status(sign=sign, wait_timeout=6)
        user = get_backend_user()
        if user:
            result["message"] = f"当前已登录: {user.get('nickname') or user.get('username') or '未知用户'}"
        return jsonify(result)


    @flask_app.route("/api/auth/logout", methods=["POST"])
    def api_auth_logout():
        ok, message = logout_backend()
        return jsonify({"ok": ok, "message": message})


    @flask_app.route("/api/actions/send-qrcode-to-tg", methods=["POST"])
    def api_send_qrcode_to_tg():
        ok, message = send_login_qrcode_to_tg(MY_USER_ID)
        return jsonify({"ok": ok, "message": message})


    @flask_app.route("/api/actions/pause-all", methods=["POST"])
    def api_pause_all():
        queue_pause()
        ok, message = pause_all_downloads()
        return jsonify({"ok": ok, "message": f"任务队列已暂停。{message}"})


    @flask_app.route("/api/actions/resume-all", methods=["POST"])
    def api_resume_all():
        queue_resume()
        ok, message = resume_all_downloads()
        return jsonify({"ok": ok, "message": f"任务队列已恢复。{message}"})


    @flask_app.route("/api/actions/clear-completed", methods=["POST"])
    def api_clear_completed():
        ok, message = clear_completed_downloads()
        return jsonify({"ok": ok, "message": message})


    @flask_app.route("/api/actions/clear-failed", methods=["POST"])
    def api_clear_failed():
        ok, message = clear_failed_downloads()
        return jsonify({"ok": ok, "message": message})


    @flask_app.route("/api/actions/settings", methods=["POST"])
    def api_save_settings():
        payload = request.get_json(silent=True) or {}
        threads = payload.get("max_global_threads")
        concurrent = payload.get("max_concurrent_tasks")
        ok, message = write_download_settings(
            int(threads) if threads is not None else None,
            int(concurrent) if concurrent is not None else None,
        )
        return jsonify({"ok": ok, "message": message})


def start_dashboard() -> None:
    if not FLASK_AVAILABLE or flask_app is None:
        print("[控制台] 未安装 Flask，网页控制台不可用。可执行: py -m pip install flask requests")
        return
    import logging

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    flask_app.run(host="0.0.0.0", port=DASHBOARD_PORT, debug=False, use_reloader=False)


def main() -> None:
    load_tasks()
    load_runtime_state()

    print("=" * 60)
    print("百度网盘 TG Bot 启动")
    print("=" * 60)
    print(f"Bot Token: {BOT_TOKEN[:20]}...")
    print(f"只响应用户ID: {MY_USER_ID}")
    print(f"默认网盘路径: {DEFAULT_SAVE_PATH}")
    print(f"默认本地路径: {DEFAULT_LOCAL_PATH}")
    print(f"后端地址: {BACKEND_URL}")
    if FLASK_AVAILABLE:
        print(f"控制台地址: {DASHBOARD_PUBLIC_URL}")
    else:
        print("控制台地址: Flask 未安装，网页控制台当前不可用")
    print("=" * 60)
    print("等待消息中... (Ctrl+C 停止)\n")

    threading.Thread(target=start_dashboard, daemon=True).start()
    threading.Thread(target=queue_worker, daemon=True).start()

    try:
        send_tg(
            MY_USER_ID,
            "🤖 Bot 已启动，等待接收百度网盘链接...",
            markdown=False,
            reply_markup=main_menu_markup(),
        )
    except Exception:
        pass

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


if __name__ == "__main__":
    main()
