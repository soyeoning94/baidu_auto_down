# 百度网盘自动转存系统部署要求

## 部署架构

```
韩国服务器 (43.108.42.40)              PVE Ubuntu (192.168.1.177)
┌─────────────────────────────┐       ┌──────────────────────────────┐
│ Flask Dashboard (server)    │ ←──── │ Worker                       │
│ baiduautodown.xinx.space    │ 轮询  │ BaiduPCS-Rust Docker 后端    │
│ :5000 → nginx HTTPS :443    │ 领任务 │ :18888 (实际下载引擎)         │
│ 任务队列 SQLite              │       │ 下载文件存储                  │
└─────────────────────────────┘       └──────────────────────────────┘
```

## 各服务器部署内容

### 1. 韩国服务器 (43.108.42.40) — APP_ROLE=server

**用途：** 网页控制台、任务队列、用户访问入口

**需要安装：**
- Python 3.12+
- python3-flask（apt 安装）
- python3-requests（apt 安装）
- python3-dotenv（pip 安装，用于读取 .env）
- nginx（已装，需新增站点配置）
- certbot（已有，用于 SSL 证书）

**部署步骤：**
1. 创建项目目录 `/data/baidu_auto_down`
2. 上传源码（app.py, task_center.py, dashboard.py, backend_control.py, task_store.py, extractor.py）
3. 上传 `.env`（server 模式配置）
4. 安装依赖
5. 配置 nginx 站点 `baiduautodown.xinx.space` → 反向代理到 `127.0.0.1:5000`
6. 配置 SSL（已通过 certbot 获取证书）
7. 启动任务中心服务：
   - 临时方式：`cd /data/baidu_auto_down && setsid ./start_service.sh > app.log 2>&1 &`
   - 更推荐：使用 `systemd` 托管，避免 ssh 断开或环境变量差异导致进程退出

**.env 配置：**
```env
APP_ROLE=server
ENABLE_TG_BOT=0
WEB_PASSWORD=666666
WEB_SECRET_KEY=<随机字符串>
DASHBOARD_PORT=5000
DASHBOARD_PUBLIC_URL=https://baiduautodown.xinx.space
POLL_INTERVAL=3
TASK_DB_FILE=/data/baidu_auto_down/tasks.sqlite3
AGENT_TOKEN=<与Worker一致>
```

### 2. PVE Ubuntu (192.168.1.177) — APP_ROLE=worker

**用途：** 实际转存、下载、自动解压

**需要安装：**
- Docker（已装 29.1.3）
- Docker Compose（已装）
- Python 3.12+
- python3-flask（apt 安装）
- python3-requests（apt 安装）
- python3-dotenv（pip 安装）
- 7z（apt 安装 p7zip-full，用于自动解压）

**部署步骤：**
1. 创建项目目录 `/data/baidu_auto_down`
2. 上传源码（同上 + start_service.sh）
3. 上传 `.env`（worker 模式配置）
4. 上传 `docker-compose.yml`
5. 安装 Python 依赖
6. 启动 BaiduPCS-Rust Docker 后端
7. 导入登录态（`baidu-pcs.db`）
8. 启动 Worker：`cd /data/baidu_auto_down && setsid ./start_service.sh > worker.log 2>&1 &`
9. 验证 Worker 能连接到韩国服务器领取任务

**.env 配置：**
```env
APP_ROLE=worker
ENABLE_TG_BOT=0
BACKEND_URL=http://127.0.0.1:18888
AGENT_SERVER_URL=https://baiduautodown.xinx.space
AGENT_TOKEN=<与Server一致>
AGENT_WORKER_ID=baidu-pve-worker
DEFAULT_SAVE_PATH=/TG自动转存
DEFAULT_LOCAL_PATH=/app/downloads
```

### 3. BaiduPCS-Rust Docker 后端

**镜像来源：** GitHub Releases → 本机下载 → SCP 上传 → `docker load -i`

**步骤：**
```bash
# 本机下载
wget https://github.com/komorebiCarry/BaiduPCS-Rust/releases/download/v2.0.1/BaiduPCS-Rust-v2.0.1-amd64-docker.tar.gz

# 上传到 PVE Ubuntu
scp BaiduPCS-Rust-v2.0.1-amd64-docker.tar.gz ubuntu@192.168.1.177:/data/baidu_auto_down/

# PVE 上加载
docker load -i /data/baidu_auto_down/BaiduPCS-Rust-v2.0.1-amd64-docker.tar.gz
docker tag baidupcs-rust:v2.0.1-amd64 komorebicarry/baidupcs-rust:latest

# 启动
docker compose up -d backend
```

**登录态迁移：**
```bash
# 从已登录的机器复制
scp config/baidu-pcs.db ubuntu@192.168.1.177:/data/baidu_auto_down/docker/backend/config/

# 重启容器
docker compose restart backend
```

## 域名配置

- 域名：`baiduautodown.xinx.space`
- 指向：`43.108.42.40`（韩国服务器）
- SSL：通过 certbot 获取 Let's Encrypt 证书（自动续期）

## 测试验证

1. 访问 `https://baiduautodown.xinx.space` → 看到登录页面
2. 密码 `666666` 登录
3. 提交一个百度网盘分享链接
4. 检查 PVE Worker 是否领取任务并开始下载
5. 检查 BaiduPCS-Rust 后台 `http://192.168.1.177:18888` 是否能看见下载进度
