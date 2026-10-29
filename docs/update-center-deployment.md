# DTCall 更新中心部署与使用说明

## 1. 总体结构

当前方案支持两类部署：

- 官网 `https://www.dtcall.cn` 作为唯一更新中心
- Linux + Docker Compose 部署
- 宝塔面板 + Gunicorn 原地部署
- 发布物为 Docker 离线 ZIP 包
- 更新方式支持：
  - 在线检测 + 在线升级
  - 离线 ZIP 导入兜底
- 部署方式使用版本目录切换：
  - `/opt/dtcall/current -> /opt/dtcall/releases/<version>`

## 2. 用户侧如何检测更新

主项目通过固定公网地址检测更新：

- 更新中心接口：
  - `GET https://www.dtcall.cn/api/public/updates/latest`

主项目会自动带上这些参数：

- `channel`，默认 `stable`
- `platform`，默认 `linux-docker-x64`
- `version`，当前本地版本号
- 当管理员指定升级某个版本时，额外带 `releaseVersion`

可配置环境变量：

- `DTCALL_UPDATE_CENTER_BASE_URL`
- `DTCALL_UPDATE_CHANNEL`
- `DTCALL_UPDATE_PLATFORM`
- `DTCALL_DEPLOY_ROOT`
- `DTCALL_UPDATE_HEALTHCHECK_URL`
- `DTCALL_UPDATE_HEALTHCHECK_TIMEOUT`

默认情况下无需改动，直接指向：

- `https://www.dtcall.cn`

## 3. 官网侧如何配置版本

需要先部署官网独立项目的最新代码，使其具备更新中心能力。

官网后台的“版本发布”需要维护这些关键字段：

- `version`
- `channel`
- `platform`
- `build`
- `packageUrl`
- `checksum`
- `checksumType`
- `manifestUrl`
- `packageSize`
- `minSupportedVersion`
- `forceUpdate`
- `dockerImageTags`
- `releaseNotesMarkdown`
- `highlights`
- `status=published`

其中最关键的是：

- `packageUrl`：ZIP 更新包下载地址
- `checksum`：ZIP 包 SHA256
- `channel=stable`
- `platform=linux-docker-x64`

只要官网后台发布了一条满足以上条件的版本记录，用户部署实例就能检测到更新。

## 4. 如何制作发布包

先准备好 Docker 镜像，例如：

- `dtcall-web:<version>`
- `dtcall-ai-orchestrator:<version>`

然后执行：

```bash
python scripts/build_release_zip.py --version 1.0.1 --build 20260701.1
```

可选参数：

```bash
python scripts/build_release_zip.py \
  --version 1.0.1 \
  --build 20260701.1 \
  --channel stable \
  --platform linux-docker-x64 \
  --compose-file /path/to/docker-compose.yml \
  --env-example /path/to/.env.example
```

生成物默认位于：

- `dist/releases/dtcall-release-<version>-linux-x86_64.zip`

ZIP 内包含：

- `manifest.json`
- `release-notes.md`
- `checksums.sha256`
- `images/*.tar`
- `compose/docker-compose.yml`
- `scripts/install.sh`
- `scripts/update.sh`
- `scripts/rollback.sh`

## 5. 官网发布流程

标准流程如下：

1. 构建并打好 Docker 镜像
2. 生成 ZIP 发布包
3. 将 ZIP 上传到官网可访问的下载地址
4. 计算 ZIP 的 SHA256
5. 在官网后台新增或更新发布记录
6. 将 `packageUrl`、`checksum`、`releaseNotesMarkdown` 等字段填完整
7. 发布状态设置为 `published`

完成后，客户系统即可从官网检测到更新。

## 6. 客户侧在线更新流程

管理员在左侧底部“更新中心”区域可执行：

- 检查更新
- 查看更新日志
- 立即更新
- 回滚更新
- 导入离线升级包

在线更新执行流程：

1. 从官网读取目标版本元数据
2. 下载 ZIP 包到本地暂存目录
3. 校验 SHA256
4. 解压更新包
5. 校验 `manifest.json`
6. 备份数据库
7. 导入 Docker 镜像
8. 释放到 `/opt/dtcall/releases/<version>`
9. 切换 `/opt/dtcall/current`
10. 执行 `docker compose up -d`
11. 健康检查
12. 成功后记录回滚状态

## 7. 离线导入流程

当客户环境无法稳定访问公网时，支持两种方式：

### 方式 A：后台上传 ZIP

管理员在左侧更新中心直接上传 ZIP 包。

首次启用旧部署时，在宿主机执行一次以下命令即可；无需先手动解压：

```bash
PACKAGE=/path/to/dtcall-release-<version>-linux-x86_64.zip
unzip -p "$PACKAGE" scripts/bootstrap_update_agent.sh | sudo bash -s -- "$PACKAGE"
```

