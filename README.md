# DT企业智能管理系统

## 项目概述

DT企业智能管理系统是一套基于Django 5.2框架开发的企业级数字化管理平台，旨在为企业提供全方位的智能化管理解决方案。该系统集成了用户管理、客户关系管理、合同管理、财务管理、生产管理、项目管理、办公自动化、人工智能、任务管理、消息管理、企业管理、公共模块、部门管理、岗位管理、企业网盘、个人办公、系统管理、蜘蛛爬虫、工作流、财务扩展模块、审批模块、首页等二十二个核心功能模块（部分模块为占位或精简实现，完整功能持续迭代中），通过深度融合人工智能技术，帮助企业实现业务流程的智能化升级，提升管理效率，降低运营成本。

系统采用模块化架构设计，各功能模块之间高内聚低耦合，既可独立运行又能协同工作，便于企业根据实际需求进行灵活配置和扩展。系统同时支持私有化部署和云端部署，能够适应不同规模和类型企业的管理需求。无论是中小型企业的日常管理，还是大型集团的复杂业务流程，DT企业智能管理系统都能提供成熟稳定的解决方案。

## 技术架构

### 后端技术栈

DT企业智能管理系统的后端采用业界成熟的Django框架构建，充分利用其强大的ORM系统、完善的认证授权机制以及丰富的第三方扩展生态。系统要求Python 3.8及以上版本运行环境，推荐使用Python 3.10或3.11以获得最佳性能体验。Django 5.2版本带来了诸多新特性和性能优化，包括更高效的数据库查询、改进的异步支持以及增强的安全特性，为系统的稳定运行提供了坚实基础。

在数据库层面，系统使用PostgreSQL 10及以上版本作为主数据库，PostgreSQL以其卓越的数据完整性保障、丰富的数据类型支持以及强大的扩展能力而著称。系统完全支持PostgreSQL 10及更高版本的所有特性，并针对大规模数据场景进行了专项优化。对于缓存和会话存储，系统集成Redis 6及以上版本，通过高性能的内存缓存机制显著提升系统响应速度，有效降低数据库访问压力。

系统提供完整的RESTful API接口，基于Django REST Framework构建，支持多种认证方式，包括SimpleJWT令牌认证、Session认证以及OAuth2.0认证。API文档采用OpenAPI规范生成，便于第三方系统集成和前端开发对接。所有API接口均经过严格的权限校验，确保数据安全。

### 前端技术栈

前端界面采用LayUI 2.8+作为主要UI框架，LayUI是一款经典的开源前端组件库，以其简洁优雅的设计风格和丰富的组件生态受到国内开发者的广泛认可。系统充分利用LayUI提供的表单、表格、弹层、导航等组件，构建了功能完善、交互流畅的用户界面。同时，系统集成了ECharts图表库，用于数据可视化展示，包括各类统计报表、趋势分析图表以及实时监控大屏。

在文件处理方面，系统内置了完善的Office文档在线预览功能，支持Word、Excel、PowerPoint、PDF等常见文档格式的浏览器内预览，无需下载即可在线查阅。此外，系统还支持图片、音视频等多种媒体格式的在线预览，满足企业日常办公的多样化需求。

### 第三方服务集成

DT企业智能管理系统深度集成了多种主流云存储服务，包括阿里云OSS、腾讯云COS、百度云BOS、七牛云Kodo、AWS S3以及WebDAV协议存储。企业可以根据现有IT基础设施和成本考量灵活选择云存储服务商，系统提供统一的文件上传、下载、预览接口，屏蔽底层存储差异，简化开发和使用复杂度。

在人工智能领域，系统支持接入多种主流大语言模型和AI服务，包括OpenAI GPT系列、Azure OpenAI、Anthropic Claude、Google Gemini、百度文心一言、阿里通义千问、腾讯混元、DeepSeek以及字节豆包等。同时，系统还支持本地模型部署，满足数据安全要求较高的企业场景。通过统一的AI接口封装，开发者可以便捷地在业务场景中集成AI能力。

语音服务方面，系统集成了语音转文字（STT）功能，支持多种语音识别服务，可应用于会议记录、语音输入、智能客服等场景。在工业数据采集领域，系统支持MQTT、Modbus、OPC UA等主流工业协议，能够对接各类生产设备和传感器，实现生产数据的实时采集和监控。

## 核心功能模块

### 离线中文语音

数字助手默认使用 Sherpa-ONNX 运行 SenseVoice 中文识别和 Kokoro 中文神经语音合成，不需要 API 密钥、外部免费额度或联网调用。完整发布包包含校验过的模型与许可文件，部署时安装 `requirements.txt` 和系统依赖 `ffmpeg`；Docker 镜像和宝塔更新脚本已包含这些步骤。源码部署可运行 `python manage.py setup_voice` 下载固定版本模型，安装后离线使用。

浏览器通过 HTTPS 或 localhost 获取麦克风权限，录音最长 60 秒。点击麦克风开始/结束录音，识别内容提交给现有 AI 助手，回复自动播报。对话理解仍使用项目配置的 AI 模型；语音识别及合成本身在本机完成。播报设置提供自然、舒缓、明快三种语速，数字人嘴型随实际音量变化。

