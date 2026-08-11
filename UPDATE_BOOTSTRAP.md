# 首次启用页面更新

旧版部署的 Web 容器没有宿主发布目录和 Docker 权限，首次升级不能直接通过页面导入离线包。请在 Linux 宿主机执行一次以下命令，之后页面内的离线导入、在线更新和回滚都会由内部更新代理执行。

```bash
unzip -q dtcall-release-2026.08.11.2-linux-x86_64.zip -d /tmp/dtcall-release
sudo DTCALL_DEPLOY_ROOT=/opt/dtcall \
  /tmp/dtcall-release/scripts/bootstrap_update_agent.sh \
  /path/to/dtcall-release-2026.08.11.2-linux-x86_64.zip
```

脚本默认复用 `/opt/dtcall/.env`，并使用 Compose 项目名 `dtcall`。环境文件或项目名不同的部署，可设置 `DTCALL_UPDATE_ENV_FILE` 或 `DTCALL_COMPOSE_PROJECT_NAME` 后再执行。
