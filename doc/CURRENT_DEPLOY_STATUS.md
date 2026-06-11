# 当前部署状态

更新时间：`2026-06-12`

## 一、总体结论

当前项目已经完成分离部署，并且网页端提交任务在服务在线时已验证可以：

- 提交任务
- 自动转存
- 自动下载

当前部署为：

- 韩国服务器：负责网页任务中心 `server`
- PVE Ubuntu：负责百度后端、下载执行和 `worker`

## 二、仓库与分支

- GitHub 仓库：`https://github.com/soyeoning94/baidu_auto_down`
- 仓库可见性：`public`
- 默认分支：`main`

## 三、韩国服务器（server）

服务器：

- 主机：`remote_frp_korea`
- IP：`43.108.42.40`

职责：

- 提供网页任务中心
- 保存任务队列
- 接收 worker 心跳和任务状态

当前状态：

- systemd 服务：`baidu-task-center.service`
- 服务状态：`active`
- 对外访问地址：`https://baiduautodown.xinx.space/login`
- nginx HTTPS 反代已生效
- Let's Encrypt 证书已存在并正常使用

当前配置要点：

- `APP_ROLE=server`
- `ENABLE_TG_BOT=0`
- `DASHBOARD_PORT=5000`
- `TASK_DB_FILE=/data/baidu_auto_down/tasks.sqlite3`

## 四、PVE Ubuntu（worker）

服务器：

- 主机：`localpve_ubuntu`
- IP：`192.168.1.177`

职责：

- 运行 `BaiduPCS-Rust` 后端
- 执行转存、下载
- 向 server 回传主机状态和任务状态

当前状态：

- systemd 服务：`baidu-task-worker.service`
- 服务状态：`active`
- Docker 容器：`baidu-netdisk-backend`
- 容器状态：`healthy`
- 本机后端健康检查：`http://127.0.0.1:18888/health`

当前配置要点：

- `APP_ROLE=worker`
- `ENABLE_TG_BOT=0`
- `BACKEND_URL=http://127.0.0.1:18888`
- `AGENT_SERVER_URL=https://baiduautodown.xinx.space`
- `AGENT_WORKER_ID=baidu-pve-worker`

## 五、FRP 暴露情况

当前已新增 BaiduPCS-Rust 面板的外网入口：

- 外网入口：`http://39.106.181.123:3333`
- 来源：`localpve_ubuntu:18888` 通过 `frpc -> frps` 映射出去

用途：

- 用于从外网直接访问 PVE Ubuntu 上的 BaiduPCS-Rust 管理面板

## 六、当前已确认的联调结果

服务联通：

- 网页任务中心可访问
- worker 心跳可到达 server
- server 能看到 worker 在线
- worker 当前上报的百度账号状态为：`思弦66 · SVIP`

功能联调：

- 网页端提交任务成功
- 在服务在线的情况下，已验证：
  - 能转存
  - 能下载

## 七、补充说明

- 当前网页登录二维码逻辑已经改成可通过远端 worker 代理执行，不再要求韩国服务器本机必须直接连接 `127.0.0.1:18888`
- Docker 代理问题已在 `localpve_ubuntu` 上处理完成，当前可以正常拉取镜像
- `doc/PVE_DOCKER_PROXY_SETUP.md` 记录了 PVE Ubuntu 上 Docker 代理的配置方式

## 八、后续建议

- 如需继续优化手机端交互，可把底部导航改成右下角悬浮按钮菜单
- 如需长期稳定运行，可继续补充 systemd 服务文档、回滚文档和更新流程文档
