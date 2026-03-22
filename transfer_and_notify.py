#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
百度网盘转存+下载+手机通知工具

用法：
    py transfer_and_notify.py <分享链接> <提取码> <网盘保存路径> [本地下载路径]

示例：
    py transfer_and_notify.py "https://pan.baidu.com/s/1xxx" "1234" "/我的资料"
    py transfer_and_notify.py "https://pan.baidu.com/s/1xxx" "1234" "/我的资料" "D:\Downloads"
"""

import subprocess
import requests
import sys
import os
import time
from datetime import datetime

# ========== 配置 ==========
PUSH_URL = "https://push.showdoc.com.cn/server/api/push/70f6f32ae37b229aba454c32a74be9e01376350053"
BACKEND_URL = "http://127.0.0.1:18888"

# CLI工具路径（和本脚本同目录）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CLI_TOOL = os.path.join(SCRIPT_DIR, "cli_transfer.exe")
# ==========================


def send_notification(title: str, content: str):
    """发送手机推送通知"""
    try:
        resp = requests.get(PUSH_URL, params={"title": title, "content": content}, timeout=10)
        result = resp.json()
        if result.get("error_code") == 0:
            print(f"📱 手机通知已发送: {title}")
        else:
            print(f"⚠️  通知发送失败: {result.get('error_message')}")
    except Exception as e:
        print(f"⚠️  通知发送异常: {e}")


def check_backend():
    """检查后端服务是否运行"""
    try:
        resp = requests.get(f"{BACKEND_URL}/health", timeout=5)
        return resp.status_code == 200
    except Exception:
        return False


def wait_for_download(task_id: str, local_path: str, timeout: int = 1800) -> dict:
    """
    轮询后端API，等待下载任务完成
    返回: {"success": bool, "files": [...], "elapsed": 秒数}
    """
    api_url = f"{BACKEND_URL}/api/v1/transfers/{task_id}"
    start_time = time.time()
    last_status = ""

    print("⏳ 等待下载完成...")

    while True:
        elapsed = int(time.time() - start_time)

        if elapsed > timeout:
            return {"success": False, "files": [], "elapsed": elapsed, "error": "下载超时"}

        try:
            resp = requests.get(api_url, timeout=10)
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                status = data.get("status", "")

                if status != last_status:
                    status_map = {
                        "queued": "排队中",
                        "checking_share": "检查分享链接",
                        "transferring": "转存中",
                        "transferred": "转存完成，准备下载",
                        "downloading": "下载中",
                        "completed": "全部完成",
                        "failed": "失败",
                    }
                    print(f"   状态: {status_map.get(status, status)}")
                    last_status = status

                if status == "completed":
                    # 收集下载的文件信息
                    files = []
                    if local_path and os.path.exists(local_path):
                        for root, dirs, fnames in os.walk(local_path):
                            for fname in fnames:
                                fp = os.path.join(root, fname)
                                size_mb = os.path.getsize(fp) / 1024 / 1024
                                files.append({"name": fname, "size_mb": round(size_mb, 2)})
                    return {"success": True, "files": files, "elapsed": elapsed}

                elif status == "failed":
                    error = data.get("error", "未知错误")
                    return {"success": False, "files": [], "elapsed": elapsed, "error": error}

        except Exception:
            pass

        time.sleep(3)


def format_file_list(files: list) -> str:
    """格式化文件列表为通知内容"""
    if not files:
        return "（文件信息不可用）"
    lines = []
    total_mb = 0
    for f in files:
        lines.append(f"• {f['name']} ({f['size_mb']} MB)")
        total_mb += f['size_mb']
    lines.append(f"\n合计: {round(total_mb, 2)} MB，共 {len(files)} 个文件")
    return "\n".join(lines)


def main():
    if len(sys.argv) < 4:
        print("用法: py transfer_and_notify.py <分享链接> <提取码> <网盘路径> [本地路径]")
        print()
        print("示例:")
        print('  py transfer_and_notify.py "https://pan.baidu.com/s/1xxx" "1234" "/我的资料"')
        print('  py transfer_and_notify.py "https://pan.baidu.com/s/1xxx" "1234" "/我的资料" "D:\\Downloads"')
        sys.exit(1)

    share_url  = sys.argv[1]
    password   = sys.argv[2]
    save_path  = sys.argv[3]
    local_path = sys.argv[4] if len(sys.argv) > 4 else None

    print("=" * 60)
    print("百度网盘转存+下载+手机通知工具")
    print("=" * 60)
    print(f"分享链接: {share_url}")
    print(f"提取码  : {password}")
    print(f"网盘路径: {save_path}")
    if local_path:
        print(f"本地路径: {local_path}")
    print()

    # 1. 检查后端服务
    print("🔍 检查后端服务...")
    if not check_backend():
        msg = "后端服务未运行，请先启动 baidu-netdisk-rust.exe"
        print(f"❌ {msg}")
        send_notification("❌ 转存失败", msg)
        sys.exit(1)
    print("✅ 后端服务正常\n")

    # 2. 调用CLI工具转存
    print("📦 开始转存...")
    start_time = datetime.now().strftime("%H:%M:%S")

    cmd = [CLI_TOOL, share_url, password, save_path]
    if local_path:
        cmd += ["--download", local_path]

    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")

    if result.returncode != 0:
        error_msg = result.stderr.strip() or result.stdout.strip()
        print(f"❌ 转存失败: {error_msg}")
        send_notification(
            "❌ 百度网盘转存失败",
            f"链接: {share_url}\n错误: {error_msg}\n时间: {start_time}"
        )
        sys.exit(1)

    # 提取任务ID
    task_id = None
    for line in result.stdout.splitlines():
        if "任务ID:" in line:
            task_id = line.split("任务ID:")[-1].strip()
            break

    print(result.stdout.strip())
    print()

    # 3. 如果有本地路径，等待下载完成
    if local_path and task_id:
        print(f"📥 任务ID: {task_id}")
        download_result = wait_for_download(task_id, local_path)
        elapsed = download_result["elapsed"]
        elapsed_str = f"{elapsed // 60}分{elapsed % 60}秒" if elapsed >= 60 else f"{elapsed}秒"

        if download_result["success"]:
            file_list_str = format_file_list(download_result["files"])
            print(f"\n✅ 下载完成！耗时 {elapsed_str}")
            print(f"保存位置: {local_path}")

            # 发送成功通知
            send_notification(
                "✅ 百度网盘下载完成",
                f"**{save_path.split('/')[-1]}** 下载完成\n\n"
                f"**文件列表：**\n{file_list_str}\n\n"
                f"**保存位置：** {local_path}\n"
                f"**耗时：** {elapsed_str}\n"
                f"**完成时间：** {datetime.now().strftime('%H:%M:%S')}"
            )
        else:
            error = download_result.get("error", "未知错误")
            print(f"\n❌ 下载失败: {error}")
            send_notification(
                "❌ 百度网盘下载失败",
                f"链接: {share_url}\n错误: {error}\n耗时: {elapsed_str}"
            )
            sys.exit(1)

    else:
        # 仅转存，发送转存成功通知
        send_notification(
            "✅ 百度网盘转存完成",
            f"已转存到网盘路径: {save_path}\n"
            f"链接: {share_url}\n"
            f"时间: {start_time}"
        )

    print("\n🎉 全部完成！")


if __name__ == "__main__":
    main()
