# 部署过程问题记录

## 一、网络与传输问题

### 1. Git clone 超时

**现象：** 从 GitHub clone 项目到 PVE Ubuntu 时持续超时（180s 仍无法完成）

**原因：** 项目中包含 33MB 的 Windows 二进制文件（`baidu-netdisk-rust.exe`）+ 大量前端静态资源，传输量过大

**解决方式：** 放弃 Git clone，改为本机打包源码 → SCP 上传 → 服务器解压

**正确做法：**
- 只传输 Python 源码和配置（约 300KB），不传 Windows 二进制和前端资源
- 使用 `ssh-manager_ssh_upload` 或直接 `scp`

### 2. Docker Hub 无法访问（被墙）

**现象：** `docker pull komorebicarry/baidupcs-rust:v2.0.1` 超时

**原因：** PVE Ubuntu 所在网络无法连接 registry-1.docker.io（国内网络环境常见问题）

**解决方式：** 手动下载 Docker 镜像 tar.gz 包上传到服务器加载

**正确做法：**
```bash
# 本机下载
curl -L -o BaiduPCS-Rust-v2.0.1-amd64-docker.tar.gz \
  https://github.com/komorebiCarry/BaiduPCS-Rust/releases/download/v2.0.1/BaiduPCS-Rust-v2.0.1-amd64-docker.tar.gz

# 上传并加载
scp BaiduPCS-Rust-v2.0.1-amd64-docker.tar.gz ubuntu@192.168.1.177:/data/baidu_auto_down/
ssh ubuntu@192.168.1.177 "docker load -i /data/baidu_auto_down/BaiduPCS-Rust-v2.0.1-amd64-docker.tar.gz"
```

### 3. 本机 SSH 命令无法连接

**现象：** 在 Windows PowerShell 中直接使用 `ssh` 命令连接 PVE Ubuntu 时超时，但 `ssh-manager` 工具能正常工作

**原因：** 本机 Windows 的 OpenSSH 客户端配置或网络路由问题

**解决方式：** 使用 ssh-manager 工具代替原生 SSH 命令，或检查 Windows SSH 配置

## 二、环境依赖问题

### 1. pip 未安装 / apt 被锁

**现象：** `pip3` 命令找不到，`apt-get install` 时提示锁被 `unattended-upgrades` 占用

**原因：** PVE Ubuntu 的 pip 未安装；`unattended-upgrades` 进程在后台运行占用了 apt 锁

**解决方式：**
```bash
# 强制释放锁（谨慎使用）
rm -f /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock /var/cache/apt/archives/lock

# 安装 pip
apt-get install -y python3-pip

# 或直接通过 apt 安装 flask（不依赖 pip）
apt-get install -y python3-flask python3-requests
```

**教训：** 在有 `unattended-upgrades` 的 Ubuntu 系统上，优先用 `apt` 安装 Python 包而非 `pip`。

### 2. .env 文件无法自动加载

**现象：** 任务中心服务启动后显示的是代码默认值而非 `.env` 中的配置（如 APP_ROLE=all 而非 worker）

**原因：** Python 的 `os.getenv()` 不会自动读取 `.env` 文件，需要安装 `python-dotenv` 并显式调用 `load_dotenv()`

**解决方式：** 在 `task_center.py` 入口处加入：
```python
from dotenv import load_dotenv
from pathlib import Path
_dotenv_path = Path(__file__).resolve().parent / ".env"
if _dotenv_path.exists():
    load_dotenv(_dotenv_path)
```

**注意：** `load_dotenv()` 默认从当前工作目录 (CWD) 找 `.env` 文件，需要显式传入路径确保始终正确。

## 三、进程管理问题

### 1. nohup 后台进程无法启动

**现象：** 通过 `nohup python3 app.py > bot.log 2>&1 &` 启动任务中心服务后进程立即消失

**原因：** sudo + nohup + env 的组合在 ssh-manager 环境下表现不稳定

**解决方式：** 使用独立的 shell 启动脚本：
```bash
# start_service.sh
#!/bin/bash
export APP_ROLE=worker
export PYTHONUNBUFFERED=1
cd /data/baidu_auto_down
exec python3 -X utf8 app.py >> worker.log 2>&1

# 启动
chmod +x start_service.sh
setsid ./start_service.sh &
```

**教训：** 复杂环境变量场景下，用独立的 shell 脚本 + `exec` 替换进程比直接 nohup 更可靠；仓库现已包含 `start_service.sh`，并保留 `start_worker.sh` 兼容转发。

### 2. 端口占用

**现象：** 任务中心服务启动报错 "Port 5000 is in use"

**原因：** 多次启动任务中心服务导致旧进程残留，或 Docker 容器占用了 5000 端口

**解决方式：** 启动前先 `pkill -f app.py` 清理旧进程

## 四、登录态问题

### 1. 登录凭证迁移

**现象：** Docker 容器启动后 API 返回 `"Not logged in"`

**原因：** baidu-pcs.db（存储 BDUSS/STOKEN 登录态）不在 Docker 挂载的配置目录中

**解决方式：** 从已登录的机器复制 `baidu-pcs.db` 到 `docker/backend/config/` 目录后重启容器

**注意：** baidu-pcs.db 已配置在 .gitignore 中，不会提交到 Git，需要手动传输。

## 五、综合建议

1. **使用 systemd 管理任务中心服务进程**：不依赖 nohup，支持开机自启和崩溃重启
2. **安装 python-dotenv**：让 .env 配置在所有部署环境中都能自动加载（现已加入 `requirements.txt`）
3. **统一镜像源适配**：考虑到国内网络环境，维护一个可用的 Docker 镜像源或离线包方案
