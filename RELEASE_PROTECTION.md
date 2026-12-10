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
