#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
百度网盘 TG Bot - 一体化脚本
功能：监听Telegram消息，自动转存+下载+手机通知
用法：py tg_bot.py
"""
import sys
import os
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8:replace")
import re
import json
import time
import uuid
import queue
import threading
import subprocess
import requests
from datetime import datetime
from flask import Flask, jsonify, render_template_string

# ========== 配置 ==========
BOT_TOKEN          = "8682934559:AAFa6zHFccTXW4jJgIj59c4OiEjIbcLsyLk"
MY_USER_ID         = 7140263320
POLL_INTERVAL      = 3
DEFAULT_SAVE_PATH  = "/TG自动转存"
DEFAULT_LOCAL_PATH = r"G:\baidu_auto_down"

PUSH_URL    = "https://push.showdoc.com.cn/server/api/push/70f6f32ae37b229aba454c32a74be9e01376350053"
BACKEND_URL = "http://127.0.0.1:18888"

# 代理配置（用于访问 Telegram API 和 ShowDoc，留空则不使用代理）
# Clash Verge 默认端口通常是 7897，如果不对请打开 Clash Verge -> 设置 -> 端口 查看
PROXY_HOST = "127.0.0.1"
PROXY_PORT = 7897  # 改成你 Clash Verge 里的实际端口
TG_PROXIES = {
    "http":  f"http://{PROXY_HOST}:{PROXY_PORT}",
    "https": f"http://{PROXY_HOST}:{PROXY_PORT}",
} if PROXY_PORT else None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CLI_TOOL   = os.path.join(SCRIPT_DIR, "cli_transfer.exe")
STATE_FILE = os.path.join(SCRIPT_DIR, ".tg_bot_state.json")
TASKS_FILE = os.path.join(SCRIPT_DIR, ".tg_bot_tasks.json")

TELEGRAM_API  = f"https://api.telegram.org/bot{BOT_TOKEN}"
DASHBOARD_PORT = 5000
# ==========================


# ========== 任务状态管理 ==========

TASKS: dict = {}          # task_id -> task_dict
TASKS_LOCK = threading.Lock()


def _save_tasks_file():
    """调用方需已持有 TASKS_LOCK，或在锁外复制后调用"""
    try:
        with open(TASKS_FILE, "w", encoding="utf-8") as f:
            json.dump(TASKS, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[任务持久化] 写入失败: {e}")


def load_tasks():
    """启动时从文件加载历史任务"""
    if not os.path.exists(TASKS_FILE):
        return
    try:
        with open(TASKS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        with TASKS_LOCK:
            TASKS.update(data)
        print(f"[任务持久化] 已加载 {len(data)} 条历史任务")
    except Exception as e:
        print(f"[任务持久化] 加载失败: {e}")


def new_task(url: str, password: str, extract_code: str, save_path: str, local_path: str) -> str:
    tid = str(uuid.uuid4())[:8]
    with TASKS_LOCK:
        TASKS[tid] = {
            "id":              tid,
            "url":             url,
            "password":        password,
            "extract_code":    extract_code,
            "save_path":       save_path,
            "local_path":      local_path,
            "file_name":       "",
            "status":          "等待中",
            "bot_received":    True,
            "transfer_status": "",
            "downloading":     False,
            "notify_downloading": False,
            "download_done":   False,
            "notify_done":     False,
            "error":           "",
            "elapsed":         "",
            "created_at":      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at":      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        _save_tasks_file()
    return tid


def update_task(tid: str, **kwargs):
    with TASKS_LOCK:
        if tid in TASKS:
            TASKS[tid].update(kwargs)
            TASKS[tid]["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _save_tasks_file()


# ---------- 状态持久化 ----------

def load_state() -> int:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f).get("last_update_id", 0)
        except Exception:
            pass
    return 0


def save_state(update_id: int):
    with open(STATE_FILE, "w") as f:
        json.dump({"last_update_id": update_id}, f)


# ---------- Telegram ----------

def send_tg(chat_id: int, text: str):
    try:
        requests.post(
            f"{TELEGRAM_API}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
            timeout=10,
            proxies=TG_PROXIES
        )
    except Exception as e:
        print(f"[TG] 发送失败: {e}")


def get_updates(offset: int) -> list:
    try:
        resp = requests.get(
            f"{TELEGRAM_API}/getUpdates",
            params={"offset": offset, "timeout": 30, "limit": 15},
            timeout=35,
            proxies=TG_PROXIES
        )
        if resp.status_code == 200 and resp.json().get("ok"):
            return resp.json().get("result", [])
    except Exception as e:
        print(f"[轮询] 失败: {e}")
    return []


# ---------- ShowDoc 推送 ----------

def notify(title: str, content: str):
    try:
        resp = requests.get(PUSH_URL, params={"title": title, "content": content}, timeout=10, proxies=TG_PROXIES)
        result = resp.json()
        if result.get("error_code") == 0:
            print(f"[通知] {title}")
        else:
            print(f"[通知] 失败: {result.get('error_message')}")
    except Exception as e:
        print(f"[通知] 异常: {e}")


# ---------- 后端 ----------

def check_backend() -> bool:
    try:
        return requests.get(f"{BACKEND_URL}/health", timeout=5).status_code == 200
    except Exception:
        return False


# ---------- 解析链接 ----------

def parse_baidu_link(text: str) -> dict | None:
    url_match = re.search(r'https?://pan\.baidu\.com/s/[\w\-\?=&]+', text)
    if not url_match:
        return None
    url = url_match.group(0).strip()

    pwd_in_url = re.search(r'[?&]pwd=([a-zA-Z0-9]+)', url)
    password = pwd_in_url.group(1) if pwd_in_url else None

    if not password:
        for pattern in [r'提取码[：:]\s*([a-zA-Z0-9]{4})', r'pwd=([a-zA-Z0-9]{4})', r'密码[：:]\s*([a-zA-Z0-9]{4})']:
            m = re.search(pattern, text)
            if m:
                password = m.group(1)
                break

    if not password:
        text_no_url = text.replace(url_match.group(0), "")
        m = re.search(r'\b([a-zA-Z0-9]{4})\b', text_no_url)
        if m:
            password = m.group(1)

    url_clean = re.sub(r'[?&]pwd=[a-zA-Z0-9]+', '', url).rstrip('?&')

    save_path = DEFAULT_SAVE_PATH
    m = re.search(r'保存到[：:]\s*(\S+)', text)
    if m:
        save_path = m.group(1)

    local_path = DEFAULT_LOCAL_PATH
    m = re.search(r'本地[：:]\s*(\S+)', text)
    if m:
        local_path = m.group(1)

    # 解压码：{xxx} 格式
    extract_code = ""
    m = re.search(r'\{([^}]+)\}', text)
    if m:
        extract_code = m.group(1).strip()

    return {"url": url_clean, "password": password or "", "extract_code": extract_code, "save_path": save_path, "local_path": local_path}


# ---------- 转存+下载+通知 ----------

def do_transfer(tid: str, parsed: dict, chat_id: int):
    url          = parsed["url"]
    password     = parsed["password"]
    extract_code = parsed.get("extract_code", "")
    save_path    = parsed["save_path"]
    local_path   = parsed["local_path"]
    start_time   = datetime.now().strftime("%H:%M:%S")

    update_task(tid, status="转存中", transfer_status="提交中")

    print(f"\n{'='*50}")
    print(f"[{start_time}] 开始处理: (dashboard_id={tid})")
    print(f"  链接: {url}")
    print(f"  提取码: {password}")
    if extract_code:
        print(f"  解压码: {extract_code}")
    print(f"  网盘路径: {save_path}")
    print(f"  本地路径: {local_path}")
    print(f"{'='*50}")

    # 1. 检查后端
    if not check_backend():
        msg = "后端服务未运行，请先启动 baidu-netdisk-rust.exe"
        print(f"[错误] {msg}")
        update_task(tid, status="错误", error=msg)
        notify("❌ 转存失败", msg)
        send_tg(chat_id, f"❌ {msg}")
        return

    update_task(tid, status="转存中", transfer_status="提交中")

    # 2. 调用 CLI 转存
    cmd = [CLI_TOOL, url, password, save_path]
    if local_path:
        cmd += ["--download", local_path]

    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(result.stdout.strip())

    if result.returncode != 0:
        err = result.stderr.strip() or result.stdout.strip()
        print(f"[错误] 转存失败: {err}")
        update_task(tid, status="错误", error=err)
        notify("❌ 转存失败", f"链接: {url}\n错误: {err}")
        send_tg(chat_id, f"❌ 转存失败\n`{err}`")
        return

    # 提取任务ID
    task_id = None
    for line in result.stdout.splitlines():
        if "任务ID:" in line:
            task_id = line.split("任务ID:")[-1].strip()
            break

    if not task_id:
        print("[错误] 未获取到任务ID")
        update_task(tid, status="错误", error="未获取到任务ID")
        return

    print(f"\n[任务ID] {task_id}")
    update_task(tid, transfer_status="轮询中")

    # 3. 轮询等待转存完成，得到下载任务ID后推送"正在下载"
    transfer_url = f"{BACKEND_URL}/api/v1/transfers/{task_id}"
    _start_ts = time.time()
    last_status = ""
    download_task_id = None
    file_name = save_path.split('/')[-1]
    download_notified = False

    status_zh = {
        "checking_share": "检查链接", "transferring": "转存中",
        "transferred": "转存完成", "downloading": "下载中",
        "completed": "完成", "failed": "失败", "transfer_failed": "转存失败",
    }

    while True:
        elapsed = int(time.time() - _start_ts)
        if elapsed > 1800:
            update_task(tid, status="超时", error="等待超过30分钟")
            notify(f"❌ {file_name} 超时", "等待超过30分钟")
            return

        try:
            resp = requests.get(transfer_url, timeout=10)
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                status = data.get("status", "")

                fn = data.get("file_name", "")
                if fn:
                    file_name = fn
                    update_task(tid, file_name=fn)

                if status != last_status:
                    zh = status_zh.get(status, status)
                    print(f"   状态: {zh}")
                    update_task(tid, transfer_status=zh)
                    last_status = status

                # 转存失败
                if status in ("failed", "transfer_failed"):
                    err = data.get("error", "转存失败")
                    print(f"[错误] {err}")
                    update_task(tid, status="转存失败", error=err)
                    notify(f"❌ {file_name} 转存失败", err)
                    send_tg(chat_id, f"❌ *{file_name}* 转存失败\n`{err}`")
                    return

                # 拿到下载任务ID → 推送"正在下载"
                ids = data.get("download_task_ids", [])
                if ids and not download_task_id:
                    raw_id = ids[0]
                    download_task_id = raw_id.split(":", 1)[-1] if ":" in raw_id else raw_id
                    is_group = ":" in raw_id
                    print(f"   下载任务ID: {download_task_id[:8]}... (group={is_group})")
                    update_task(tid, status="下载中", downloading=True, notify_downloading=True, _dl_task_id=download_task_id)
                    notify(
                        f"⏬ {file_name} 正在下载",
                        f"保存到: {local_path}\n时间: {start_time}"
                    )
                    send_tg(chat_id, f"⏬ *{file_name}* 正在下载\n保存到: `{local_path}`")

                # transfer 已完成且无下载任务（仅转存）→ 直接结束
                if status == "completed" and not ids and not download_task_id:
                    elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                    print(f"\n[完成] {file_name} 转存完成（无下载），耗时 {elapsed_str}")
                    update_task(tid, status="已完成", download_done=False, notify_done=False, elapsed=elapsed_str)
                    notify(f"✅ {file_name} 转存完成", f"已保存到网盘: {save_path}\n耗时: {elapsed_str}")
                    send_tg(chat_id, f"✅ *{file_name}* 转存完成\n耗时: {elapsed_str}")
                    return

        except Exception as e:
            print(f"[轮询异常-transfer] {e}")

        # 4. 如果有下载任务，轮询下载状态
        if download_task_id:
            try:
                dl_resp = requests.get(f"{BACKEND_URL}/api/v1/downloads", timeout=10)
                if dl_resp.status_code == 200:
                    dl_list = dl_resp.json().get("data", [])
                    group_tasks = [t for t in dl_list if t.get("group_id") == download_task_id or t.get("id") == download_task_id]

                    if group_tasks:
                        statuses = [t.get("status", "") for t in group_tasks]
                        if any(s in ("failed", "cancelled") for s in statuses):
                            err_task = next((t for t in group_tasks if t.get("status") in ("failed", "cancelled")), group_tasks[0])
                            err = err_task.get("error", "下载失败")
                            print(f"[错误] 下载失败: {err}")
                            update_task(tid, status="下载失败", error=err)
                            notify(f"❌ {file_name} 下载失败", err)
                            send_tg(chat_id, f"❌ *{file_name}* 下载失败\n`{err}`")
                            return

                        if all(s == "completed" for s in statuses) and not download_notified:
                            download_notified = True
                            elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                            print(f"\n[完成] {file_name} 下载完成，耗时 {elapsed_str}")
                            update_task(tid, status="已完成", download_done=True, notify_done=True, elapsed=elapsed_str)
                            notify(
                                f"✅ {file_name} 下载完成",
                                f"保存位置: {local_path}\n耗时: {elapsed_str}\n完成时间: {datetime.now().strftime('%H:%M:%S')}"
                            )
                            send_tg(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
                            return

                    else:
                        # group_tasks 为空：可能子任务已不在列表里，改查 transfer 状态兜底
                        tr_resp = requests.get(f"{BACKEND_URL}/api/v1/transfers/{task_id}", timeout=10)
                        if tr_resp.status_code == 200:
                            tr_data = tr_resp.json().get("data", {})
                            if tr_data.get("status") == "completed" and not download_notified:
                                download_notified = True
                                elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                                print(f"\n[完成-兜底] {file_name} 下载完成，耗时 {elapsed_str}")
                                update_task(tid, status="已完成", download_done=True, notify_done=True, elapsed=elapsed_str)
                                notify(
                                    f"✅ {file_name} 下载完成",
                                    f"保存位置: {local_path}\n耗时: {elapsed_str}\n完成时间: {datetime.now().strftime('%H:%M:%S')}"
                                )
                                send_tg(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
                                return

            except Exception as e:
                print(f"[轮询异常-download] {e}")

        time.sleep(3)


# ---------- 消息处理 ----------

def process_message(message: dict):
    chat_id = message.get("chat", {}).get("id")
    from_id = message.get("from", {}).get("id")
    text    = message.get("text", "")

    if from_id != MY_USER_ID:
        return

    print(f"[{datetime.now().strftime('%H:%M:%S')}] 收到: {text[:80]}")

    if text.strip() in ["/start", "/help"]:
        send_tg(chat_id,
            "🤖 *百度网盘自动转存Bot*\n\n"
            "直接粘贴百度分享链接即可\n\n"
            f"默认网盘路径: `{DEFAULT_SAVE_PATH}`\n"
            f"默认本地路径: `{DEFAULT_LOCAL_PATH}`\n\n"
            "可附加参数：\n"
            "`保存到:/我的资料`\n"
            "`本地:D:\\Downloads`"
        )
        return

    parsed = parse_baidu_link(text)
    if parsed:
        # 立即创建任务记录，状态"待下载"，Dashboard 马上可见
        tid = new_task(parsed["url"], parsed["password"], parsed.get("extract_code", ""),
                       parsed["save_path"], parsed["local_path"])
        update_task(tid, status="待下载")

        queue_size = TASK_QUEUE.qsize()
        TASK_QUEUE.put((tid, parsed, chat_id))
        if queue_size == 0:
            send_tg(chat_id,
                f"✅ 已收到，开始处理\n"
                f"🔗 `{parsed['url']}`\n"
                f"🔑 提取码: `{parsed['password']}`"
            )
        else:
            send_tg(chat_id,
                f"📋 已加入队列（第{queue_size + 1}个）\n"
                f"🔗 `{parsed['url']}`\n"
                f"🔑 提取码: `{parsed['password']}`"
            )
    else:
        send_tg(chat_id, "❌ 未识别到百度网盘链接\n发送 /help 查看格式")


# ---------- 任务队列 ----------

TASK_QUEUE: queue.Queue = queue.Queue()


def queue_worker():
    """串行处理队列中的任务，一条完成再处理下一条"""
    while True:
        tid, parsed, chat_id = TASK_QUEUE.get()
        try:
            do_transfer(tid, parsed, chat_id)
        except Exception as e:
            print(f"[队列] 任务异常: {e}")
        finally:
            TASK_QUEUE.task_done()
            remaining = TASK_QUEUE.qsize()
            if remaining > 0:
                print(f"[队列] 剩余 {remaining} 个任务待处理")


# ---------- Flask Dashboard ----------

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>百度网盘 Bot 状态监控</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0f1117; color: #e2e8f0; min-height: 100vh; }
  .header { background: #1a1d27; border-bottom: 1px solid #2d3148; padding: 16px 24px; display: flex; align-items: center; justify-content: space-between; }
  .header h1 { font-size: 18px; font-weight: 600; color: #a78bfa; }
  .header .meta { font-size: 12px; color: #64748b; }
  .refresh-dot { width: 8px; height: 8px; border-radius: 50%; background: #22c55e; display: inline-block; margin-right: 6px; animation: pulse 2s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.4} }
  .container { padding: 24px; max-width: 1400px; margin: 0 auto; }
  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 24px; }
  .stat-card { background: #1a1d27; border: 1px solid #2d3148; border-radius: 10px; padding: 16px; text-align: center; }
  .stat-card .num { font-size: 28px; font-weight: 700; }
  .stat-card .label { font-size: 12px; color: #64748b; margin-top: 4px; }
  .num-total { color: #a78bfa; }
  .num-running { color: #38bdf8; }
  .num-done { color: #22c55e; }
  .num-error { color: #f87171; }
  .section-title { font-size: 14px; color: #94a3b8; margin-bottom: 12px; font-weight: 500; letter-spacing: .5px; }
  .task-grid { display: flex; flex-direction: column; gap: 12px; }
  .task-card { background: #1a1d27; border: 1px solid #2d3148; border-radius: 12px; padding: 18px 20px; transition: border-color .2s; }
  .task-card:hover { border-color: #4f46e5; }
  .task-card.status-done { border-left: 3px solid #22c55e; }
  .task-card.status-running { border-left: 3px solid #38bdf8; }
  .task-card.status-error { border-left: 3px solid #f87171; }
  .task-card.status-wait { border-left: 3px solid #94a3b8; }
  .task-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
  .task-name { font-size: 15px; font-weight: 600; color: #e2e8f0; flex: 1; word-break: break-all; }
  .task-name .fname { color: #a78bfa; }
  .badge { display: inline-block; padding: 2px 10px; border-radius: 20px; font-size: 11px; font-weight: 600; white-space: nowrap; }
  .badge-done { background: #14532d; color: #4ade80; }
  .badge-running { background: #0c2a3e; color: #38bdf8; }
  .badge-error { background: #3f1414; color: #f87171; }
  .badge-wait { background: #1e2030; color: #94a3b8; }
  .task-info { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 8px; }
  .info-row { display: flex; flex-direction: column; gap: 2px; }
  .info-label { font-size: 10px; color: #64748b; text-transform: uppercase; letter-spacing: .5px; }
  .info-val { font-size: 12px; color: #cbd5e1; word-break: break-all; }
  .info-val.mono { font-family: monospace; }
  .checks { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; padding-top: 12px; border-top: 1px solid #2d3148; }
  .check { display: flex; align-items: center; gap: 5px; font-size: 12px; }
  .check .icon { font-size: 14px; }
  .check.ok { color: #4ade80; }
  .check.ng { color: #475569; }
  .error-box { margin-top: 10px; background: #3f1414; border-radius: 6px; padding: 8px 12px; font-size: 12px; color: #f87171; font-family: monospace; }
  .empty { text-align: center; padding: 60px; color: #475569; font-size: 14px; }
  .queue-badge { background: #2d1f52; color: #a78bfa; padding: 3px 10px; border-radius: 20px; font-size: 11px; font-weight: 600; }
  .time-info { font-size: 11px; color: #475569; margin-top: 4px; }
  .progress-wrap { margin-top: 12px; padding-top: 12px; border-top: 1px solid #2d3148; }
  .progress-bar-bg { background: #2d3148; border-radius: 4px; height: 8px; overflow: hidden; margin-bottom: 8px; }
  .progress-bar-fill { height: 100%; border-radius: 4px; background: linear-gradient(90deg, #3b82f6, #60a5fa); transition: width .5s ease; }
  .progress-bar-fill.done { background: linear-gradient(90deg, #16a34a, #4ade80); }
  .progress-meta { display: flex; gap: 20px; flex-wrap: wrap; font-size: 12px; color: #94a3b8; }
  .progress-meta .speed { color: #22c55e; font-weight: 600; }
  .progress-meta .pct { color: #e2e8f0; font-weight: 700; }
</style>
</head>
<body>
<div class="header">
  <h1>🤖 百度网盘 Bot 状态监控</h1>
  <div style="display:flex;align-items:center;gap:12px">
    <span id="queue-info" class="queue-badge">队列: 0</span>
    <span class="meta"><span class="refresh-dot"></span>每3秒自动刷新</span>
    <span class="meta" id="last-update"></span>
  </div>
</div>
<div class="container">
  <div class="stats">
    <div class="stat-card"><div class="num num-total" id="s-total">0</div><div class="label">总任务</div></div>
    <div class="stat-card"><div class="num num-running" id="s-running">0</div><div class="label">进行中/待下载</div></div>
    <div class="stat-card"><div class="num num-done" id="s-done">0</div><div class="label">已完成</div></div>
    <div class="stat-card"><div class="num num-error" id="s-error">0</div><div class="label">失败/错误</div></div>
  </div>
  <div class="section-title">任务列表（最新在前）</div>
  <div class="task-grid" id="task-grid">
    <div class="empty">暂无任务，等待 Bot 接收消息...</div>
  </div>
</div>
<script>
function statusClass(s) {
  if (s === '已完成') return 'done';
  if (['下载中','转存中','等待中'].includes(s)) return 'running';
  if (['错误','转存失败','下载失败','超时'].includes(s)) return 'error';
  if (s === '待下载') return 'wait';
  return 'wait';
}
function badgeClass(s) {
  const c = statusClass(s);
  return `badge badge-${c}`;
}
function chk(ok, label) {
  return `<div class="check ${ok?'ok':'ng'}"><span class="icon">${ok?'✅':'⬜'}</span>${label}</div>`;
}
function fmtSize(bytes) {
  if (bytes === 0) return '0 B';
  const units = ['B','KB','MB','GB','TB'];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return (bytes / Math.pow(1024, i)).toFixed(2) + ' ' + units[i];
}
function fmtSpeed(bps) {
  if (bps <= 0) return '0 B/s';
  return fmtSize(bps) + '/s';
}
function fmtRemaining(sec) {
  if (sec <= 0) return '-';
  if (sec < 60) return sec + '秒';
  if (sec < 3600) return Math.floor(sec/60) + '分' + (sec%60) + '秒';
  return Math.floor(sec/3600) + '时' + Math.floor((sec%3600)/60) + '分';
}
function renderProgress(p) {
  if (!p) return '';
  const pct = p.percent;
  const isDone = pct >= 100;
  return `<div class="progress-wrap">
    <div class="progress-bar-bg">
      <div class="progress-bar-fill${isDone?' done':''}" style="width:${Math.min(pct,100)}%"></div>
    </div>
    <div class="progress-meta">
      <span class="pct">${pct}%</span>
      <span>已下载: <b>${fmtSize(p.downloaded)}</b></span>
      <span>总大小: <b>${fmtSize(p.total)}</b></span>
      <span class="speed">速度: ${fmtSpeed(p.speed)}</span>
      ${!isDone && p.remaining_sec > 0 ? `<span>剩余时间: <b>${fmtRemaining(p.remaining_sec)}</b></span>` : ''}
      <span style="color:#475569">共 ${p.file_count} 个文件</span>
    </div>
  </div>`;
}
function renderTask(t) {
  const sc = statusClass(t.status);
  return `<div class="task-card status-${sc}">
    <div class="task-header">
      <div>
        <div class="task-name"><span class="fname">${t.file_name || '（等待文件名）'}</span></div>
        <div class="time-info">收到: ${t.created_at} &nbsp;·&nbsp; 更新: ${t.updated_at}${t.elapsed?' &nbsp;·&nbsp; 耗时: '+t.elapsed:''}</div>
      </div>
      <span class="${badgeClass(t.status)}">${t.status}</span>
    </div>
    <div class="task-info">
      <div class="info-row"><span class="info-label">分享链接</span><span class="info-val mono">${t.url}</span></div>
      <div class="info-row"><span class="info-label">提取码</span><span class="info-val mono">${t.password||'-'}</span></div>
      <div class="info-row"><span class="info-label">解压码</span><span class="info-val mono" style="color:${t.extract_code?'#fbbf24':'#475569'}">${t.extract_code||'无'}</span></div>
      <div class="info-row"><span class="info-label">网盘保存目录</span><span class="info-val">${t.save_path}</span></div>
      <div class="info-row"><span class="info-label">本地保存目录</span><span class="info-val">${t.local_path}</span></div>
      <div class="info-row"><span class="info-label">转存状态</span><span class="info-val">${t.transfer_status||'-'}</span></div>
    </div>
    ${renderProgress(t.progress)}
    <div class="checks">
      ${chk(t.bot_received,       'Bot已收到')}
      ${chk(t.downloading,        '正在下载')}
      ${chk(t.notify_downloading, '已推送:正在下载')}
      ${chk(t.download_done,      '下载完成')}
      ${chk(t.notify_done,        '已推送:下载完成')}
    </div>
    ${t.error ? `<div class="error-box">⚠️ ${t.error}</div>` : ''}
  </div>`;
}
async function refresh() {
  try {
    const r = await fetch('/api/tasks');
    const data = await r.json();
    const tasks = data.tasks.reverse();
    const queue_size = data.queue_size;
    document.getElementById('s-total').textContent = tasks.length;
    document.getElementById('s-running').textContent = tasks.filter(t=>['下载中','转存中','等待中','待下载'].includes(t.status)).length;
    document.getElementById('s-done').textContent = tasks.filter(t=>t.status==='已完成').length;
    document.getElementById('s-error').textContent = tasks.filter(t=>['错误','转存失败','下载失败','超时'].includes(t.status)).length;
    document.getElementById('queue-info').textContent = '队列: ' + queue_size;
    document.getElementById('last-update').textContent = new Date().toLocaleTimeString('zh-CN');
    const grid = document.getElementById('task-grid');
    if (tasks.length === 0) {
      grid.innerHTML = '<div class="empty">暂无任务，等待 Bot 接收消息...</div>';
    } else {
      grid.innerHTML = tasks.map(renderTask).join('');
    }
  } catch(e) {}
}
refresh();
setInterval(refresh, 3000);
</script>
</body>
</html>"""

