#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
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
    check_backend,
    clear_completed_downloads,
    clear_failed_downloads,
    describe_backend_user,
    extract_data_url_bytes,
    generate_login_qrcode,
    get_backend_user,
    get_updates,
    load_state,
    logout_backend,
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
)
from dashboard import FLASK_AVAILABLE, create_dashboard_app
from extractor import maybe_extract_archives

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8:replace")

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
    data = generate_login_qrcode()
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
        send_tg_safe(chat_id, f"❌ {msg}", markdown=False)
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
        send_tg_safe(chat_id, f"❌ 转存失败\n`{err}`")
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
            send_tg_safe(chat_id, f"❌ {file_name} 超时", markdown=False)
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
                    update_task(tid, status="转存失败", error=err)
                    notify(f"❌ {file_name} 转存失败", err)
                    send_tg_safe(chat_id, f"❌ *{file_name}* 转存失败\n`{err}`")
                    return

                ids = data.get("download_task_ids", [])
                if ids and not download_task_id:
                    raw_id = ids[0]
                    download_task_id = raw_id.split(":", 1)[-1] if ":" in raw_id else raw_id
                    update_task(tid, status="下载中", downloading=True, notify_downloading=True, _dl_task_id=download_task_id)
                    notify(f"⏬ {file_name} 正在下载", f"保存到: {local_path}\n时间: {started_clock:%H:%M:%S}")
                    send_tg_safe(chat_id, f"⏬ *{file_name}* 正在下载\n保存到: `{local_path}`")

                if status == "completed" and not ids and not download_task_id:
                    elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                    update_task(tid, status="已完成", elapsed=elapsed_str, download_done=False, notify_done=False)
                    notify(f"✅ {file_name} 转存完成", f"已保存到网盘: {save_path}\n耗时: {elapsed_str}")
                    send_tg_safe(chat_id, f"✅ *{file_name}* 转存完成\n耗时: {elapsed_str}")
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
                            update_task(tid, status="下载失败", error=err)
                            notify(f"❌ {file_name} 下载失败", err)
                            send_tg_safe(chat_id, f"❌ *{file_name}* 下载失败\n`{err}`")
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
                                update_task=update_task,
                                tid=tid,
                                file_name=file_name,
                                local_path=local_path,
                                extract_code=extract_code,
                                task_started_at=task_started_at,
                            )
                            update_task(tid, status="已完成", download_done=True, notify_done=True, elapsed=elapsed_str)

                            if extraction["status"] == "已解压":
                                notify(f"✅ {file_name} 下载并解压完成", f"保存位置: {local_path}\n解压目录: {extraction['target']}\n耗时: {elapsed_str}")
                                send_tg_safe(chat_id, f"✅ *{file_name}* 下载并解压完成\n解压到: `{extraction['target']}`\n耗时: {elapsed_str}")
                            elif extraction["status"] in ("解压失败", "部分解压失败"):
                                notify(f"⚠️ {file_name} 下载完成，但解压异常", f"保存位置: {local_path}\n状态: {extraction['status']}\n错误: {extraction['error']}")
                                send_tg_safe(chat_id, f"⚠️ *{file_name}* 下载完成，但自动解压异常\n状态: `{extraction['status']}`\n错误: `{extraction['error']}`")
                            else:
                                notify(f"✅ {file_name} 下载完成", f"保存位置: {local_path}\n耗时: {elapsed_str}\n完成时间: {datetime.now():%H:%M:%S}")
                                send_tg_safe(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
                            return
                    else:
                        tr_resp = backend_api("GET", f"/transfers/{task_id}", timeout=10)
                        if tr_resp.status_code == 200:
                            tr_data = tr_resp.json().get("data", {})
                            if tr_data.get("status") == "completed" and not download_notified:
                                download_notified = True
                                elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                                extraction = maybe_extract_archives(
                                    update_task=update_task,
                                    tid=tid,
                                    file_name=file_name,
                                    local_path=local_path,
                                    extract_code=extract_code,
                                    task_started_at=task_started_at,
                                )
                                update_task(tid, status="已完成", download_done=True, notify_done=True, elapsed=elapsed_str)
                                if extraction["status"] == "已解压":
                                    send_tg_safe(chat_id, f"✅ *{file_name}* 下载并解压完成\n解压到: `{extraction['target']}`\n耗时: {elapsed_str}")
                                elif extraction["status"] in ("解压失败", "部分解压失败"):
                                    send_tg_safe(chat_id, f"⚠️ *{file_name}* 下载完成，但自动解压异常\n状态: `{extraction['status']}`\n错误: `{extraction['error']}`")
                                else:
                                    send_tg_safe(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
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


def start_dashboard() -> None:
    app = create_dashboard_app(
        build_state_payload=build_state_payload,
        generate_login_qrcode=generate_login_qrcode_and_store,
        poll_login_qrcode_status=poll_login_qrcode_status,
        get_backend_user=get_backend_user,
        logout_backend=logout_backend,
        send_login_qrcode_to_tg=send_login_qrcode_to_tg,
        pause_all=pause_all_downloads,
        resume_all=resume_all_downloads,
        clear_completed=clear_completed_downloads,
        clear_failed=clear_failed_downloads,
        save_settings=write_download_settings,
        queue_pause=queue_pause,
        queue_resume=queue_resume,
        tg_user_id=MY_USER_ID,
    )
    if app is None:
        print("[控制台] 未安装 Flask，网页控制台不可用。可执行: python -m pip install -r requirements.txt")
        return
    import logging

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app.run(host="0.0.0.0", port=DASHBOARD_PORT, debug=False, use_reloader=False)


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
        send_tg_safe(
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
