# 网页任务中心与下载主机部署说明

## 一体部署

适合网页和 BaiduPCS-Rust 后端都在同一台机器：

```env
APP_ROLE=all
ENABLE_TG_BOT=0
WEB_PASSWORD=请改成强密码
WEB_SECRET_KEY=请改成随机字符串
AGENT_TOKEN=请改成随机字符串
TASK_DB_FILE=/app/state/tasks.sqlite3
BACKEND_URL=http://backend:18888
```

启动后访问 `DASHBOARD_PUBLIC_URL` 或 `http://服务器IP:5000`，用 `WEB_PASSWORD` 登录。

## 分离部署

一直在线服务器只负责网页和任务队列：

```env
APP_ROLE=server
ENABLE_TG_BOT=0
WEB_PASSWORD=请改成强密码
WEB_SECRET_KEY=请改成随机字符串
AGENT_TOKEN=服务端和下载主机必须一致
TASK_DB_FILE=/app/state/tasks.sqlite3
```

下载主机负责实际转存和下载：

```env
APP_ROLE=worker
ENABLE_TG_BOT=0
AGENT_SERVER_URL=https://你的任务中心域名
AGENT_TOKEN=服务端和下载主机必须一致
AGENT_WORKER_ID=baidu-worker-1
BACKEND_URL=http://127.0.0.1:18888
DEFAULT_SAVE_PATH=/TG自动转存
DEFAULT_LOCAL_PATH=G:\baidu_auto_down
```

下载主机空闲时也会上报心跳。主机关机期间，网页提交的任务会保留为 `queued`，主机上线后自动领取。

## 解压规则

- 不填解压码：下载完成后不自动解压。
- 填了解压码：下载完成后扫描压缩包并尝试自动解压。
- 解压失败：任务列表显示失败原因和压缩包路径，下载结果仍保留，后续可手动解压。