flask_app = Flask(__name__)


@flask_app.route("/")
def dashboard():
    return render_template_string(DASHBOARD_HTML)


@flask_app.route("/api/tasks")
def api_tasks():
    with TASKS_LOCK:
        tasks_list = [dict(t) for t in TASKS.values()]

    # 拉取后端下载列表，聚合进度到每个任务
    try:
        dl_resp = requests.get(f"{BACKEND_URL}/api/v1/downloads", timeout=5)
        dl_list = dl_resp.json().get("data", []) if dl_resp.status_code == 200 else []
    except Exception:
        dl_list = []

    # 建立 group_id -> [tasks] 和 id -> task 的索引
    dl_by_group: dict = {}
    dl_by_id: dict = {}
    for item in dl_list:
        gid = item.get("group_id")
        iid = item.get("id")
        if gid:
            dl_by_group.setdefault(gid, []).append(item)
        if iid:
            dl_by_id[iid] = item

    for task in tasks_list:
        # 从 TASKS 里存的 download_task_id 找不到，改为在 do_transfer 里存；
        # 这里直接通过文件名或保存路径无法精确匹配，
        # 改用 task 里存的 _dl_task_id 字段（下面会在 do_transfer 里写入）
        dl_id = task.get("_dl_task_id", "")
        matched = []
        if dl_id:
            if dl_id in dl_by_group:
                matched = dl_by_group[dl_id]
            elif dl_id in dl_by_id:
                matched = [dl_by_id[dl_id]]

        if matched:
            total = sum(t.get("total_size", 0) for t in matched)
            downloaded = sum(t.get("downloaded_size", 0) for t in matched)
            speed = sum(t.get("speed", 0) for t in matched)
            pct = round(downloaded / total * 100, 1) if total > 0 else 0
            # 剩余时间
            if speed > 0 and downloaded < total:
                remaining_sec = int((total - downloaded) / speed)
            else:
                remaining_sec = 0
            task["progress"] = {
                "total": total,
                "downloaded": downloaded,
                "speed": speed,
                "percent": pct,
                "remaining_sec": remaining_sec,
                "file_count": len(matched),
            }
        else:
            task["progress"] = None

    return jsonify({"tasks": tasks_list, "queue_size": TASK_QUEUE.qsize()})


