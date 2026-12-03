# 首次启用页面更新

## 宝塔 Python 项目（Gunicorn，非 Docker）

宝塔部署**不需要**安装 Docker，也不应将 Gunicorn 改为 root。先用包含本执行器的新版本包完成一次离线升级，保留项目数据库和文件备份，然后在宝塔中只重启目标项目。包内 `scripts/baota_update.sh` 不会猜测或发送进程信号；运行该脚本时显式设置 `DTCALL_BAOTA_PROJECT_ROOT`、`DTCALL_BAOTA_PYTHON`，并用 `DTCALL_BAOTA_WEB_USER` 指定该项目的非 root 运行用户，使同步后的应用文件归该用户所有。

在该项目的 Gunicorn 配置里设置专用 `pidfile`（例如 `/www/wwwroot/erp51mimu/run/gunicorn.pid`，先确保父目录可写）及 `preload_app = False`，确认宝塔开机启动已启用。应用入口必须是 `dtcall.wsgi:application`，Gunicorn 的工作目录必须是本项目根目录。

从项目根目录启动且未指定其他配置时，Gunicorn 使用项目的 `gunicorn.conf.py`，在启动或重载 worker 之前执行数据库准备。如果宝塔通过 `-c` 使用面板专用配置，请在该配置内接入下面两个钩子，保留现有端口、用户和 PID 文件。已有同名钩子时，把调用合并到原函数中，不要覆盖原逻辑：

```python
from dtcall.gunicorn_hooks import prepare_database

def on_starting(server):
    prepare_database(server)

def on_reload(server):
    prepare_database(server)
```

暂时不能修改面板配置时，可在目标项目停止后，以项目运行用户和项目虚拟环境执行 `python manage.py prepare_database`，成功后再启动。Worker 只校验数据库结构版本，不运行迁移也不等待迁移锁。

重启该项目后，以宿主管理员身份注册执行器一次：

```bash
sudo bash /www/wwwroot/erp51mimu/scripts/install_baota_update_agent.sh \
  /www/wwwroot/erp51mimu /实际虚拟环境/bin/python www \
  /www/wwwroot/erp51mimu/run/gunicorn.pid erp.example.com 8000
```

示例中的 Python 路径必须换成宝塔实际虚拟环境的解释器绝对路径，域名换成可通过该项目 `ALLOWED_HOSTS` 校验的站点域名，端口换成 Gunicorn 的本机 HTTP 监听端口。要求 Linux 5.3+、Python 3.9+（且符合 DTCall 的 Python 版本要求）、systemd、rsync，以及该数据库对应的备份客户端。项目和虚拟环境不得和另一站点共用源码目录；需要隔离不同站点时，请使用各自的系统用户。

执行器以与 Gunicorn 相同的非 root 用户运行，通过项目目录中权限为 `0600` 的 Unix 套接字接单，不开放网络端口，不使用 Docker Socket。该用户必须能够写入应用、静态文件、`runtime` 和 `backups` 目录，能读该项目 `.env` 及 PID 文件。宝塔实例不要配置 Compose 的 `DTCALL_UPDATE_AGENT_URL`。systemd 注册成功后会在开机时启动执行器，不需要每次手动运行。首次注册输出的单元名可用于 `systemctl status` 和 `journalctl -u`。

管理员点「立即更新」后，网页显示后台更新进度，只在校验官网包、完成数据库备份和迁移、确认本实例的新构建健康后提示成功。需要更改 Python 依赖的版本请走宿主升级流程。宝塔不提供网页离线导入或网页回滚；迁移后失败时可能需要协调恢复源码及数据库，不会自动覆盖数据库。建议安排维护窗口。

## Docker Compose

新部署直接使用发布包中的 Compose 配置启动，`update-agent` 会随项目自动创建，不需要单独配置。Web 容器不会挂载宿主发布目录，也不会访问 Docker Socket；只有内部更新代理拥有执行升级所需的权限。

如果页面仍提示更新代理未启用，说明当前运行的 Compose 配置没有启动该服务。进入项目目录执行：

```bash
docker compose up -d update-agent
docker compose logs --tail=100 update-agent
```

确认 `update-agent` 健康后刷新页面。后续执行完整的 `docker compose up -d` 时，它也会随项目自动启动。

旧版 **Compose** 部署可在 Linux 宿主机执行下面的引导命令。从 ZIP 中直接取出引导脚本，不需要先手动解压：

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
