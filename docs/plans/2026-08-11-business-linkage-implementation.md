# 业务单据关联与自动回填 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 让订单、合同、项目与财务单据在选择已有业务对象后自动回填可信数据，并在保存时拒绝冲突关联与超额结算。

**Architecture:** 在 `apps/common` 建立只读业务上下文服务，按客户、销售合同、订单、项目、供应商、采购合同和采购订单解析关联快照。订单、项目、财务表单使用统一上下文 API 回填字段，创建/更新视图复用同一服务做来源归属与金额校验。

**Tech Stack:** Django 5、Django TestCase、Layui、jQuery、现有 MySQL/SQLite 兼容 ORM。

---

### Task 1: 业务上下文模型与服务

**Files:**
- Create: `apps/common/services/business_context.py`
- Create: `apps/common/tests/test_business_context.py`
- Modify: `apps/common/urls.py`
- Modify: `apps/common/views.py`

**Step 1: Write the failing test**

覆盖客户、销售合同、客户订单、项目、供应商、采购合同和采购订单的上下文：断言返回关联 ID、名称、联系人、金额、可结算余额；断言软删除及无权限对象不可读取。

**Step 2: Run test to verify it fails**

Run: `$env:DATABASE_ENGINE = 'sqlite'; python manage.py test apps.common.tests.test_business_context --noinput --keepdb --verbosity 1`

Expected: FAIL，因为服务与 API 尚不存在。

**Step 3: Write minimal implementation**

实现 `get_business_context(user, source_type, source_id)`，使用 `select_related`/聚合查询读取上下游对象；新增 `GET /common/business-context/`，参数为 `source_type`、`source_id`。

**Step 4: Run test to verify it passes**

Run: 同上。

**Step 5: Commit**

Run: `git add apps/common/services/business_context.py apps/common/tests/test_business_context.py apps/common/urls.py apps/common/views.py && git commit -m "新增业务单据关联上下文服务"`

### Task 2: 销售合同、客户订单与项目的回填和校验

**Files:**
- Modify: `apps/customer/views.py`
- Modify: `apps/customer/tests.py`
- Modify: `apps/project/views.py`
- Modify: `apps/project/tests.py`
- Modify: `apps/contract/views.py`
- Modify: `apps/contract/tests.py`
- Modify: `templates/customer/add_order.html`
- Modify: `templates/customer/customer_order_form.html`
- Modify: `templates/project/project_form.html`
- Modify: `templates/contract/sales/add.html`

**Step 1: Write the failing tests**

测试从客户页面和直接页面创建订单、项目、销售合同：URL 的客户/合同参数必须预填；订单合同必须属于所选客户；项目若带合同，合同客户必须与项目客户一致。

**Step 2: Run tests to verify they fail**

Run: `$env:DATABASE_ENGINE = 'sqlite'; python manage.py test apps.customer.tests apps.project.tests apps.contract.tests --noinput --keepdb --verbosity 1`

Expected: 新增回填和冲突校验用例失败。

**Step 3: Write minimal implementation**

表单在选中客户、合同或项目时调用上下文 API，只回填空字段；在创建/更新视图使用服务校验关联。保留原有 URL 参数和手工录入路径，手工值与来源对象冲突时返回字段级错误提示。

**Step 4: Run tests to verify they pass**

Run: 同上。

**Step 5: Commit**

Run: `git add apps/customer apps/project apps/contract templates/customer/add_order.html templates/customer/customer_order_form.html templates/project/project_form.html templates/contract/sales/add.html && git commit -m "联动销售合同订单与项目录入"`

### Task 3: 应收链路财务回填与结算控制

**Files:**
- Modify: `apps/finance/views.py`
- Modify: `apps/finance/tests.py`
- Modify: `templates/finance/invoice_form.html`
- Modify: `templates/finance/income_form.html`
- Modify: `templates/finance/payment_form.html`
- Modify: `templates/finance/invoice_request_form.html`

**Step 1: Write the failing tests**

测试从销售合同和客户订单创建发票、收款、收入、开票申请：客户和项目自动带入；金额默认使用可开票/可收款余额；跨客户订单合同和超额金额保存失败。

**Step 2: Run test to verify it fails**

Run: `$env:DATABASE_ENGINE = 'sqlite'; python manage.py test apps.finance.tests --noinput --keepdb --verbosity 1`

**Step 3: Write minimal implementation**

为创建视图解析 `customer_id`、`contract_id`、`order_id`、`project_id` 参数并填充上下文；前端选择框显示单据摘要与余额；服务端使用同一余额计算校验金额。

**Step 4: Run test to verify it passes**

Run: 同上。

**Step 5: Commit**

Run: `git add apps/finance templates/finance && git commit -m "联动应收财务单据来源数据"`

### Task 4: 采购、应付与付款联动

**Files:**
- Modify: `apps/contract/views.py`
- Modify: `apps/contract/tests.py`
- Modify: `apps/finance/views.py`
- Modify: `apps/finance/tests.py`
- Modify: `templates/contract/purchase_add.html`
- Modify: `templates/finance/payment_form.html`

**Step 1: Write the failing tests**

测试选择项目、采购合同和采购订单时，供应商、项目和待付金额自动回填；采购订单与采购合同、供应商不匹配或付款超额时保存失败。

**Step 2: Run test to verify it fails**

Run: `$env:DATABASE_ENGINE = 'sqlite'; python manage.py test apps.contract.tests apps.finance.tests apps.inventory.tests --noinput --keepdb --verbosity 1`

**Step 3: Write minimal implementation**

采购合同表单从项目上下文带入客户和项目；付款表单按来源单据回填供应商、采购合同、采购订单与未付余额；后端统一校验其归属。

**Step 4: Run test to verify it passes**

Run: 同上。

**Step 5: Commit**

Run: `git add apps/contract apps/finance templates/contract/purchase_add.html templates/finance/payment_form.html && git commit -m "联动采购应付与付款来源数据"`

### Task 5: 回归与性能验证

**Files:**
- Modify: `apps/common/tests/test_business_context.py`
- Modify: `apps/project/tests.py`
- Modify: `apps/finance/tests.py`

**Step 1: Add regression tests**

测试每种来源上下文查询不发生 N+1 查询；测试旧 URL 参数、现有自动库存出入库和财务信号不受影响。

**Step 2: Run focused regression**

Run: `$env:DATABASE_ENGINE = 'sqlite'; python manage.py test apps.common.tests.test_business_context apps.customer.tests apps.contract.tests apps.project.tests apps.finance.tests apps.inventory.tests --noinput --keepdb --verbosity 1`

**Step 3: Run static verification**

Run: `python manage.py check`; `python manage.py makemigrations --check --dry-run --noinput`; `git diff --check`。

**Step 4: Commit**

Run: `git add apps/common/tests/test_business_context.py apps/project/tests.py apps/finance/tests.py && git commit -m "补充业务关联回填回归测试"`
