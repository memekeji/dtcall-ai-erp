# DTCall 发行代码保护

本地源码、开发容器和日常调试保持明文。本仓库的 Dockerfile 是开发构建；官网发布的离线 ZIP 则包含 Cython 编译后的授权、部署身份、统计/采集和核心功能模块。发行 Docker Compose 只从已签名、已编译的 ZIP 构建，Docker 最终镜像不包含这些模块的 Python、Cython 生成 C 文件或编译缓存。

此方式是本机 ABI 绑定的原生扩展编译，不是加密。具备运行权限的人仍可能分析、调试或替换发行物；许可证和签名验证提高绕过成本，不能绝对阻止反编译、管理员篡改或 AI 辅助修改。不得把未来需要保密的实现放进公开仓库，即使经过编译。

## 受控 Linux 发布环境

官方目标固定为 Linux x86_64、CPython 3.11。Windows 本地可编辑源码，不要从 Windows 生成可发布 ZIP。发布环境安装项目依赖和 requirements-release.txt，并准备：

- 单独保管的 Ed25519 发行签名私钥 Base64 文件。
- 官网部署授权签名公钥 Base64 文件。它是公钥，可进入发行包。
- ZIP 的版本、BUILD、中文更新说明，以及核验过的离线语音模型。

首次创建发行签名密钥：

    python scripts/generate_release_key.py --private-key-file /受控路径/dtcall-release.key

安全保存终端输出的公钥并通过独立受信渠道固定；私钥只能留在受控发布环境。密钥轮换需要先通过已信任的更新或其他带外管理流程分发新公钥。第一次安装没有已固定的发行公钥时，部署方必须从独立可信渠道取得并配置，不得把 ZIP 中自带的 key 当成信任根。

构建示例：

    python scripts/build_release_zip.py --version 1.2.3 --build 20261210.1 --license-public-key-file /受控路径/license-public.key --release-signing-key-file /受控路径/dtcall-release.key --release-notes-file /受控路径/release-notes.md

构建器拒绝覆盖现有版本包，先在隔离临时目录编译并删除受保护源码，再签署整个不可变树、运行原生扩展导入和签名自检，最后生成 ZIP 校验表。缺少 Cython/签名密钥/编译器、模块未全部编译或自检失败均停止构建。包及校验文件只能存放在 dist/releases/，之后还要按项目发布规则单独验证所有 ZIP 校验和及语音模型校验。

CI 用临时密钥进行真实 Linux 原生扩展编译测试；CI 生成物不可用于客户部署，CI 不发布官网。生产 Docker 镜像由已保护 ZIP 的 Compose 文件构建，运行时进行签名与二进制校验。初始信任、密钥保管、官网 v3 商业权限签发仍需发布运维按授权流程办理。

## 商业授权协议

新版发行物请求官网 v3 签名许可。官网登记默认只发放 internal/evaluation；管理员必须明确设置 commercial 及功能白名单才允许生产写入。每次发行时，需将经独立核验的官网授权公钥传给构建器；不得使用官网服务器私钥作为客户端密钥。开发源码保留旧版 MIT 权利的用户无法被新许可追溯剥夺已取得的权利。

## 发布前离线核验

在持有受信公钥的机器上运行以下命令，校验器只读取 ZIP，不执行候选代码。正式发布前，包内说明的版本/BUILD 必须与参数一致，且官网上传仍须当次外部发布授权码。

    python scripts/verify_release_package.py --package dist/releases/dtcall-release-1.2.3-linux-x86_64.zip --release-public-key-file /受信路径/release-public.key --version 1.2.3 --build 20261210.1

CI 所有签名密钥均为临时测试密钥，验证后的包不上传、不发布官网，也不可作为正式商业发行包。保护专用 CI 验证真正的原生链接、Django 模块导入/管理命令发现和 Docker 每一层的源码残留。

首次从旧版明文部署迁移时，应从已审计的本仓库提交带外安装验证器，设置 DTCALL_TRUSTED_VERIFIER_ROOT 指向该受信目录，同时设置 DTCALL_RELEASE_PUBLIC_KEY_FILE 指向独立核对过的发行公钥。宝塔使用现有项目 Python 3.11，Docker 首装脚本可通过 DTCALL_VERIFY_PYTHON 指定安装了 cryptography 的 Python 3.11。不能仅解压候选 ZIP 并把其代码作为验证器。后续更新默认使用当前已安装的验证器与固定公钥。

发布脚本会在隐藏读取本次授权码前验证签名、版本、BUILD、所有文件、语音模型和更新说明一致性；命令还必须提供 --release-public-key-file。开发、签名、测试与官网发布工具不随客户更新包分发。
