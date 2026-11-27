# 官网更新日志与自动发布实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在官网增加清楚易找的更新日志主导航及发布页，并让 dtcall 每次 main 分支更新经过现有 CI 验证后自动生成更新包与中文日志、调用官网现有管理 API 发布，同时将规则写入 dtcall/AGENTS.md。

**Architecture:** 官网页面复用 `/updates` 与既有 releases API；把日志呈现为响应式版本列表并进入网站生成页清单。自动发布仅扩展现有 GitHub Actions CI：依赖全部检查通过、恢复受校验的语音模型、构建标准更新 ZIP、再使用 Actions Secrets 中的官网管理账号调用当前登录/上传/保存 API。使用 Python 标准库小型客户端和本地 HTTP 测试验证发布顺序、数据保留及错误，不引入依赖。

**Tech Stack:** React 18、TypeScript、Vite、现有 CSS/Playwright、Go net/http/httptest、Python 标准库、GitHub Actions。

---

### 任务 1：更新日志主导航和版本阅读页

**文件：**
- 修改：`官网-独立项目/frontend/src/App.tsx`
- 修改：`官网-独立项目/backend/internal/app/app.go`
- 修改：`官网-独立项目/frontend/src/HomePage.tsx`
- 修改：`官网-独立项目/frontend/src/public-site.css`
- 测试：`官网-独立项目/frontend/e2e/public-site.spec.ts`
- 生成：`官网-独立项目/frontend/dist/updates/index.html`

**步骤 1：先完善 Playwright 回归测试。**

在现有更新页用例中，验证“更新日志”出现在官网桌面主导航和窄屏菜单；使用两个发布版本检查版本顺序、完整 Markdown 说明、日期、SHA-256 与各自下载链接；检查空列表提示不显示无效下载链接，并覆盖移动端无横向溢出。

**步骤 2：验证回归测试红灯。**

运行：`npm --prefix 官网-独立项目/frontend run test:e2e -- --grep 更新日志`

预期：新导航断言失败，确认测试对缺失功能有效。

**步骤 3：实现最小官网改动。**

将默认主导航项目标题“更新中心”调整为“更新日志”；在主站页头的站点导航和移动导航中包含更新链接，保留现有首页更新中心链接。将 `/updates` 呈现为按版本整理的清楚阅读列表，呈现可用的完整更新说明及已有安全下载信息，并提供发布数据为空时的清晰状态。使用项目现有组件、CSS 和真实 API 数据，不添加 Markdown 依赖。

**步骤 4：再运行更新日志回归测试。**

运行：`npm --prefix 官网-独立项目/frontend run test:e2e -- --grep 更新日志`

预期：匹配用例通过。运行 `npm --prefix 官网-独立项目/frontend run build` 验证 TypeScript 与 `/updates` 静态页生成正常。

**步骤 5：提交官网更改。**

运行 `git add -- ...` 后，以中文提交标题 `新增官网更新日志导航和发布页` 提交任务 1 涉及的已跟踪源码、测试及所需生成物。已经存在于工作区的其他更改不得加入。

### 任务 2：可测试的官网版本发布客户端

**文件：**
- 新增：`scripts/publish_official_release.py`
- 新增：`scripts/test_publish_official_release.py`

**步骤 1：新增只使用标准库的本地 HTTP 测试。**

用 `unittest` 与本地 `ThreadingHTTPServer` 假官网验证管理登录、multipart 更新包上传、读取现有后台版本列表并追加新版本，以及 PUT 保存完整列表；另测 401/500 或格式错误会中断发布且以非零异常失败，不输出账号密码或 token。服务器地址、文件名、版本与凭据由测试动态传入。

**步骤 2：验证测试红灯。**

运行：`python -m unittest scripts.test_publish_official_release -v`

预期：目标模块缺失，测试失败。

**步骤 3：实现最小发布客户端。**

使用 `urllib.request` 实现有超时和 HTTP 状态检查的 JSON 请求、临时会话 token、发布 ZIP multipart 上传，以及基于已有 JSON 清单的版本记录追加。通过命令行参数和环境变量接收 API 基址、账号、密码、ZIP 文件、版本号、构建号和 Markdown 更新说明。缺少配置立即失败；成功返回版本号和官网发布地址，不打印秘密。使用 SHA-256 计算新记录 checksum，必要时使用上传响应中的官方 packageName 和 packageURL；保留所有既有版本并经现有 `PUT /api/admin/releases` 保存。

