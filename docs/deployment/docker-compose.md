# Docker Compose 部署

## 基础启动

基础 Compose 不启动 ONLYOFFICE，也不要求 `ONLYOFFICE_JWT_SECRET`。先在 `.env` 中填写 Django、PostgreSQL 和 Redis 密钥，然后执行：

```bash
docker compose up -d
```

基础服务包含数据库迁移和一次性静态资源收集，Web、Worker 和 Beat 会等待这两个步骤成功。

更新代理也会随基础 Compose 自动启动。它只在 Compose 内部网络暴露健康检查端口，Web 不挂载宿主发布目录和 Docker Socket。若页面提示代理未启用，请在项目目录执行 `docker compose up -d update-agent`，再用 `docker compose logs --tail=100 update-agent` 检查原因。

## 可选 ONLYOFFICE

ONLYOFFICE 使用独立 override 文件。启用前在 `.env` 中设置非空的 `ONLYOFFICE_JWT_SECRET`；Web 会使用 Docker 内部地址 `http://onlyoffice`，服务端口仅绑定宿主机 `127.0.0.1`。唯一的启用命令是：

```bash
docker compose -f docker-compose.yml -f docker-compose.onlyoffice.yml up -d
```

不要只使用基础命令启用 ONLYOFFICE，也不要把 OnlyOffice 服务配置复制回基础 Compose。
