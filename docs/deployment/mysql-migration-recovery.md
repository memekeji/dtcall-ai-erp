# MySQL 迁移恢复

启动、手动升级和宝塔在线更新均通过 `prepare_database` 执行迁移。这个入口先加数据库锁，并在已有业务库上验证迁移前备份。暂时性的 MySQL 连接错误、死锁和语句锁等待超时最多重试两次；重试会重新连接、获取锁和读取迁移历史，同一次执行不会反复创建已验证的备份。

结构迁移依据实际表、列、索引和约束恢复。数据步骤另有数据库检查点：

- 新写的数据库内数据转换使用 `migrations.RunPython(forwards, backwards, atomic=True)`，通过 `schema_editor.connection.alias` 访问当前数据库。函数只能读写同一数据库的事务型表，不得执行 DDL、发请求、写文件或产生其他外部副作用。数据和完成标记同一事务提交，进程中断后能判断应重做还是跳过。
- 普通 `RunPython`、`RunSQL` 和 `SeparateDatabaseAndState` 保持原来的执行方式。若程序已记录开始、却无法确认是否完成，自动恢复会停在具体迁移和步骤，不会猜测。迁移一旦分发，不要修改已执行或未完成的迁移文件；通过新迁移修正。
- `dtcall_migration_checkpoint` 是内部恢复表，随同数据库备份及恢复。不要清空它、改 `django_migrations` 或用 `--fake` 绕过错误。对于此机制上线前就中断、没有检查点的自定义脚本，程序仍无法证明过去是否已经执行。

遇到永久性冲突时，保留备份，获取数据库错误和迁移步骤，先在备份副本上验证修复。排除故障后，使用项目虚拟环境执行 `python manage.py prepare_database`，成功后再启动 Web。
