package modules

type Module struct {
	Key         string `json:"key"`
	Name        string `json:"name"`
	LegacyPath  string `json:"legacyPath"`
	MigrateRank int    `json:"migrateRank"`
}

func Manifest() []Module {
	return []Module{
		{Key: "system", Name: "系统管理", LegacyPath: "/system/", MigrateRank: 1},
		{Key: "common", Name: "公共模块", LegacyPath: "/common/", MigrateRank: 1},
		{Key: "user", Name: "用户与权限", LegacyPath: "/user/", MigrateRank: 1},
		{Key: "department", Name: "部门管理", LegacyPath: "/system/department/", MigrateRank: 1},
		{Key: "position", Name: "岗位管理", LegacyPath: "/position/", MigrateRank: 1},
		{Key: "enterprise", Name: "企业管理", LegacyPath: "/enterprise/", MigrateRank: 1},
		{Key: "public", Name: "公共基础数据", LegacyPath: "/public/", MigrateRank: 1},
		{Key: "home", Name: "首页", LegacyPath: "/home/", MigrateRank: 2},
		{Key: "message", Name: "消息管理", LegacyPath: "/message/", MigrateRank: 2},
		{Key: "personal", Name: "个人办公", LegacyPath: "/personal/", MigrateRank: 2},
		{Key: "task", Name: "任务管理", LegacyPath: "/task/", MigrateRank: 2},
		{Key: "customer", Name: "客户关系管理", LegacyPath: "/customer/", MigrateRank: 3},
		{Key: "contract", Name: "合同管理", LegacyPath: "/contract/", MigrateRank: 3},
		{Key: "finance", Name: "财务管理", LegacyPath: "/finance/", MigrateRank: 3},
		{Key: "finance_new", Name: "新财务模块", LegacyPath: "/finance-new/", MigrateRank: 3},
		{Key: "payroll", Name: "薪资管理", LegacyPath: "/payroll/", MigrateRank: 3},
		{Key: "project", Name: "项目管理", LegacyPath: "/project/", MigrateRank: 4},
		{Key: "approval", Name: "审批模块", LegacyPath: "/approval/", MigrateRank: 4},
		{Key: "oa", Name: "办公自动化", LegacyPath: "/oa/", MigrateRank: 4},
		{Key: "disk", Name: "企业网盘", LegacyPath: "/disk/", MigrateRank: 5},
		{Key: "production", Name: "生产管理", LegacyPath: "/production/", MigrateRank: 6},
		{Key: "inventory", Name: "库存管理", LegacyPath: "/inventory/", MigrateRank: 6},
		{Key: "supply_chain", Name: "供应链", LegacyPath: "/supply-chain/", MigrateRank: 6},
		{Key: "ai", Name: "人工智能", LegacyPath: "/ai/", MigrateRank: 7},
		{Key: "ai_orchestrator", Name: "多智能体编排", LegacyPath: "/ai-orchestrator/", MigrateRank: 7},
		{Key: "spider", Name: "蜘蛛爬虫", LegacyPath: "/spider/", MigrateRank: 7},
		{Key: "hrbp", Name: "AI-HRBP", LegacyPath: "/hrbp/", MigrateRank: 7},
		{Key: "work", Name: "工作流", LegacyPath: "/work/", MigrateRank: 7},
	}
}