def start_dashboard():
    import logging
    log = logging.getLogger("werkzeug")
    log.setLevel(logging.ERROR)
    flask_app.run(host="0.0.0.0", port=DASHBOARD_PORT, debug=False, use_reloader=False)


# ---------- 主循环 ----------

def main():
    load_tasks()

    print("=" * 50)
    print("百度网盘 TG Bot 启动")
    print("=" * 50)
    print(f"Bot Token: {BOT_TOKEN[:20]}...")
    print(f"只响应用户ID: {MY_USER_ID}")
    print(f"默认网盘路径: {DEFAULT_SAVE_PATH}")
    print(f"默认本地路径: {DEFAULT_LOCAL_PATH}")
    print(f"状态监控页面: http://127.0.0.1:{DASHBOARD_PORT}")
    print("=" * 50)
    print("等待消息中... (Ctrl+C 停止)\n")

    # 启动 Dashboard Web 服务线程
    threading.Thread(target=start_dashboard, daemon=True).start()

    try:
        requests.get(f"{TELEGRAM_API}/sendMessage",
                     params={"chat_id": MY_USER_ID, "text": "🤖 Bot已启动，等待接收百度网盘链接..."},
                     timeout=10,
                     proxies=TG_PROXIES)
    except Exception:
        pass

    # 启动串行任务处理线程
    threading.Thread(target=queue_worker, daemon=True).start()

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
        except Exception as e:
            print(f"[异常] {e}")
            time.sleep(5)


if __name__ == "__main__":
    main()