模型按需加载并在每个 Gunicorn worker 内缓存；`VOICE_NUM_THREADS` 默认 2。模型文件约数百 MB，实际内存及延迟取决于 CPU、文本长度和并发 worker 数量，部署时应预留相应资源。不能把免费模型理解为服务器资源免费。

模型来源与许可：SenseVoice 源项目 [FunAudioLLM/SenseVoice](https://github.com/FunAudioLLM/SenseVoice)（MIT）；Kokoro 源项目 [hexgrad/kokoro](https://github.com/hexgrad/kokoro)（Apache-2.0）；推理库及 ONNX 模型发行 [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)（Apache-2.0）。原始许可随模型保留在 `runtime/voice`。语音模型版本随发布包固定，升级需同步 settings 配置。

### 用户与权限管理模块

用户与权限管理是企业级应用的基础模块，DT系统在这方面提供了完整成熟的解决方案。用户认证支持用户名密码登录、验证码验证以及多因素认证等多种方式，有效保障账户安全。系统采用基于RBAC（角色权限控制）的权限模型，支持细粒度的权限分配，可精确到菜单、按钮乃至数据字段级别。

组织架构管理功能涵盖部门管理、岗位管理和员工档案管理三个维度。部门管理支持树形结构的无限级嵌套，适应复杂的企业组织架构。岗位管理提供了完整的职位体系定义，包括职级、职称、岗位职责等信息的维护。员工档案管理则记录了员工的入职信息、工作经历、教育背景、调动记录、奖惩记录等完整的人事数据。

员工关怀功能是系统的特色模块之一，支持通过定时任务扩展（当前提供生日问候任务与管理命令），以及定期回访计划制定等功能，体现企业以人为本的管理理念。系统还内置了完整的操作日志记录功能，追踪记录所有用户的关键操作，为安全审计提供数据支撑。

### 客户关系管理模块

客户关系管理是DT系统的核心业务模块之一，提供了从线索获取到成交转化再到售后服务的全生命周期管理能力。客户信息管理支持维护客户的基本资料、联系信息、企业背景等完整档案，并支持自定义字段扩展，满足不同行业客户的差异化需求。

客户公海功能实现了公共客户资源池的管理，支持客户的领取、分配、回收等操作。通过公海机制，系统确保了客户资源在销售团队中的合理流动，避免客户资源的闲置和浪费。客户分类管理提供了多维度的分类体系，包括客户等级、行业分类、来源渠道等，便于销售人员精准定位目标客户。

联系人管理功能维护了客户方的关键联系人信息，包括联系人姓名、职位、联系方式、决策权限等，为商务沟通和关系维护提供支持。跟进记录功能完整记录了每一次客户拜访和沟通的详情，支持文字记录、附件上传以及下次跟进计划制定。

订单管理和合同管理功能实现了销售业务的闭环管理。订单支持从创建到履约的全流程跟踪，包括订单状态流转、物流信息更新、收货确认等环节。合同管理支持合同的起草、审批、签署、归档全流程，并与订单、发票等业务模块实现数据联动。

发票管理功能支持发票的开具、作废以及回款跟踪，与财务模块深度集成。拨号记录功能记录了每一次电话沟通的详情，支持通话状态追踪和拨打结果统计。自定义字段功能允许企业根据自身业务需求，在客户、跟进记录、订单等实体上添加自定义字段，灵活扩展系统能力。

此外，系统提供可插拔公开数据源采集架构，首期接入国家企业信用信息公示、ICP备案、公开招投标、公开招聘与企业官网等合法来源。受限来源只有在完成授权、限流与现场验证后才可启用，系统不会把未验证连接器标记为采集成功。

### 合同管理模块

合同管理模块提供了销售合同和采购合同的统一管理能力。销售合同支持从起草到归档的完整生命周期管理，包括合同文本编辑、参与人员指派、审批流程流转、电子签署集成以及归档存储等环节。采购合同管理则支持供应商管理、采购条款约定、付款计划制定等功能。

产品管理功能实现了合同与产品服务的关联，支持产品目录维护、单价管理、库存联动等能力。付款管理功能提供了付款计划的制定和回款记录的追踪，支持多期付款、分期收款等复杂场景。供应商管理功能维护了完整的供应商信息库，包括供应商资质、合作历史、评价记录等内容。

### 财务管理模块

财务管理模块涵盖了企业日常财务管理的核心需求，包括报销管理、发票管理、回款管理和财务统计四个主要功能。报销管理支持费用申请、审批、打款的完整流程，涵盖差旅费、业务招待费、办公用品采购等多种费用类型。审批流程可根据企业规模和管理需求灵活配置，支持多级审批、条件分支等复杂场景。

发票管理功能支持进项发票和销项发票的统一管理，实现发票的登记、查验、认证、作废等操作。系统支持与国家税务系统对接，实现发票信息的自动获取和验真。回款管理功能记录了每一笔回款的详细信息，支持账期管理、催收提醒、坏账处理等能力。

财务统计功能提供了多维度的财务报表和分析，包括费用统计、收入统计、利润分析、现金流分析等。系统支持自定义报表配置，满足不同层级管理者的数据需求。所有统计数据均支持图形化展示，便于决策层快速把握财务状况。

### 生产管理模块

生产管理模块面向制造型企业，提供从生产计划到成品入库的完整生产流程管理能力。工序管理功能定义了基本的生产工序，支持工序集的组合配置以及工艺路线的设计，为生产排程提供基础数据。设备管理功能维护了完整的设备档案，包括设备基本信息、技术参数、运行状态、维护保养记录等。

生产计划功能支持生产任务的下达和排程计划的制定，支持插单、改单等灵活调度需求。BOM管理功能实现了物料清单的维护和成本核算，支持多级BOM结构，满足复杂产品的生产需求。数据采集功能通过MQTT、Modbus等工业协议对接生产设备和传感器，实现生产数据的实时采集和统计分析。

质量管理功能支持质量标准的设定和检验记录的维护，包括来料检验、过程检验、成品检验等环节。SOP管理功能维护了标准作业程序文档，并支持执行跟踪和合规检查。领料管理功能实现了领料申请、材料出库、退料处理的完整流程。完工申报功能支持产成品的完工报告和红冲处理。成品入库功能则完成了产品入库的登记和库存更新。

### 项目管理模块

项目管理模块为企业的项目型业务提供支持，实现了从项目立项到结项的完整生命周期管理。项目立项功能支持项目信息的登记、团队成员的指派、里程碑节点的设定等。进度跟踪功能实时展示项目的执行状态，支持与计划进度进行对比分析。

任务管理功能实现了任务的分解、指派和跟踪，支持任务优先级设定、进度更新、工时填报等操作。项目文档管理功能提供了项目相关文档的集中存储和共享，支持版本控制和权限管理。工时记录功能记录了团队成员在项目上的实际投入，支持工时统计和成本核算。

### 办公自动化模块

办公自动化模块提供了企业日常行政办公所需的各项功能。审批流程功能支持自定义审批流程的配置，包括审批类型、审批节点、审批条件、审批人规则等要素，支持会签、或签等多种审批模式。会议管理功能实现了会议室的预订、会议安排的制定以及会议纪要的记录，支持会议通知推送和参会提醒。

消息通知功能支持系统消息、公告通知、邮件通知等多种通知方式，支持按部门、角色、个人等维度进行精准推送。工作日程功能提供了个人日程的安排和提醒设置，支持日程共享和团队协调。审批记录功能保存了所有审批的完整历史，支持追溯查询和统计分析。

### 任务管理与消息管理模块

任务管理模块提供了轻量级的任务管理能力，支持任务的创建、指派、跟踪和完成，适用于跨部门协作和日常工作任务的管理。消息管理模块则实现了系统消息的统一管理和推送，支持消息分类、消息模板、消息阅读状态追踪等功能。

### 企业管理与公共模块

企业管理模块实现了企业主体的信息管理，包括企业基本信息、证照信息、联系方式等的维护。公共模块提供了系统级的公共服务，包括基础数据管理、缓存服务、数据整合等功能，是其他业务模块的公共能力支撑。

### 部门管理与岗位管理模块

部门管理模块实现了企业部门架构的维护，支持部门的增删改查、部门负责人指派、部门间层级关系设置等功能。岗位管理模块提供了岗位体系的管理，包括岗位的创建、岗位描述的编写、任职条件的设定以及岗位与员工关系的维护。

### 企业网盘模块

企业网盘模块为企业提供了安全高效的文件存储和共享服务。文件管理功能支持文件的上传、下载、文件夹的创建和删除、文件的重命名和移动等操作。权限控制功能实现了基于角色和部门的文件访问权限管理，支持只读、读写、管理等多种权限级别。

文件预览功能支持文档、图片、音视频等多种格式的在线预览，无需下载即可查看内容。文件分享功能支持生成分享链接，可设置链接的有效期和访问密码，实现文件的内外部分享。

### 个人办公模块

个人办公模块为每位用户提供个人相关功能的入口，包括个人信息的维护、偏好的设置、我的文件、我的消息等功能入口，帮助用户在系统中管理个人相关的信息和资源。

### 系统管理模块

系统管理模块提供了系统级的配置和管理能力。系统配置功能支持各种系统参数的设置和功能开关的控制。菜单管理功能实现了系统菜单的配置和权限关联，支持菜单的动态加载和权限过滤。存储配置功能提供了云存储服务的配置管理，支持阿里云OSS、腾讯云COS等多种存储服务商的接入。

服务配置功能用于配置AI服务等外部服务的接入信息，包括API密钥、接口地址、超时时间等参数。系统还提供了完善的数据备份和恢复功能，支持定时自动备份和手动备份，确保数据安全。

### 人工智能模块

人工智能模块是DT系统的核心特色之一，提供了丰富的AI能力支撑。AI模型配置功能支持多种AI服务商的配置管理，包括OpenAI、Azure、Anthropic、Google以及国内主流AI服务商，用户可根据需求灵活选择和切换。

AI工作流功能提供了可视化的工作流设计器，支持拖拽式构建复杂的AI业务流程。工作流支持多种节点类型，包括AI模型节点、数据输入输出节点、条件判断节点、循环节点、延迟节点、Webhook节点等，满足各种业务场景需求。工作流执行监控功能记录了每次执行的详细日志和状态，支持执行历史查询和异常追踪。

AI知识库功能实现了企业知识的管理和智能问答。文档管理支持PDF、Word、Excel、PPT、TXT等格式文档的上传和解析，向量存储基于语义检索技术实现知识的向量化存储和相似度搜索，支持RAG（检索增强生成）模式的知识问答。

AI聊天功能提供了智能对话能力，用户可与AI助手进行自然语言交互，获取信息、完成任务、生成内容等。AI销售策略功能集成了SPIN、FABE、解决方案销售等多种销售方法论，辅助销售人员进行客户沟通和方案呈现。

AI意图识别功能支持询价、比价、投诉、复购等多种客户意图的自动识别，帮助企业快速响应客户需求。AI情绪分析功能分析客户反馈的情绪倾向，为服务质量评估和客户关系管理提供数据支持。AI合规检查功能实现敏感词检测和内容合规审核，降低企业合规风险。AI自动触发功能支持基于条件的自动化行动触发，实现业务流程的智能化编排。A/B测试功能支持AI模型效果的对比测试，帮助企业选择最优的AI服务配置。

### 公开数据采集模块

公开数据采集模块提供目标解析、来源编排、字段证据、企业合并、质量判定和公海入池闭环。每个字段保留来源网址、采集时间与证据状态；任务区分成功、无数据、来源不可用、限流、无效数据和失败，不使用演示数据填补真实采集结果。

### 工作流模块

工作流模块提供了业务流程的工作流引擎支持，支持业务流程的建模、执行、监控和优化。引擎遵循WFMC标准，提供流程定义、流程实例管理、任务分配、流程监控等核心功能，可与审批流程、项目流程等业务场景深度集成。

### 财务扩展模块

财务模块内置扩展账务能力（总账凭证、应收应付、现金流计划），在原有财务模块基础上提供更完整的账务管理能力，满足企业多样化的财务管理需求。

## 快速开始

### 环境要求

在部署DT企业智能管理系统之前，请确保您的环境满足以下要求。操作系统方面，系统支持Windows Server 2016及以上版本、CentOS 7及以上版本、Ubuntu 18.04及以上版本，推荐使用Linux服务器以获得更好的性能和稳定性。Python版本要求3.8或更高，推荐使用3.10或3.11以获得最佳兼容性。数据库要求PostgreSQL 10或更高版本，缓存要求Redis 6或更高版本。

硬件配置方面，推荐服务器至少配备4核CPU、8GB内存、100GB SSD存储空间。对于大型企业部署，建议使用更高配置以确保系统流畅运行。数据库服务器和缓存服务器建议独立部署，以获得更好的性能表现。

### 安装步骤

首先克隆项目代码到本地或服务器。如果使用Git进行版本控制，执行以下命令克隆仓库：

```bash
git clone <repository_url>
cd dtcall
```

如果没有Git环境，也可以直接下载项目压缩包并解压。接下来创建Python虚拟环境，这是Python项目的最佳实践，可以避免依赖冲突：

```bash
python -m venv venv
```

在Windows系统上，激活虚拟环境的命令为：

```bash
venv\Scripts\activate
```

在Linux或macOS系统上，激活命令为：

```bash
source venv/bin/activate
```

激活虚拟环境后，使用pip安装项目依赖：

```bash
pip install -r requirements.txt
```

安装过程可能需要几分钟时间，请耐心等待。如果遇到安装失败的情况，请检查网络连接并确保pip版本是最新的。

接下来配置数据库环境。确保PostgreSQL数据库已创建，并创建了专用的数据库用户和密码。可以通过以下方式配置数据库连接：使用环境变量设置或直接编辑settings.py文件。推荐使用环境变量方式配置敏感信息。

数据库环境变量配置如下：

```bash
export DATABASE_ENGINE='postgresql'  # 可选：sqlite、postgresql、mysql、mariadb
export DATABASE_HOST='your_database_host'
export DATABASE_PORT=''              # 留空时 PostgreSQL 默认 5432，MySQL 默认 3306
export DATABASE_NAME='dtcall'
export DATABASE_USER='dtcall_user'
export DATABASE_PASSWORD='<your-database-password>'
```

也可以使用 `DATABASE_URL` 统一配置数据库连接：

```bash
export DATABASE_URL='postgresql://dtcall_user:password@127.0.0.1:5432/dtcall'
# 或
export DATABASE_URL='mysql://dtcall_user:password@127.0.0.1:3306/dtcall'
```

Redis缓存环境变量配置如下：

```bash
export REDIS_HOST='your_redis_host'
export REDIS_PORT='6379'
export REDIS_PASSWORD='<your-redis-password>'
```

系统还支持通过环境变量配置Django密钥和其他安全参数：

```bash
export DJANGO_SECRET_KEY='<your-django-secret-key>'
export DJANGO_ALLOWED_HOSTS='erp.dtcall.cn,www.dtcall.cn,dtcall.cn,127.0.0.1'
export CSRF_TRUSTED_ORIGINS='https://erp.dtcall.cn,https://www.dtcall.cn,https://dtcall.cn'
export DEBUG=False
export APP_HOST='0.0.0.0'
export APP_PORT='8000'
export AUTO_MIGRATE_ON_STARTUP=True
```

推荐复制 `.env.example` 为 `.env` 后按环境填写，不建议直接修改 `dtcall/settings.py`。首次部署或切换数据库后，可手动运行数据库迁移命令创建所需表结构：

```bash
python manage.py prepare_database
```

未配置数据库时可从 `/setup/database/` 完成首次安装。已配置的数据库如果连接、备份或迁移失败，停止本次启动并检查日志。Docker 默认入口和 Gunicorn 主进程钩子在 worker 启动前准备数据库，worker 只校验结构版本。宝塔自定义 Gunicorn 配置请参照 [宝塔启动配置](UPDATE_BOOTSTRAP.md) 接入钩子。`AUTO_MIGRATE_ON_STARTUP=false` 时，请由管理员先运行 `python manage.py prepare_database`。

结构版本保存在 `system_schemaversion`，由 Django 迁移标识计算。只有在待迁移项完成并通过结构检查后才更新。已有数据库先生成并校验备份：宝塔默认在项目的 `backups/pre_migration`，Compose 保存在 `schema_backups` 持久卷。MySQL/MariaDB 需安装匹配的 `mysqldump` 或 `mariadb-dump`，PostgreSQL 需 `pg_dump` 和 `pg_restore`。生产升级请安排维护窗口，先停旧版 Web 和任务写入进程，并在数据库副本演练；MySQL DDL 失败可能部分提交，程序不会自动清库、伪造未验证的迁移记录或覆盖数据库恢复。

如果需要初始化默认数据，可以执行数据初始化命令：

```bash
python manage.py init_data
```

启动Django开发服务器时，项目会按 `APP_HOST` 和 `APP_PORT` 自动设置监听地址，并在启动前自动执行基础迁移：

```bash
python manage.py runserver
```

启动成功后，在浏览器中访问http://your_server_ip:8000即可看到系统登录页面。首次访问时需要使用管理员账户登录，默认管理员账户信息请参考系统初始化文档。

### 生产部署建议

对于生产环境部署，不建议使用Django自带的开发服务器。建议使用Gunicorn或uWSGI作为WSGI服务器，它们是高性能的Python WSGI服务器，能够更好地处理并发请求。

如果日志里出现 `Watching for file changes with StatReloader`，说明当前进程仍然是 `python manage.py runserver`。这会启用开发态自动重载，并在文件变化、子进程重启、数据库连接重建等场景下造成服务中断，因此不应承载生产流量。

使用Gunicorn部署时，推荐走项目提供的 `docker-entrypoint.sh` 或在自己的进程管理脚本中先执行迁移，再启动服务：

```bash
pip install gunicorn
python manage.py prepare_database
python manage.py collectstatic --noinput
gunicorn dtcall.asgi:application --bind ${APP_HOST:-0.0.0.0}:${APP_PORT:-8000} --worker-class uvicorn.workers.UvicornWorker --workers ${GUNICORN_WORKERS:-2} --timeout ${GUNICORN_TIMEOUT:-120}
```

建议配置Nginx作为反向代理服务器和静态文件服务器，Nginx可以提供静态文件的快速响应、请求负载均衡、SSL终端等功能。以下是Nginx配置的关键配置项示例：

```bash
server {
    listen 80;
    server_name your_domain;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location /static/ {
        alias /path/to/dtcall/static/;
    }

    location /media/ {
        alias /path/to/dtcall/media/;
    }
}
```

### Office 在线预览与协同编辑

项目现在将 Office 文档预览/协同编辑接入为 **Django + ONLYOFFICE Document Server** 的一体化方案：

- Django 继续管理登录、权限、文件存储、分享、审计
- ONLYOFFICE 作为同机配套文档服务运行
- 浏览器通过同域名下的 `/office/` 访问编辑器资源

最关键的环境变量如下：

```bash
X_FRAME_OPTIONS=SAMEORIGIN
ONLYOFFICE_ENABLED=True
ONLYOFFICE_PUBLIC_PATH=/office/
ONLYOFFICE_JWT_SECRET=<long-random-secret>
ONLYOFFICE_JWT_HEADER=Authorization
ONLYOFFICE_VERIFY_SSL=False
ONLYOFFICE_CALLBACK_BASE_URL=https://erp.example.com
```

`ONLYOFFICE_CALLBACK_BASE_URL` 可以留空，此时运行时会回退到当前请求域名；前提是本机 ONLYOFFICE 服务也能解析并访问这个同域地址。

管理员也可以在系统页面配置：进入「系统管理 / 系统配置」，点击「服务配置」，新增「文档协同服务」并选择「ONLYOFFICE」。启用后系统会优先读取页面配置；`.env` 仍作为部署默认值和兜底配置保留。

页面字段建议：

```json
{
  "接口地址": "/office/",
  "API密钥": "与 ONLYOFFICE Document Server 相同的 JWT_SECRET",
  "额外配置": {
    "callback_base_url": "https://erp.example.com",
    "server_url": "http://127.0.0.1:8082",
    "verify_ssl": false
  }
}
```

基础容器默认不启动 ONLYOFFICE：

```bash
docker compose up -d
```

该命令会同时启动内部 `update-agent`。它只在 Docker 内网访问宿主发布目录和 Docker Socket，Web 服务不具备这些权限；完成首次部署后，后续在线或离线升级均可在系统页面完成。

启用 ONLYOFFICE 时，先设置 `ONLYOFFICE_JWT_SECRET`，再使用唯一的 override 命令：

```bash
docker compose -f docker-compose.yml -f docker-compose.onlyoffice.yml up -d
```

ONLYOFFICE 仅绑定宿主机 `127.0.0.1`；手工 Linux 部署请参考：

- [ONLYOFFICE Manual Linux Deployment](</E:/研发/dtcall/docs/deployment/onlyoffice-manual-linux.md>)
- [Nginx Example](</E:/研发/dtcall/docs/deployment/onlyoffice-nginx.conf.example>)

仓库还提供了一个手工 Linux 部署辅助脚本，可以在无 Docker 环境下生成 dtcall 所需 env 片段和同域 Nginx 配置，并支持直接安装本地 ONLYOFFICE `.deb` 包：

```bash
sudo bash ./scripts/setup_onlyoffice_linux.sh \
  --domain erp.example.com \
  --jwt-secret <long-random-secret> \
  --package /path/to/onlyoffice-documentserver_amd64.deb
```

部署完成后可运行：

```bash
python manage.py check_onlyoffice
```

它会检查 iframe、回调域名、公共代理路径，以及可选的 ONLYOFFICE 服务连通性。

### 自动获客与营销上线

本地使用 `python manage.py runserver` 时会自动启动采集 Worker，确保页面创建的
任务立即进入执行。可通过 `AUTO_START_ACQUISITION_WORKER=false` 关闭，轮询间隔由
`ACQUISITION_WORKER_POLL_SECONDS` 控制，默认 5 秒。

生产环境必须把采集和营销 Worker 作为独立常驻服务运行，不能放进
Web 进程：

```bash
python manage.py run_acquisition_worker \
  --poll-seconds ${ACQUISITION_WORKER_POLL_SECONDS:-5}
python manage.py run_marketing_worker \
  --poll-interval ${MARKETING_WORKER_POLL_SECONDS:-2}
python manage.py run_knowledge_worker \
  --poll-seconds ${KNOWLEDGE_WORKER_POLL_SECONDS:-2}
```

上线前生成独立的渠道凭证加密密钥，并通过密钥管理系统注入环境变量：

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

将输出写入 `MARKETING_CREDENTIAL_KEY`。轮换时递增
`MARKETING_CREDENTIAL_KEY_VERSION`，旧密钥只放入
`MARKETING_CREDENTIAL_PREVIOUS_KEYS` 用于解密历史凭证。日志、工单和
截图中不得记录明文凭证。

首次启用步骤：

1. 逐项确认国家企业信用信息公示、ICP备案、招投标、招聘和企业官网的
   使用条款、访问许可、域名白名单与限流策略；未确认的来源保持 disabled。
2. 分别启动两个 Worker，执行 `check_acquisition_readiness --json` 和
   `check_marketing_readiness --json`。没有近期成功记录或受控试发证据时，
   `degraded`、`disabled` 和 `blocked` 都不得解释为成功。
3. 在营销工作台配置渠道凭证，先做健康验证，再向内部测试地址受控试发。
   只有服务商返回消息 ID 且 `last_live_test_at` 已记录后，渠道才为 ready。
4. 配置服务商 HTTPS 回调地址和签名密钥，验证 accepted、delivered、
   bounced、replied、unsubscribed、complained 事件均可审计且重复回调幂等。
5. 创建最小受众活动，完成受众冻结、人工审批、启动、暂停和取消验收；
   首个生产活动不得跳过审批。

建议每天运行数据保留任务，先用 `--dry-run` 查看影响范围：

```bash
python manage.py purge_source_documents --dry-run
python manage.py purge_source_documents
python manage.py purge_marketing_payloads --dry-run
python manage.py purge_marketing_payloads
```

来源正文默认保留 90 天，Webhook 原始 payload 默认保留 30 天。清理后仍会
保留来源 URL、内容哈希、字段证据关系、服务商事件 ID、签名结果、处理状态和
错误摘要。生产监控应告警 Worker 心跳过期、租约积压、来源熔断、渠道验证
失败、Webhook 拒绝和活动失败率。回滚时先暂停活动并停止 Worker，再回滚 Web
版本；不要删除受众快照、抑制名单、投递尝试或 Webhook 审计记录。

自动备份调度器应至少每分钟调用一次 `python manage.py auto_backup`。命令会补跑最近到期槽并防止并发重复，备份文件原子发布且记录 SHA-256；下载和还原前会再次校验。生产还原必须先完成隔离恢复演练，再由系统管理员输入完整备份名称确认。PostgreSQL 部署需要 `pg_dump`、`pg_restore`、`createdb`、`dropdb` 与 `psql` 客户端。

生产环境必须启用HTTPS以确保数据传输安全，建议使用Let's Encrypt获取免费的SSL证书。建议每日全量备份、保留至少30天并同步到独立存储，同时监控 Web、采集 Worker、营销 Worker、知识库 Worker、备份调度器、Redis、数据库和渠道回调。

完整上线门禁与回测记录见 [商业化上线检查清单](docs/release/commercial-readiness-checklist.md)。

### 考勤、外勤、访客与工资单

手动升级时，执行 `python manage.py prepare_database`、`python manage.py ensure_default_flows` 和 `python manage.py collectstatic --noinput`，然后重启服务。在角色管理的「考勤、外勤、访客与工资单」中按岗位授权，部门主管的数据范围沿用现有部门权限。前台权限可以跨部门登记到访与签离，应单独授予前台岗位。

- 排班管理员先建班次，再按员工或部门排班。跨午夜的班次归属开班日。启用定位围栏后，定位缺失、精度不足或超出半径的打卡会标为待审核；补卡通过审批后只影响结算，不改原始打卡。外勤签到需要 HTTPS 和浏览器定位授权，定位是审核证据，不作为防伪保证。
- 外勤从个人办公或客户详情发起，复用 CRM 销售活动，完成并审核后可纳入同班次考勤。访客凭预约编号登记，按被访人确认、前台签到、前台签离推进；可关联现有日程或会议。访客证件仅录入后四位，联系方式在列表和导出中脱敏。
- 工资期间可设置期末自动生成草稿。财务先预览和复核，再锁定、登记发放；系统不会划款。迟到、早退、缺勤与外勤作为复核数据，不自动叠加扣款；社保、公积金和个税由财务录入，不套用未经配置的税率。未排班人员会在草稿中提示缺少考勤覆盖。
- Docker Compose 的 `workforce-scheduler` 处理到期草稿与访客超时提醒。非 Docker 部署需在系统定时任务中每 5 分钟执行一次 `python manage.py process_workforce`。

## 目录结构

DT企业智能管理系统采用标准的Django项目结构，目录组织清晰规范，便于维护和扩展。以下是主要目录的说明：

```
dtcall/
├── apps/                          # 应用模块目录
│   ├── ai/                       # AI智能模块，包含工作流、知识库、AI对话等
│   ├── approval/                 # 审批模块，支持自定义审批流程
│   ├── common/                   # 公共模块，提供基础数据和服务
│   ├── contract/                 # 合同管理模块
│   ├── customer/                 # 客户关系管理模块
│   ├── department/               # 部门管理模块
│   ├── disk/                     # 企业网盘模块
│   ├── enterprise/               # 企业信息管理模块
│   ├── finance/                  # 财务管理模块
│   ├── ai_orchestrator/          # 多智能体编排侧车模块
│   ├── home/                     # 首页模块
│   ├── message/                  # 消息管理模块
│   ├── oa/                       # 办公自动化模块
│   ├── personal/                 # 个人办公模块
│   ├── position/                 # 岗位管理模块
│   ├── production/               # 生产管理模块
│   ├── project/                  # 项目管理模块
│   ├── public/                   # 公共模块
│   ├── spider/                   # 爬虫模块
│   ├── system/                   # 系统管理模块
│   ├── task/                     # 任务管理模块
│   ├── user/                     # 用户与权限管理模块
│   └── work/                     # 工作流引擎模块
├── dtcall/                       # 项目配置目录
│   ├── settings.py              # Django主配置文件
│   ├── urls.py                  # URL路由配置
│   ├── wsgi.py                  # WSGI应用配置
│   └── asgi.py                  # ASGI应用配置
├── static/                       # 静态资源目录
│   ├── css/                     # 样式表文件
│   ├── js/                      # JavaScript文件
│   ├── img/                     # 图片资源
│   ├── layui/                   # LayUI框架资源
│   └── file/                    # 静态文件
├── templates/                   # 模板文件目录
│   ├── ai/                      # AI模块模板
│   ├── asset/                   # 资产管理模板
│   ├── contract/                # 合同模块模板
│   └── ...                      # 其他模块模板
├── media/                       # 上传文件存储目录
├── logs/                        # 日志文件目录
├── scripts/                     # 运维脚本目录
├── docs/                        # 项目文档目录
├── manage.py                    # Django管理脚本
└── requirements.txt             # Python依赖列表
```

## 生成完整测试数据

在已安装项目依赖的 Python 环境中运行。必须使用独立测试数据库，禁止连接生产库。
下面的 PowerShell 命令创建独立 SQLite 测试库，不使用项目已有的 `db.sqlite3`：

```powershell
$env:DATABASE_ENGINE = 'sqlite3'
$env:DATABASE_NAME = 'runtime/demo.sqlite3'
python manage.py migrate --noinput
python manage.py generate_test_data --confirm-test-database --data-count 60 --as-of 2026-12-14 --report-file runtime/demo-report.json
```

- `--data-count` 默认60，至少60，不设人为上限；例如 `--data-count 1000`。生成总量是各表及明细的总和，大规模运行需要足够的磁盘、内存和执行时间。
- `--user-count` 不传时跟随业务数量；显式指定时不能小于 `--data-count`。
- 覆盖当前已安装的所有项目业务模型、配置及多对多关系表。除部署身份、数据库版本这两个单例及12个固定招聘阶段外，各模型样本至少达到目标数；新增项目模型未覆盖时直接报错。
- 固定 `--as-of` 日期可稳定重复执行。相同编号的数据只复用、不改写，重复运行不累加；提高数量会补齐缺失样本。更换日期可能增加按日/月区分的记录。
- 数据使用 `DTCALL-DEMO` 或 `dtcall_demo_` 标识，邮箱及接口地址使用保留的 `.invalid` 域名。测试员工密码不可用且没有超级管理员权限；需要界面验收时另用 `createsuperuser` 创建本地测试管理员。
- 外部模型、回调、渠道凭据、定时任务和备份策略保持禁用或取消状态。营销任务被抑制，不执行外呼、短信、邮件、采集或AI网络调用。备份表提供明确标识的失败样例，不伪造有效备份、签名授权或验签成功。
- 合同附件、网盘文本、报价说明及候选人PDF是实际本地文件，位于 `media/test-data/DTCALL-DEMO/`。向量数据为明确的合成检验样例，不代表真实语义嵌入。
- JSON报告逐项列出模型、表名、场景数量、新增数量、关联表数量和单例例外。`--clear` 始终禁用；失败会回滚本次数据库写入，并删除本次新建的测试附件，不删除已有文件。
- 恢复到运行前状态应停止测试进程后恢复独立测试库的备份；不需要清空或替换业务库。无保留价值的全新测试库可直接弃用。

回归验证：

```powershell
python manage.py test apps.common.tests_generate_test_data apps.common.tests -v 2
```

当前只在 SQLite 上完成完整运行验证；其他数据库仍需按各自迁移及约束进行验收。PostgreSQL/MySQL测试库名称需包含 `test`、`demo` 或 `yanshi`，同样必须显式确认。

## 功能特点

DT企业智能管理系统在设计上遵循高内聚低耦合的原则，具备以下显著特点：

**模块化架构**：系统采用模块化设计理念，各功能模块相对独立又有机协作，既便于单独开发和测试，也便于根据企业需求灵活组合配置。模块间通过清晰的接口进行交互，避免了直接耦合带来的维护困难。

**完整API接口**：系统提供完善的RESTful API接口，覆盖所有业务功能，支持第三方系统集成和二次开发。API采用JSON格式进行数据交换，支持分页、排序、筛选等通用功能，并提供完整的接口文档。

**安全可靠**：系统建立了完善的安全体系，包括用户认证、权限控制、数据加密、操作审计等多个层面。权限控制精确到按钮级别，确保用户只能访问授权范围内的数据和功能。数据传输支持HTTPS加密，敏感数据存储支持加密处理。

**高性能**：系统通过多种技术手段确保高性能表现，包括数据库连接池、查询优化、缓存机制、异步任务等。Redis缓存用于存储会话和热点数据，显著减少数据库访问压力。数据库查询经过优化，充分利用索引提升查询效率。

**AI增强**：系统深度集成人工智能能力，提供AI工作流、知识库、智能对话、意图识别、情绪分析等AI功能。通过AI赋能，企业可以大幅提升业务流程的自动化水平和智能化程度，降低人工成本，提高工作效率。

**工业数据采集**：系统支持MQTT、Modbus、OPC UA等主流工业协议，能够对接各种生产设备、传感器和SCADA系统，实现生产数据的实时采集、监控和分析，满足制造型企业的工业互联网需求。

**云存储集成**：系统集成了主流云存储服务，提供统一的文件管理接口，支持阿里云OSS、腾讯云COS、百度云BOS、七牛云Kodo、AWS S3以及WebDAV协议存储，满足企业多样化的存储需求。

### 近期功能更新

- **AI 业务助手**：支持围绕企业业务数据进行自然语言查询，并通过 MCP 工具调用已授权的业务能力。
- **安全操作确认**：AI 发起的业务写入先生成操作预览，用户确认后再执行；支持对列表结果多选、全选并确认批量操作。
- **离线中文语音**：数字助手可使用本地语音识别与语音合成能力，降低对外部语音 API 和网络服务的依赖。
- **企业业务模块**：持续完善客户、订单、合同、财务、库存、生产、项目、审批及协同办公等模块之间的业务流程。

## 常见问题

**如何修改系统语言？**

DT系统目前主要面向中文用户，所有界面和文档均为中文。如需支持其他语言，需要进行国际化配置，修改Django的LANGUAGE_CODE设置并提供对应的翻译文件。

**如何进行数据备份？**

系统支持两种备份方式：手动备份通过系统管理界面的备份功能进行；自动备份通过配置定时任务执行备份命令。建议每日进行数据库备份，并将备份文件保存到独立存储位置。

**如何扩展新的功能模块？**

新增功能模块需要遵循Django应用规范，在apps目录下创建新的应用目录，定义模型、视图、URL等组件，然后在settings.py的INSTALLED_APPS中注册新应用。建议参考现有模块的实现方式保持代码风格一致。

**如何对接第三方系统？**

系统提供REST API接口供第三方系统对接，API采用JWT认证方式。详细API文档请参考项目docs目录下的API文档或通过Swagger UI在线查看（开发环境中访问/api/docs/路径）。

## 许可证

本项目采用源码可见的 DTCall 内部开发与评估许可（非商业许可），不是 OSI 认可的开源许可证。个人和企业可在组织内部进行开发、评估和测试；生产上线、对外提供服务、收费交付、代客户部署或其他商业用途，必须事先取得书面商业授权。详见仓库根目录 [LICENSE](LICENSE)。此前按 MIT 发布的历史版本仍受其原许可证约束，本许可不追溯撤销既有授权。公开仓库中的代码可被查看；本许可不构成代码保密或绝对防反编译保证。

授权价格：698/企业/年---不设用户数等限制。

## 联系方式

如有任何问题或建议，欢迎通过以下方式联系开发团队：

- 项目官网：www.dtcall.cn
- 技术支持：support@dtcall.cn
- 问题反馈：请在项目仓库中提交Issue
- 联系微信：14737363737

感谢您选择DT企业智能管理系统，我们将持续为您提供优质的产品和服务。

## 部署授权与使用统计

部署登记、统计字段、撤回和离线只读行为见 [DTCall 使用统计说明](TELEMETRY_AGREEMENT.md)。
