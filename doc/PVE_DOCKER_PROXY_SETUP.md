# PVE Ubuntu Docker 代理设置

适用主机：`localpve_ubuntu` (`192.168.1.177`)

## 当前已确认的现象

- `git clone https://github.com/soyeoning94/baidu_auto_down.git` 可以成功
- `docker pull hello-world` 会卡住/超时
- `mihomo` 服务正在运行，本机 HTTP 代理端口是 `127.0.0.1:7890`
- Docker daemon 当前**没有**配置代理环境变量

结论：PVE Ubuntu 现在不是 GitHub 访问问题，而是 Docker daemon 没有走本机代理。

## 目标

让 Docker daemon 通过本机 `mihomo` 代理访问 Docker Hub：

- `HTTP_PROXY=http://127.0.0.1:7890`
- `HTTPS_PROXY=http://127.0.0.1:7890`
- `NO_PROXY=localhost,127.0.0.1`

## 操作步骤

以有 sudo 权限的账号执行：

```bash
sudo mkdir -p /etc/systemd/system/docker.service.d
sudo tee /etc/systemd/system/docker.service.d/http-proxy.conf >/dev/null <<'EOF'
[Service]
Environment="HTTP_PROXY=http://127.0.0.1:7890"
Environment="HTTPS_PROXY=http://127.0.0.1:7890"
Environment="NO_PROXY=localhost,127.0.0.1"
EOF

sudo systemctl daemon-reload
sudo systemctl restart docker
sudo systemctl show docker --property=Environment
```

## 验证

看到 `Environment=` 中包含代理变量后，再执行：

```bash
docker pull hello-world
docker pull komorebicarry/baidupcs-rust:latest
```

如果第一条成功、第二条仍失败，再继续排查镜像仓库本身是否存在限流、区域封锁或上游镜像问题。

## 回滚

如果要取消 Docker 代理：

```bash
sudo rm -f /etc/systemd/system/docker.service.d/http-proxy.conf
sudo systemctl daemon-reload
sudo systemctl restart docker
```

## 备注

- 韩国服务器 `remote_frp_korea` 已实测可以直接 `git clone` 和 `docker pull hello-world`
- `localpve_ubuntu` 上的 GitHub 访问也已实测正常，不需要为 `git clone` 单独配代理
- 当前主要障碍只剩 Docker daemon 出站未走代理
