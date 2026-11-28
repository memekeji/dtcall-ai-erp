# 首次启用页面更新

新部署直接使用发布包中的 Compose 配置启动，`update-agent` 会随项目自动创建，不需要单独配置。Web 容器不会挂载宿主发布目录，也不会访问 Docker Socket；只有内部更新代理拥有执行升级所需的权限。

如果页面仍提示更新代理未启用，说明当前运行的 Compose 配置没有启动该服务。进入项目目录执行：

```bash
docker compose up -d update-agent
docker compose logs --tail=100 update-agent
```

确认 `update-agent` 健康后刷新页面。后续执行完整的 `docker compose up -d` 时，它也会随项目自动启动。

旧版部署只需在 Linux 宿主机执行下面一条命令。命令会从 ZIP 中直接取出引导脚本，不需要先手动解压：

```bash
PACKAGE=/path/to/dtcall-release-<version>-linux-x86_64.zip
unzip -p "$PACKAGE" scripts/bootstrap_update_agent.sh | \
  sudo env DTCALL_DEPLOY_ROOT=/opt/dtcall \
    DTCALL_UPDATE_ENV_FILE=/opt/dtcall/.env \
    DTCALL_COMPOSE_PROJECT_NAME=dtcall \
    bash -s -- "$PACKAGE"
```

将 `<version>` 替换为实际版本号，并将 `PACKAGE` 改为服务器上的实际 ZIP 路径。脚本会校验 ZIP 路径、版本目录和文件校验清单；重复执行同一个包是安全的，不会覆盖已有版本内容。

如果当前部署目录和默认值一致，生产环境只需要替换包路径即可：

```bash
PACKAGE=/root/dtcall-release-<version>-linux-x86_64.zip
unzip -p "$PACKAGE" scripts/bootstrap_update_agent.sh | sudo bash -s -- "$PACKAGE"
```
