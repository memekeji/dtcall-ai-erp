# B2B CRM 私有化部署

## 上线前

1. 备份 PostgreSQL、用户上传目录和系统服务配置。
2. 执行 `python manage.py check`、`python manage.py migrate --plan` 和 `python manage.py migrate`。
3. 先运行 `python manage.py backfill_b2b_crm --dry-run --report crm-backfill-preview.json`，处理报告中的无效负责人。
4. 执行 `python manage.py backfill_b2b_crm --report crm-backfill-result.json`，复核客户数、团队成员数和商机数。

## 后台任务

- CRM Outbox：持续运行 `python manage.py process_crm_events`。
- 每日预测：在业务日结束后运行 `python manage.py snapshot_crm_forecast`。
- 定期回测：运行 `python manage.py backtest_crm_forecast --start YYYY-MM-DD --end YYYY-MM-DD`。

## 渠道配置

短信和外部服务在“系统管理 / 服务配置”中维护；密钥在页面和就绪检查中脱敏。邮件、企微、SIP 和 Webhook 仅在就绪状态为 `ready` 时发送。`accepted` 只表示供应商明确受理，不代表最终送达，最终状态应由签名回调更新。

## 回滚

停止 Web、Worker 和 Beat，恢复同一时间点的数据库与上传目录备份，再部署上一个应用镜像。Outbox 和预测快照均为持久记录，禁止只回滚数据库或只回滚应用。回滚后先以 `--dry-run` 重新执行回填对账。
