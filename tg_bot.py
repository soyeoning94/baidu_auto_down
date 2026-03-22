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
import queue
import threading
import subprocess
import requests
from datetime import datetime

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

TELEGRAM_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
# ==========================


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

    return {"url": url_clean, "password": password or "", "save_path": save_path, "local_path": local_path}


# ---------- 转存+下载+通知 ----------

def do_transfer(parsed: dict, chat_id: int):
    url        = parsed["url"]
    password   = parsed["password"]
    save_path  = parsed["save_path"]
    local_path = parsed["local_path"]
    start_time = datetime.now().strftime("%H:%M:%S")

    print(f"\n{'='*50}")
    print(f"[{start_time}] 开始处理:")
    print(f"  链接: {url}")
    print(f"  提取码: {password}")
    print(f"  网盘路径: {save_path}")
    print(f"  本地路径: {local_path}")
    print(f"{'='*50}")

    # 1. 检查后端
    if not check_backend():
        msg = "后端服务未运行，请先启动 baidu-netdisk-rust.exe"
        print(f"[错误] {msg}")
        notify("❌ 转存失败", msg)
        send_tg(chat_id, f"❌ {msg}")
        return

    # 2. 调用 CLI 转存
    cmd = [CLI_TOOL, url, password, save_path]
    if local_path:
        cmd += ["--download", local_path]

    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(result.stdout.strip())

    if result.returncode != 0:
        err = result.stderr.strip() or result.stdout.strip()
        print(f"[错误] 转存失败: {err}")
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
        return

    print(f"\n[任务ID] {task_id}")

    # 3. 轮询等待转存完成，得到下载任务ID后推送"正在下载"
    transfer_url = f"{BACKEND_URL}/api/v1/transfers/{task_id}"
    _start_ts = time.time()
    last_status = ""
    download_task_id = None
    file_name = save_path.split('/')[-1]
    download_notified = False

    while True:
        elapsed = int(time.time() - _start_ts)
        if elapsed > 1800:
            notify(f"❌ {file_name} 超时", "等待超过30分钟")
            return

        try:
            resp = requests.get(transfer_url, timeout=10)
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                status = data.get("status", "")

                # 拿到文件名
                fn = data.get("file_name", "")
                if fn:
                    file_name = fn

                if status != last_status:
                    status_zh = {
                        "checking_share": "检查链接", "transferring": "转存中",
                        "transferred": "转存完成", "downloading": "下载中",
                        "completed": "完成", "failed": "失败", "transfer_failed": "转存失败",
                    }
                    print(f"   状态: {status_zh.get(status, status)}")
                    last_status = status

                # 转存失败
                if status in ("failed", "transfer_failed"):
                    err = data.get("error", "转存失败")
                    print(f"[错误] {err}")
                    notify(f"❌ {file_name} 转存失败", err)
                    send_tg(chat_id, f"❌ *{file_name}* 转存失败\n`{err}`")
                    return

                # 拿到下载任务ID → 推送"正在下载"
                ids = data.get("download_task_ids", [])
                if ids and not download_task_id:
                    raw_id = ids[0]
                    # 支持 "folder:uuid" 和普通 uuid 两种格式
                    download_task_id = raw_id.split(":", 1)[-1] if ":" in raw_id else raw_id
                    is_group = ":" in raw_id
                    print(f"   下载任务ID: {download_task_id[:8]}... (group={is_group})")
                    notify(
                        f"⏬ {file_name} 正在下载",
                        f"保存到: {local_path}\n时间: {start_time}"
                    )
                    send_tg(chat_id, f"⏬ *{file_name}* 正在下载\n保存到: `{local_path}`")

        except Exception:
            pass

        # 4. 如果有下载任务，轮询下载状态
        if download_task_id:
            try:
                dl_resp = requests.get(f"{BACKEND_URL}/api/v1/downloads", timeout=10)
                if dl_resp.status_code == 200:
                    dl_list = dl_resp.json().get("data", [])
                    # 用 group_id 或 id 匹配
                    group_tasks = [t for t in dl_list if t.get("group_id") == download_task_id or t.get("id") == download_task_id]

                    if group_tasks:
                        statuses = [t.get("status", "") for t in group_tasks]
                        if any(s in ("failed", "cancelled") for s in statuses):
                            err_task = next((t for t in group_tasks if t.get("status") in ("failed", "cancelled")), group_tasks[0])
                            err = err_task.get("error", "下载失败")
                            print(f"[错误] 下载失败: {err}")
                            notify(f"❌ {file_name} 下载失败", err)
                            send_tg(chat_id, f"❌ *{file_name}* 下载失败\n`{err}`")
                            return

                        if all(s == "completed" for s in statuses) and not download_notified:
                            download_notified = True
                            elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"
                            print(f"\n[完成] {file_name} 下载完成，耗时 {elapsed_str}")
                            notify(
                                f"✅ {file_name} 下载完成",
                                f"保存位置: {local_path}\n耗时: {elapsed_str}\n完成时间: {datetime.now().strftime('%H:%M:%S')}"
                            )
                            send_tg(chat_id, f"✅ *{file_name}* 下载完成\n耗时: {elapsed_str}")
                            return
            except Exception:
                pass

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
        queue_size = TASK_QUEUE.qsize()
        TASK_QUEUE.put((parsed, chat_id))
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
        parsed, chat_id = TASK_QUEUE.get()
        try:
            do_transfer(parsed, chat_id)
        except Exception as e:
            print(f"[队列] 任务异常: {e}")
        finally:
            TASK_QUEUE.task_done()
            remaining = TASK_QUEUE.qsize()
            if remaining > 0:
                print(f"[队列] 剩余 {remaining} 个任务待处理")


# ---------- 主循环 ----------

def main():
    print("=" * 50)
    print("百度网盘 TG Bot 启动")
    print("=" * 50)
    print(f"Bot Token: {BOT_TOKEN[:20]}...")
    print(f"只响应用户ID: {MY_USER_ID}")
    print(f"默认网盘路径: {DEFAULT_SAVE_PATH}")
    print(f"默认本地路径: {DEFAULT_LOCAL_PATH}")
    print("=" * 50)
    print("等待消息中... (Ctrl+C 停止)\n")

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
