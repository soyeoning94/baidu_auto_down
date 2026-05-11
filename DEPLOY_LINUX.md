# Linux Docker 部署说明

这套项目在 Linux 上推荐拆成两个容器：

- `backend`：使用上游 `komorebicarry/baidupcs-rust:latest`
- `bot`：运行当前仓库里的 Telegram Bot、控制台和自动解压逻辑

## 1. 准备文件

在项目目录中复制环境变量模板：

```bash
cp .env.example .env
```

至少要填写这些值：

- `BOT_TOKEN`
- `MY_USER_ID`
- `DASHBOARD_PUBLIC_URL`
- `PUSH_URL`（如果你还要微信/ShowDoc 推送）

默认情况下，`.env.example` 已经把 `BACKEND_CONFIG_DIR` 指向 `/app/backend-config`，这样 Bot 菜单和 Web 控制台里的“下载设置”会直接改后端容器共享出来的 `app.toml`。

## 2. 启动

```bash
docker compose up -d --build
```

启动后会得到两个服务：

- 后端面板：[http://服务器IP:18888](http://服务器IP:18888)
- Bot 控制台：[http://服务器IP:5000](http://服务器IP:5000)

## 3. 登录百度网盘

现在支持两种方式：

### 方式 A：通过 TG 获取二维码

1. 给你的 Bot 发 `/start`
2. 点击 `🖼 获取登录二维码`
3. Bot 会直接把二维码图片发回当前对话
4. 用百度网盘 App 扫码登录

### 方式 B：通过 Web 控制台登录

1. 打开 [http://服务器IP:5000](http://服务器IP:5000)
2. 点击 `生成二维码`
3. 用百度网盘 App 扫码
4. 页面会轮询登录状态并刷新用户信息

## 4. 持久化目录

`docker-compose.yml` 已经挂载了这些目录：

- `./docker/backend/config`
- `./docker/backend/data`
- `./docker/backend/downloads`
- `./docker/backend/logs`
- `./docker/backend/wal`
- `./docker/bot/state`

这样容器重启后：

- 百度登录态会保留
- 下载文件会保留
- Bot 的 update offset、任务列表和运行时状态也会保留

## 5. 常用命令

查看日志：

```bash
docker compose logs -f bot
docker compose logs -f backend
```

重启：

```bash
docker compose restart bot
docker compose restart backend
```

停止：

```bash
docker compose down
```

## 6. 注意事项

- 当前仓库里的 `BaiduPCS-Rust-v1.11.2-windows-x86_64` 是 Windows 运行包，Linux Docker 部署不会使用它。
- 自动解压依赖 `7z`，Bot 容器里已经安装了 `p7zip-full`。
- 如果你用了域名或反向代理，请把 `.env` 里的 `DASHBOARD_PUBLIC_URL` 改成外部可访问地址，这样 TG 菜单里的控制台入口会更准确。
