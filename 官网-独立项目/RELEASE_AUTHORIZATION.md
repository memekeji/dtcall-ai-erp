# 官网限时发布授权

## 使用

登录官网管理后台，在“版本发布 → 外部发布授权”中选择 1 小时、24 小时（默认）或 7 天有效期，点击“生成授权码”。明文只在生成响应中展示，离开页面后不能再次查看。后台授权列表显示签发人、签发时间、失效时间及撤销状态，可以随时撤销。

新版官网启动时会为内置“系统管理员”角色补回缺失的 `releases` 权限并保存；其他角色不会自动获得该权限。后台用户的角色名称必须与角色配置名称对应，更新角色权限后需重新登录。

每次向官网发布 DTCall 更新前，发布人员必须向用户询问本次使用的授权码，并在本地终端通过发布脚本的隐藏输入填写。脚本不使用管理员账号密码、不缓存授权码，也不从环境配置或命令参数读取授权码。

```powershell
python scripts/publish_official_release.py --package dist/releases/dtcall-release-VERSION-linux-x86_64.zip --release-notes release-notes.md --version VERSION --build BUILD
```

上面的脚本位于 DTCall 主项目根目录，命令需在主项目运行。包和说明应先准备并通过校验，再由用户提供授权码发布。官网服务必须先部署包含以下接口的新版本，否则脚本会报错停止；不会回退到管理员密码登录。

## API

管理接口要求现有后台登录会话，并校验该会话角色具有 `releases` 权限：

- `GET /api/admin/release-authorizations`：列出元数据，不返回明文和哈希。
- `POST /api/admin/release-authorizations`：接收 `{"validity":"1h|24h|7d"}`，返回一次性展示的 `code` 及签发元数据。
- `DELETE /api/admin/release-authorizations/{id}`：撤销授权码。

发布接口通过 `Authorization: Bearer <授权码>` 认证：

- `POST /api/publisher/releases/upload`：复用原更新包上传和验证逻辑。
- `POST /api/publisher/releases`：接收单个版本对象，校验关联包后追加发布记录；不能修改或删除历史版本。版本、渠道、平台重复返回 409。

授权码由 Go `crypto/rand` 生成，只在现有官网 JSON/MySQL 存储中保留 SHA-256 哈希，支持重启后保持有效。授权码不是后台会话，不能调用用户、站点配置、日志、历史版本编辑或授权签发接口。撤销或到期后，新的发布请求返回 401。

## 部署与校验

使用官网现有构建流程运行 `npm run build`，输出 `dist/dtcall-official-site`（Linux amd64）。替换官网现有服务二进制并重启时保留原数据库配置、`storage/` 和包目录。新增字段复用现有站点存储，无需新建数据库表。

测试：`go test -C backend ./...`、`npm --prefix frontend run typecheck`、`npm --prefix frontend run test:e2e`。DTCall 发布客户端测试在主项目执行：`python -m unittest scripts.test_publish_official_release -v`。

仅完成本地代码、测试或构建不能声称已部署。应确认线上后台能生成授权码、未授权请求被拒绝，再使用用户当次提供的授权码发布，最后核验官网更新记录和下载文件 SHA-256。
