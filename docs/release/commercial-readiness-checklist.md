# 商业化上线检查清单

## 发布门禁

- 使用 PostgreSQL 14+ 与 pgvector 镜像，Redis 开启认证并使用持久化卷。
- `DEBUG=False`，配置独立 `DJANGO_SECRET_KEY`、HTTPS 域名、Cookie 安全项与 HSTS。
- 生成独立 `MARKETING_CREDENTIAL_KEY`，不得复用 Django 密钥；旧版本密钥仅用于轮换解密。
- 执行 `python manage.py migrate --noinput`、`python manage.py check --deploy` 与 `python manage.py collectstatic --noinput`。
- 启动 Web、采集 Worker、营销 Worker、知识库 Worker、AI 编排、项目风险刷新和备份调度器。
- 配置日志集中存储、异常告警、磁盘容量、数据库连接、Worker 心跳、队列积压与渠道失败率监控。

## 获客与营销

- 对每个公开来源完成使用条款、授权范围、限流和 robots/站点规则审查。
- 执行 `python manage.py check_acquisition_readiness --json --require worker`。
- 执行 `python manage.py check_marketing_readiness --json --require worker --require ai`。
- 受限来源、短信、SIP、企业微信等渠道必须完成受控现场验证；无服务商消息 ID 不得标记成功。
- 使用内部测试联系人完成采集、合并、字段证据、质量判定、公海入池、受众冻结、审批、触达、回执、退订和投诉回归。
- 确认抑制名单、频控、静默时段、幂等回调、暂停与取消在每次发送前生效。

## AI 与知识库

- 至少配置一个启用的对话模型和嵌入模型，验证密钥、模型名称、接口地址与超时。
- 上传 PDF、Word、Excel、PPT 与纯文本样本，确认解析、分块、向量化、版本切换和失败重试。
- 在 PostgreSQL 执行 `SELECT extversion FROM pg_extension WHERE extname='vector';` 并确认 HNSW 索引存在。
- 验证私有、部门、成员和公开知识库权限，确保检索结果不越权。
- 用可追溯问题回测全局助手，确认答案包含真实引用且无命中时明确返回无资料。

## 审批与业务闭环

- 执行 `python manage.py ensure_default_flows`，确认合同、采购、报销和工作汇报默认流程存在且不可删除。
- 回归提交、撤回、待审批、通过、驳回、抄送、业务状态同步与审批审计。
- 验证工作汇报 AI 总结仅使用用户有权查看的汇报数据。
- 验证核心模块不可关闭、依赖冲突会阻断、关闭模块菜单隐藏且直接 URL 返回 403。

## 备份与恢复

- 创建每日完整备份策略，生产建议保留至少 30 份，并将 `media/backups` 同步到独立存储。
- 执行 `python manage.py create_backup --name 上线前备份`，记录文件大小和 SHA-256。
- 在界面执行“校验”和“恢复演练”；PostgreSQL 演练账号必须具备创建/删除临时数据库权限。
- 只有校验与演练均通过后才能还原；管理员必须输入完整备份名称二次确认。
- 回测保留清理不会删除保留窗口内文件，失败记录会留存且同一调度槽允许重试。

## 回归命令

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test --verbosity 1
python manage.py check_acquisition_readiness --json
python manage.py check_marketing_readiness --json
docker compose config
```

## 回滚

1. 暂停营销活动并停止所有非 Web Worker。
2. 创建并校验回滚前备份，保留当前代码版本、迁移版本和镜像标签。
3. 回滚应用镜像；数据库迁移只有在经过独立恢复演练后才允许反向执行。
4. 依次恢复 Web、知识库、采集和营销 Worker，重新执行就绪检查。
5. 不删除受众快照、投递尝试、Webhook、字段证据、审批或备份审计记录。