新部署执行 `docker compose up -d` 时会自动启动 `update-agent`。后续页面升级不需要再执行宿主机命令。

### 方式 B：服务器本地导入

先将 ZIP 传到服务器。首次部署或旧版本尚未启动 `update-agent` 时，在宿主机执行：

```bash
PACKAGE=/opt/dtcall/downloads/dtcall-release-<version>-linux-x86_64.zip
unzip -p "$PACKAGE" scripts/bootstrap_update_agent.sh | sudo bash -s -- "$PACKAGE"
```

新部署直接执行 `docker compose up -d` 即可自动启动 `update-agent`。后续页面升级不需要再执行宿主机命令。也可以使用包内脚本：

```bash
./scripts/install.sh /path/to/dtcall-release-1.0.1-linux-x86_64.zip
./scripts/update.sh /opt/dtcall/downloads/dtcall-release-1.0.1-linux-x86_64.zip
```

## 8. 宝塔 Gunicorn 部署更新

宝塔 Python 项目不是 Docker Compose 部署，网页进程不应直接覆盖正在运行的应用代码或重载自身进程。因此请将 ZIP 上传到服务器后，在宝塔终端以 root 执行包内脚本：

```bash
PACKAGE=/www/wwwroot/dtcall/dtcall-release-<version>-linux-x86_64.zip
unzip -p "$PACKAGE" scripts/baota_update.sh | bash -s -- "$PACKAGE"
```

默认约定与当前生产环境一致：

- 项目目录：`/www/wwwroot/dtcall`
- Python 环境：`/www/server/pyporject_evn/dtcall/bin/python`
- 配置文件：`/www/wwwroot/dtcall/.env`

部署路径不同可在同一条命令前覆盖配置：

```bash
env DTCALL_BAOTA_PROJECT_ROOT=/www/wwwroot/dtcall \
    DTCALL_BAOTA_PYTHON=/www/server/pyporject_evn/dtcall/bin/python \
    DTCALL_BAOTA_ENV_FILE=/www/wwwroot/dtcall/.env \
    bash -s -- "$PACKAGE" < <(unzip -p "$PACKAGE" scripts/baota_update.sh)
```

仅上传并解压 ZIP 不会执行数据库迁移。该脚本会校验 ZIP 完整性，备份应用文件和数据库，保留 `.env`、`media`、`runtime`、`staticfiles`、`logs`，随后执行：

```bash
python manage.py migrate --noinput
python manage.py collectstatic --noinput
```

它还会强制确认 `customer.0012_customerorder_expiry_date_and_more`、`department.0003_department_normalized_name_unique` 与 `user.0004_normalize_admin_legacy_timestamps` 已应用，并向 Gunicorn 主进程发送平滑重载。若无法识别 Gunicorn 进程，脚本会明确提示在宝塔项目面板重启一次。

对于当前已经出现 `Unknown column 'mimu_customer_order.expiry_date'` 或 `Unknown column 'department_department.normalized_name'` 的环境，先直接执行：

```bash
cd /www/wwwroot/dtcall
/www/server/pyporject_evn/dtcall/bin/python manage.py migrate --noinput
```

然后验证订单迁移：

```bash
/www/server/pyporject_evn/dtcall/bin/python manage.py showmigrations customer
```

输出中必须有 `[X] 0012_customerorder_expiry_date_and_more`。确认后从宝塔面板重启 Python 项目。验证部门迁移命令：

```bash
/www/server/pyporject_evn/dtcall/bin/python manage.py showmigrations department
```

输出中必须有 `[X] 0003_department_normalized_name_unique`。

## 9. 回滚与业务连续性

为保证数据不丢失和业务连续性，当前方案已经实现：

- 升级前数据库备份
- 版本目录隔离
- `current` 软链接切换
- 升级失败自动切回旧版本目录
- 切回后重新执行旧版本 Compose 启动
- 管理员可手动触发回滚

手动回滚命令：

```bash
python manage.py rollback_update
```

或：

```bash
./scripts/rollback.sh
```

## 10. 生产建议

建议生产环境统一约定：

- 发布根目录：`/opt/dtcall`
- 共享目录：
  - `/opt/dtcall/shared/env`
  - `/opt/dtcall/shared/media`
  - `/opt/dtcall/shared/backups`
  - `/opt/dtcall/shared/runtime`

同时建议在 Compose 中将数据库、媒体、运行时文件全部挂载到 shared 目录，不要写在版本目录内部。

## 11. 当前限制

当前代码已经完成更新中心主链路，但仍建议你在正式交付前保证以下事项：

- 官网独立项目必须先部署到 `www.dtcall.cn`
- 官网后台发布数据必须维护准确
- ZIP 包内的 Compose 文件必须与生产挂载路径一致
- Docker 镜像需要提前构建并可被 `docker save` 导出
- 宝塔部署应使用 `baota_update.sh`，不能使用 Docker 的网页更新代理流程