**步骤 4：再次运行发布客户端测试。**

运行：`python -m unittest scripts.test_publish_official_release -v`

预期：全部用例通过，含失败传播、旧版保留与请求次序断言。

**步骤 5：提交客户端与测试。**

用中文提交标题 `新增官网版本自动发布客户端` 提交两个新文件。

### 任务 3：在现有正式分支 CI 中构建并发布

**文件：**
- 修改：`.github/workflows/ci.yml`
- 修改：`AGENTS.md`

**步骤 1：先在客户端测试后补充 CI/规则静态测试。**

为现有 Python 测试增加断言：发布工作流只在 `main` 的 push、并依赖两组既有测试后触发；构建使用 `manage.py setup_voice`、现有 `scripts/build_release_zip.py` 与本次推送 Git 提交生成的日志文件；发布过程通过两个精确 Secrets 调用客户端。确认项目根规则明确要求每次 dtcall 功能或修复更新均随正式分支发布更新说明及其配套更新包。使用轻量 YAML 解析器（仅若当前 Python 环境已安装）或既有静态断言避免增加依赖。

**步骤 2：验证新增断言红灯。**

运行：`python -m unittest scripts.test_publish_official_release -v`

预期：新规则/工作流断言因 CI job 与规则尚未出现而失败。

**步骤 3：实现 main 发布 job 和项目规则。**

将 job 追加至现有 workflow，仅在 `github.ref == 'refs/heads/main'` 时运行，并 `needs: [test-and-audit, crm-postgresql-model-tests]`。完整 checkout 历史；安装构建所需 requirements；为本次 main push 范围内提交生成中文条目并拒绝空更新说明；设置基于 UTC 日期与 workflow `run_number` 的版本/build；调用语音模型安装和 ZIP 构建工具；运行已有发布 ZIP 选择/校验测试并确认 manifest 版本匹配；最后才从 Actions Secrets 读取官网账号并调用新客户端。任何一步失败均使 job 失败，不因 secret 缺失跳过；不将凭据传给模型下载工具，不把它们写入文件或 artifact。发布规则明确日志应真实、中文并随对应更新包一起发布，不能把失败状态报告为发布成功。

**步骤 4：重新运行红绿回归及 workflow 解析。**

运行：`python -m unittest scripts.test_publish_official_release -v` 与 `python -m unittest scripts.test_build_release_zip -v`；另用已安装 YAML 解析器解析 `.github/workflows/ci.yml`。预期均通过。

**步骤 5：提交发布流水线及规则。**

用中文提交标题 `配置正式版本自动发布官网` 提交 workflow、规则和对应测试。

### 任务 4：端到端回归与视觉检查

**文件：**任务 1–3 的改动文件；不添加临时文件。

**步骤 1：运行完整官网前端 E2E。**

运行：`npm --prefix 官网-独立项目/frontend run test:e2e`

预期：chromium 与 mobile 两个项目所有测试通过。

**步骤 2：运行官网类型与 Go 测试。**

运行：`npm --prefix 官网-独立项目 run typecheck`

预期：前端 `tsc` 与 Go `go test ./...` 全通过。

**步骤 3：运行独立发布客户端及 ZIP 构建器测试。**

运行：`python -m unittest scripts.test_publish_official_release scripts.test_build_release_zip -v`

预期：发布请求流程、失败处理、旧版本保留及发行包选择行为全通过。

**步骤 4：进行桌面和窄屏截图检查。**

使用已安装的 Playwright 在任务 1 配置的公开页开发服务器（测试会自动启动）各捕获一张 `/updates` 页面截图；确认导航名称、真实发布层级与说明、下载动作、空状态以及 390px 窄屏下无内容溢出。针对可见缺陷修正并重跑相关测试和 detector。

**步骤 5：最终检查且不发布线上生产。**

重新查看 `git status --short` 和计划中提交的文件，确认先前用户工作区修改仍为未提交且未被暂存；保留既有的无关未跟踪文件。确保本次任务仅本地提交，没有访问需管理员凭据的官网发布端点，也没有伪造生产发布成功。
