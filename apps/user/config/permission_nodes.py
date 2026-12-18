"""
权限节点配置
根据权限管理详细设计文档定义的所有权限节点
用于前端权限配置页面和后端权限控制

权限格式: {app_label}.{action}_{model}
例如: user.view_notice, user.add_department
"""

ADVANCED_FINANCE_MENUS = {
    'account': ('financeaccount', '资金账户'), 'receivable': ('accountsreceivable', '应收账款'),
    'payable': ('accountspayable', '应付账款'), 'cash-flow-plan': ('cashflowplan', '资金计划'),
    'bank-transaction': ('banktransaction', '银行流水'), 'bank-reconciliation': ('bankreconciliation', '银行对账'),
    'chart-account': ('chartofaccount', '会计科目'), 'ledger-voucher': ('ledgervoucher', '会计凭证'),
    'voucher-line': ('ledgervoucherline', '凭证明细'), 'period-close': ('financialperiodclose', '期间结账'),
    'budget': ('financebudget', '预算管理'), 'cost-allocation': ('costallocation', '成本分摊'),
    'fixed-asset': ('fixedasset', '固定资产'), 'tax': ('taxrecord', '税务管理'),
    'financial-report': ('financialreport', '财务报表'), 'financial-ratio': ('financialratio', '财务指标'),
    'expense-accrual': ('expenseaccrual', '费用计提'),
}


PERMISSION_ACTIONS = {
    'view': {
        'label': '页面查看',
        'category': '页面权限',
        'weight': 10,
        'description': '控制用户是否可以进入并查看对应页面',
    },
    'menu': {
        'label': '菜单查看',
        'category': '页面权限',
        'weight': 10,
        'description': '控制左侧菜单和页面入口是否可见',
    },
    'add': {
        'label': '新增',
        'category': '按钮权限',
        'weight': 20,
        'description': '控制新增按钮、创建弹窗和新增提交接口',
    },
    'change': {
        'label': '编辑',
        'category': '按钮权限',
        'weight': 30,
        'description': '控制编辑按钮、保存修改和状态调整',
    },
    'delete': {
        'label': '删除',
        'category': '按钮权限',
        'weight': 40,
        'description': '控制删除按钮、批量删除和删除接口',
    },
    'export': {
        'label': '导出',
        'category': '按钮权限',
        'weight': 50,
        'description': '控制导出、下载列表和文件生成操作',
    },
    'import': {
        'label': '导入',
        'category': '按钮权限',
        'weight': 60,
        'description': '控制导入、批量导入和文件上传操作',
    },
    'approve': {
        'label': '审批',
        'category': '流程权限',
        'weight': 70,
        'description': '控制审核、审批、驳回等流程动作',
    },
    'download': {
        'label': '下载',
        'category': '按钮权限',
        'weight': 80,
        'description': '控制附件、备份、票据等下载操作',
    },
    'manage': {
        'label': '管理',
        'category': '管理权限',
        'weight': 90,
        'description': '控制关联配置、授权维护等管理操作',
    },
    'batch': {
        'label': '批量操作',
        'category': '批量权限',
        'weight': 100,
        'description': '控制批量审批、批量删除、批量处理等操作',
    },
    'toggle': {
        'label': '启停',
        'category': '按钮权限',
        'weight': 110,
        'description': '控制启用、禁用、状态切换等操作',
    },
    'config': {
        'label': '权限配置',
        'category': '授权权限',
        'weight': 120,
        'description': '控制角色授权、权限分配等高风险操作',
    },
    'restore': {
        'label': '还原',
        'category': '数据权限',
        'weight': 130,
        'description': '控制备份还原等影响数据状态的操作',
    },
    'order': {
        'label': '排序',
        'category': '按钮权限',
        'weight': 140,
        'description': '控制拖拽排序、顺序保存等操作',
    },
    'apply': {
        'label': '申请',
        'category': '流程权限',
        'weight': 150,
        'description': '控制发起申请、提交流程等操作',
    },
}

PERMISSION_CATEGORY_ORDER = {
    '页面权限': 1,
    '按钮权限': 2,
    '流程权限': 3,
    '授权权限': 4,
    '管理权限': 5,
    '批量权限': 6,
    '数据权限': 7,
    '其他权限': 99,
}


def get_permission_action(codename):
    if codename.startswith('batch_'):
        return 'batch'
    if codename.startswith('config_'):
        return 'config'
    return codename.split('_', 1)[0]


def get_permission_metadata(codename, name=''):
    action = get_permission_action(codename)
    metadata = PERMISSION_ACTIONS.get(action, {})
    category = metadata.get('category', '其他权限')
    return {
        'action': action,
        'action_label': metadata.get('label') or name or codename,
        'category': category,
        'category_order': PERMISSION_CATEGORY_ORDER.get(category, 99),
        'weight': metadata.get('weight', 999),
        'description': metadata.get('description', '控制对应页面或业务动作的访问权限'),
    }


PERMISSION_NODES = {
    # 1. 工作台
    'workbench': {
        'name': '工作台',
        'icon': 'layui-icon-home',
        'permissions': [
            {'codename': 'view_workbench', 'name': '菜单查看'},
            {'codename': 'view_data_screen', 'name': '数据大屏查看'},
            {'codename': 'view_finance_screen', 'name': '财务大屏查看'},
            {'codename': 'view_business_screen', 'name': '经营大屏查看'},
            {'codename': 'view_production_screen', 'name': '生产大屏查看'},
        ]
    },

    # 2. 系统管理
    'system': {
        'name': '系统管理',
        'icon': 'layui-icon-set',
        'children': {
            'config': {
                'name': '系统配置',
                'permissions': [
                    {'codename': 'view_config', 'name': '菜单查看'},
                    {'codename': 'view_systemconfiguration', 'name': '系统配置查看'},
                    {'codename': 'add_config', 'name': '新增配置'},
                    {'codename': 'change_config', 'name': '编辑配置'},
                    {'codename': 'change_systemconfiguration', 'name': '系统配置编辑'},
                    {'codename': 'delete_systemconfiguration', 'name': '系统配置删除'},
                ]
            },
            'module': {
                'name': '功能模块',
                'permissions': [
                    {'codename': 'view_module', 'name': '菜单查看'},
                    {'codename': 'add_module', 'name': '新增模块'},
                    {'codename': 'change_module', 'name': '编辑模块'},
                ]
            },
            'menu': {
                'name': '菜单管理',
                'permissions': [
                    {'codename': 'view_menu', 'name': '菜单查看'},
                    {'codename': 'add_menu', 'name': '新增菜单'},
                    {'codename': 'change_menu', 'name': '编辑菜单'},
                    {'codename': 'delete_menu', 'name': '删除菜单'},
                    {'codename': 'order_menu', 'name': '菜单排序'},
                ]
            },
            'operation_log': {
                'name': '操作日志',
                'permissions': [
                    {'codename': 'view_operation_log', 'name': '菜单查看'},
                    {'codename': 'view_systemoperationlog', 'name': '系统操作日志查看'},
                    {'codename': 'view_operation_log_detail', 'name': '查看日志详情'},
                ]
            },
            'attachment': {
                'name': '附件管理',
                'permissions': [
                    {'codename': 'view_attachment', 'name': '菜单查看'},
                    {'codename': 'download_attachment', 'name': '下载附件'},
                    {'codename': 'delete_attachment', 'name': '删除附件'},
                ]
            },
            'backup': {
                'name': '备份数据',
                'permissions': [
                    {'codename': 'view_backup', 'name': '菜单查看'},
                    {'codename': 'add_backup', 'name': '新建备份'},
                    {'codename': 'change_backup', 'name': '编辑备份'},
                    {'codename': 'restore_backup', 'name': '还原备份'},
                    {'codename': 'download_backup', 'name': '下载备份'},
                    {'codename': 'delete_backup', 'name': '删除备份'},
                    {'codename': 'view_backup_policy', 'name': '自动备份策略'},
                    {'codename': 'batch_delete_backup', 'name': '批量删除'},
                ]
            },
            'custom_fields': {
                'name': '通用自定义字段',
                'permissions': [
                    {'codename': 'manage_custom_fields', 'name': '字段管理'},
                ]
            },
        }
    },

    # 3. 人事管理
    'hr': {
        'name': '人事管理',
        'icon': 'layui-icon-group',
        'children': {
            'role': {
                'name': '角色管理',
                'permissions': [
                    {'codename': 'view_role', 'name': '菜单查看'},
                    {'codename': 'add_role', 'name': '新增角色'},
                    {'codename': 'change_role', 'name': '编辑角色'},
                    {'codename': 'config_role_permission', 'name': '权限配置'},
                    {'codename': 'toggle_role_status', 'name': '禁用/启用角色'},
                    {'codename': 'delete_role', 'name': '删除角色'},
                ]
            },
            'department': {
                'name': '部门管理',
                'permissions': [
                    {'codename': 'view_department', 'name': '菜单查看'},
                    {'codename': 'add_department', 'name': '新增部门'},
                    {'codename': 'change_department', 'name': '编辑部门'},
                    {'codename': 'delete_department', 'name': '删除部门'},
                    {'codename': 'toggle_department_status', 'name': '禁用/启用部门'},
                    {'codename': 'manage_department_role', 'name': '角色管理'},
                    {'codename': 'access_all_departments', 'name': '全部部门数据范围'},
                ]
            },
            'position': {
                'name': '岗位职称',
                'permissions': [
                    {'codename': 'view_position', 'name': '菜单查看'},
                    {'codename': 'add_position', 'name': '新增岗位'},
                    {'codename': 'change_position', 'name': '编辑岗位'},
                    {'codename': 'delete_position', 'name': '删除岗位'},
                    {'codename': 'toggle_position_status', 'name': '禁用/启用岗位'},
                ]
            },
            'employee': {
                'name': '员工管理',
                'permissions': [
                    {'codename': 'view_employee', 'name': '菜单查看'},
                    {'codename': 'add_employee', 'name': '新增员工'},
                    {'codename': 'change_employee', 'name': '编辑员工'},
                    {'codename': 'delete_employee', 'name': '删除员工'},
                ]
            },
            'reward_punishment': {
                'name': '奖罚管理',
                'permissions': [
                    {'codename': 'view_reward_punishment', 'name': '菜单查看'},
                    {'codename': 'add_reward_punishment', 'name': '新增奖罚'},
                    {'codename': 'change_reward_punishment', 'name': '编辑奖罚'},
                    {'codename': 'delete_reward_punishment', 'name': '删除奖罚'},
                ]
            },
            'employee_care': {
                'name': '员工关怀',
                'permissions': [
                    {'codename': 'view_employee_care', 'name': '菜单查看'},
                    {'codename': 'add_employee_care', 'name': '新增关怀'},
                    {'codename': 'change_employee_care', 'name': '编辑关怀'},
                    {'codename': 'delete_employee_care', 'name': '删除关怀'},
                ]
            },
            **{
                code: {'name': name, 'permissions': [
                    {'codename': f'view_{code}', 'name': f'查看{name}'},
                    {'codename': f'manage_{code}', 'name': f'管理{name}'},
                ] if code != 'hrbp_dashboard' else [{'codename': f'view_{code}', 'name': f'查看{name}'}]}
                for code, name in (
                    ('hrbp_positions', 'AI-HRBP'), ('hrbp_dashboard', '招聘仪表盘'),
                    ('hrbp_screening', '候选人筛选'), ('hrbp_interviews', '面试管理'),
                    ('hrbp_exams', '在线考核'), ('hrbp_onboarding', '入职管理'),
                    ('hrbp_config', '流程配置'), ('payroll', '薪资管理'),
                )
            },
            'workforce': {
                'name': '考勤、外勤、访客与工资单',
                'permissions': [
                    {'codename': 'view_attendance', 'name': '个人打卡及补卡'},
                    {'codename': 'manage_attendance', 'name': '部门排班与日结'},
                    {'codename': 'configure_attendance', 'name': '配置考勤班次与围栏'},
                    {'codename': 'view_field_visits', 'name': '创建及查看本人拜访'},
                    {'codename': 'manage_field_visits', 'name': '审核部门外勤'},
                    {'codename': 'view_visitors', 'name': '查看及创建访客预约'},
                    {'codename': 'manage_visitors', 'name': '查看部门访客'},
                    {'codename': 'operate_visitors', 'name': '前台登记与签离'},
                    {'codename': 'restrict_visitors', 'name': '维护访客限制'},
                    {'codename': 'export_visitors', 'name': '导出部门访客记录'},
                    {'codename': 'view_own_payslip', 'name': '查看本人工资单'},
                    {'codename': 'confirm_payroll', 'name': '确认及锁定工资单'},
                    {'codename': 'pay_payroll', 'name': '登记工资发放'},
                ],
            },
            'employee_contract': {
                'name': '员工合同',
                'permissions': [
                    {'codename': 'view_employee_contract', 'name': '查看员工合同'},
                    {'codename': 'add_employee_contract', 'name': '新增员工合同'},
                    {'codename': 'change_employee_contract', 'name': '编辑员工合同'},
                    {'codename': 'delete_employee_contract', 'name': '删除员工合同'},
                ],
            },
        }
    },

    # 4. 行政办公
    'admin': {
        'name': '行政办公',
        'icon': 'layui-icon-template-1',
        'children': {
            'assets': {
                'name': '固定资产',
                'children': {
                    'asset': {
                        'name': '资产管理',
                        'permissions': [
                            {'codename': 'view_asset', 'name': '菜单查看'},
                            {'codename': 'add_asset', 'name': '新增资产'},
                            {'codename': 'change_asset', 'name': '编辑资产'},
                            {'codename': 'delete_asset', 'name': '删除资产'},
                        ]
                    },
                    'asset_return': {
                        'name': '资产归还',
                        'permissions': [
                            {'codename': 'view_asset_return', 'name': '菜单查看'},
                            {'codename': 'add_asset_return', 'name': '新增归还'},
                            {'codename': 'change_asset_return', 'name': '编辑归还'},
                            {'codename': 'delete_asset_return', 'name': '删除归还'},
                        ]
                    },
                    'asset_repair': {
                        'name': '资产维修',
                        'permissions': [
                            {'codename': 'view_asset_repair', 'name': '菜单查看'},
                            {'codename': 'add_asset_repair', 'name': '新增维修'},
                            {'codename': 'change_asset_repair', 'name': '编辑维修'},
                            {'codename': 'delete_asset_repair', 'name': '删除维修'},
                        ]
                    },
                    'asset_scrap': {
                        'name': '资产报废',
                        'permissions': [
                            {'codename': 'view_asset_scrap', 'name': '菜单查看'},
                            {'codename': 'add_asset_scrap', 'name': '新增报废'},
                            {'codename': 'change_asset_scrap', 'name': '编辑报废'},
                            {'codename': 'delete_asset_scrap', 'name': '删除报废'},
                        ]
                    },
                }
            },
            'vehicle': {
                'name': '车辆管理',
                'children': {
                    'vehicle_info': {
                        'name': '车辆信息',
                        'permissions': [
                            {'codename': 'view_vehicle_info', 'name': '菜单查看'},
                            {'codename': 'add_vehicle_info', 'name': '新增车辆'},
                            {'codename': 'change_vehicle_info', 'name': '编辑车辆'},
                            {'codename': 'delete_vehicle_info', 'name': '删除车辆'},
                        ]
                    },
                    'vehicle_apply': {
                        'name': '用车申请',
                        'permissions': [
                            {'codename': 'view_vehicle_apply', 'name': '菜单查看'},
                            {'codename': 'add_vehicle_apply', 'name': '新增用车'},
                            {'codename': 'change_vehicle_apply', 'name': '编辑用车'},
                            {'codename': 'delete_vehicle_apply', 'name': '删除用车'},
                        ]
                    },
                    'vehicle_maintenance': {
                        'name': '车辆维修',
                        'permissions': [
                            {'codename': 'view_vehicle_maintenance', 'name': '菜单查看'},
                            {'codename': 'add_vehicle_maintenance', 'name': '新增维修'},
                            {'codename': 'change_vehicle_maintenance', 'name': '编辑维修'},
                            {'codename': 'delete_vehicle_maintenance', 'name': '删除维修'},
                        ]
                    },
                    'vehicle_dispatch': {
                        'name': '车辆调度',
                        'permissions': [
                            {'codename': 'view_vehicle_dispatch', 'name': '菜单查看'},
                            {'codename': 'add_vehicle_dispatch', 'name': '新增调度'},
                            {'codename': 'change_vehicle_dispatch', 'name': '编辑调度'},
                            {'codename': 'delete_vehicle_dispatch', 'name': '删除调度'},
                        ]
                    },
                    'vehicle_upkeep': {
                        'name': '车辆保养',
                        'permissions': [
                            {'codename': 'view_vehicle_upkeep', 'name': '菜单查看'},
                            {'codename': 'add_vehicle_upkeep', 'name': '新增保养'},
                            {'codename': 'change_vehicle_upkeep', 'name': '编辑保养'},
                            {'codename': 'delete_vehicle_upkeep', 'name': '删除保养'},
                        ]
                    },
                    'vehicle_fee': {
                        'name': '车辆费用',
                        'permissions': [
                            {'codename': 'view_vehicle_fee', 'name': '菜单查看'},
                            {'codename': 'add_vehicle_fee', 'name': '新增费用'},
                            {'codename': 'change_vehicle_fee', 'name': '编辑费用'},
                            {'codename': 'delete_vehicle_fee', 'name': '删除费用'},
                        ]
                    },
                    'vehicle_oil': {
                        'name': '车辆油耗',
                        'permissions': [
                            {'codename': 'view_vehicle_oil', 'name': '菜单查看'},
                            {'codename': 'add_vehicle_oil', 'name': '新增油耗'},
                            {'codename': 'change_vehicle_oil', 'name': '编辑油耗'},
                            {'codename': 'delete_vehicle_oil', 'name': '删除油耗'},
                        ]
                    },
                }
            },
            'meeting': {
                'name': '会议管理',
                'children': {
                    'meeting_room': {
                        'name': '会议室管理',
                        'permissions': [
                            {'codename': 'view_meeting_room', 'name': '菜单查看'},
                            {'codename': 'add_meeting_room', 'name': '新增会议室'},
                            {'codename': 'change_meeting_room', 'name': '编辑会议室'},
                            {'codename': 'delete_meeting_room', 'name': '删除会议室'},
                            {'codename': 'apply_meeting', 'name': '申请会议'},
                        ]
                    },
                    'meeting_record': {
                        'name': '会议记录',
                        'permissions': [
                            {'codename': 'view_meeting_record', 'name': '菜单查看'},
                            {'codename': 'add_meeting_minutes', 'name': '新增会议纪要'},
                            {'codename': 'change_meeting_record', 'name': '编辑记录'},
                            {'codename': 'delete_meeting_record', 'name': '删除记录'},
                        ]
                    },
                    'meeting_minutes': {
                        'name': '会议纪要',
                        'permissions': [
                            {'codename': 'view_meeting_minutes', 'name': '菜单查看'},
                            {'codename': 'add_meeting_minutes', 'name': '新增纪要'},
                            {'codename': 'change_meeting_minutes', 'name': '编辑纪要'},
                            {'codename': 'delete_meeting_minutes', 'name': '删除纪要'},
                        ]
                    },
                }
            },
            'document': {
                'name': '公文管理',
                'children': {
                    'document_draft': {
                        'name': '公文起草',
                        'permissions': [
                            {'codename': 'view_document_draft', 'name': '菜单查看'},
                            {'codename': 'add_document', 'name': '新增公文'},
                            {'codename': 'change_document', 'name': '编辑公文'},
                            {'codename': 'delete_document', 'name': '删除公文'},
                        ]
                    },
                    'document_approve': {
                        'name': '公文审核',
                        'permissions': [
                            {'codename': 'view_document_approve', 'name': '菜单查看'},
                            {'codename': 'add_document_approve', 'name': '新增审核'},
                            {'codename': 'change_document_approve', 'name': '编辑审核'},
                            {'codename': 'delete_document_approve', 'name': '删除审核'},
                        ]
                    },
                    'document_publish': {
                        'name': '公文发布',
                        'permissions': [
                            {'codename': 'view_document_publish', 'name': '菜单查看'},
                            {'codename': 'add_document_publish', 'name': '新增发布'},
                            {'codename': 'change_document_publish', 'name': '编辑发布'},
                            {'codename': 'delete_document_publish', 'name': '删除发布'},
                        ]
                    },
                    'document_view': {
                        'name': '公文查看',
                        'permissions': [
                            {'codename': 'view_document_view', 'name': '菜单查看'},
                            {'codename': 'view_document_detail', 'name': '查看详情'},
                        ]
                    },
                    'document_category': {
                        'name': '公文分类',
                        'permissions': [
                            {'codename': 'view_document_category', 'name': '菜单查看'},
                            {'codename': 'add_document_category', 'name': '新增分类'},
                            {'codename': 'change_document_category', 'name': '编辑分类'},
                            {'codename': 'delete_document_category', 'name': '删除分类'},
                        ]
                    },
                }
            },
            'seal': {
                'name': '用章管理',
                'children': {
                    'seal_management': {
                        'name': '印章管理',
                        'permissions': [
                            {'codename': 'view_seal_management', 'name': '菜单查看'},
                            {'codename': 'add_seal', 'name': '新增印章'},
                            {'codename': 'change_seal', 'name': '编辑印章'},
                            {'codename': 'delete_seal', 'name': '删除印章'},
                        ]
                    },
                    'seal_application': {
                        'name': '用章申请',
                        'permissions': [
                            {'codename': 'view_seal_application', 'name': '菜单查看'},
                            {'codename': 'add_seal_application', 'name': '新增申请'},
                            {'codename': 'change_seal_application', 'name': '编辑申请'},
                            {'codename': 'delete_seal_application', 'name': '删除申请'},
                        ]
                    },
                    'seal_record': {
                        'name': '用章记录',
                        'permissions': [
                            {'codename': 'view_seal_record', 'name': '菜单查看'},
                            {'codename': 'add_seal_record', 'name': '新增记录'},
                            {'codename': 'change_seal_record', 'name': '编辑记录'},
                            {'codename': 'delete_seal_record', 'name': '删除记录'},
                        ]
                    },
                }
            },
            'notice': {
                'name': '公告列表',
                'permissions': [
                    {'codename': 'view_notice', 'name': '菜单查看'},
                    {'codename': 'view_notice_detail', 'name': '查看公告'},
                    {'codename': 'add_notice', 'name': '新增公告'},
                    {'codename': 'change_notice', 'name': '编辑公告'},
                    {'codename': 'delete_notice', 'name': '删除公告'},
                ]
            },
            'company_news': {
                'name': '公司动态',
                'permissions': [
                    {'codename': 'view_company_news', 'name': '菜单查看'},
                    {'codename': 'view_company_news_detail', 'name': '查看动态'},
                    {'codename': 'add_company_news', 'name': '新增动态'},
                    {'codename': 'change_company_news', 'name': '编辑动态'},
                    {'codename': 'delete_company_news', 'name': '删除动态'},
                ]
            },
            'notice_type': {
                'name': '通知类型',
                'permissions': [
                    {'codename': 'view_notice_type', 'name': '菜单查看'},
                    {'codename': 'add_notice_type', 'name': '新增类型'},
                    {'codename': 'change_notice_type', 'name': '编辑类型'},
                    {'codename': 'delete_notice_type', 'name': '删除类型'},
                ]
            },
        }
    },

    # 5. 个人办公
    'personal': {
        'name': '个人办公',
        'icon': 'layui-icon-user',
        'permissions': [{'codename': 'view_personal', 'name': '查看个人办公首页'}],
        'children': {
            'work_calendar': {
                'name': '工作日历',
                'permissions': [
                    {'codename': 'view_work_calendar', 'name': '菜单查看'},
                    {'codename': 'add_work_calendar', 'name': '新增工作记录'},
                    {'codename': 'change_work_calendar', 'name': '编辑工作记录'},
                    {'codename': 'delete_work_calendar', 'name': '删除工作记录'},
                ]
            },
            'report': {
                'name': '工作汇报',
                'permissions': [
                    {'codename': 'view_report', 'name': '菜单查看'},
                    {'codename': 'add_report', 'name': '新增汇报'},
                    {'codename': 'change_report', 'name': '编辑汇报'},
                    {'codename': 'delete_report', 'name': '删除汇报'},
                ]
            },
            **{
                key: {'name': name, 'permissions': [
                    {'codename': f'{action}_{key}', 'name': f'{label}{name}'}
                    for action, label in (('view', '查看'), ('add', '新增'), ('change', '编辑'), ('delete', '删除'))
                ]}
                for key, name in (('personal_note', '个人笔记'), ('personal_task', '个人任务'),
                                  ('personal_contact', '个人通讯录'))
            },
            'conversation_center': {
                'name': '沟通中心',
                'permissions': [
                    {'codename': 'view_conversation_center', 'name': '菜单查看'},
                    {'codename': 'start_direct_conversation', 'name': '发起单聊'},
                    {'codename': 'create_group_conversation', 'name': '创建群聊'},
                    {'codename': 'manage_group_conversation', 'name': '管理群聊'},
                    {'codename': 'send_conversation_message', 'name': '发送沟通消息'},
                    {'codename': 'convert_message_to_task', 'name': '消息转任务'},
                    {'codename': 'view_message_read_receipts', 'name': '查看已读回执'},
                ]
            },
            'message_center': {
                'name': '通知中心',
                'permissions': [
                    {'codename': 'view_message_center', 'name': '菜单查看'},
                    {'codename': 'view_message', 'name': '查看消息'},
                    {'codename': 'create_message', 'name': '发送消息'},
                    {'codename': 'delete_message', 'name': '删除消息'},
                    {'codename': 'mark_message_read', 'name': '标记已读'},
                    {'codename': 'star_message', 'name': '标星消息'},
                    {'codename': 'batch_message_operation', 'name': '批量操作'},
                ]
            },
            'message_preference': {
                'name': '通知偏好',
                'permissions': [
                    {'codename': 'view_message_preference', 'name': '菜单查看'},
                    {'codename': 'change_message_preference', 'name': '编辑偏好'},
                ]
            },
            'message_stats': {
                'name': '消息统计',
                'permissions': [
                    {'codename': 'view_message_stats', 'name': '菜单查看'},
                ]
            },
        }
    },

    # 6. 财务管理
    'finance': {
        'name': '财务管理',
        'icon': 'layui-icon-money',
        'children': {
            'finance_home': {
                'name': '财务工作台',
                'permissions': [
                    {'codename': 'view_finance', 'name': '菜单查看'},
                ]
            },
            **{
                code: {'name': name, 'permissions': [
                    {'codename': f'{action}_{code}', 'name': f'{label}{name}'}
                    for action, label in (('view', '查看'), ('add', '新增'), ('change', '编辑'), ('delete', '删除'))
                ]}
                for code, name in ADVANCED_FINANCE_MENUS.values()
            },
            'invoicerequest': {'name': '开票申请', 'permissions': [
                {'codename': 'view_invoicerequest', 'name': '查看开票申请'},
                {'codename': 'add_invoicerequest', 'name': '新增开票申请'},
                {'codename': 'change_invoicerequest', 'name': '处理开票申请'},
            ]},
            'orderfinancerecord': {'name': '订单财务', 'permissions': [
                {'codename': 'view_orderfinancerecord', 'name': '查看订单财务'},
            ]},
            'reimbursement': {
                'name': '报销管理',
                'permissions': [
                    {'codename': 'view_reimbursement', 'name': '菜单查看'},
                    {'codename': 'add_reimbursement', 'name': '新增报销'},
                    {'codename': 'change_reimbursement', 'name': '编辑报销'},
                    {'codename': 'delete_reimbursement', 'name': '删除报销'},
                    {'codename': 'approve_reimbursement', 'name': '审核报销'},
                    {'codename': 'batch_approve_reimbursement', 'name': '批量审批'},
                    {'codename': 'export_reimbursement', 'name': '导出列表'},
                ]
            },
            'invoice': {
                'name': '开票管理',
                'permissions': [
                    {'codename': 'view_invoice', 'name': '菜单查看'},
                    {'codename': 'add_invoice', 'name': '新增开票'},
                    {'codename': 'change_invoice', 'name': '编辑开票'},
                    {'codename': 'delete_invoice', 'name': '删除开票'},
                    {'codename': 'view_invoice_detail', 'name': '查看开票详情'},
                    {'codename': 'export_invoice', 'name': '导出开票'},
                    {'codename': 'approve_invoice', 'name': '审核开票'},
                    {'codename': 'download_invoice', 'name': '下载发票'},
                ]
            },
            'receive_invoice': {
                'name': '收票管理',
                'permissions': [
                    {'codename': 'view_receive_invoice', 'name': '菜单查看'},
                    {'codename': 'add_receive_invoice', 'name': '新增收票'},
                    {'codename': 'change_receive_invoice', 'name': '编辑收票'},
                    {'codename': 'delete_receive_invoice', 'name': '删除收票'},
                    {'codename': 'view_receive_invoice_detail', 'name': '查看收票详情'},
                    {'codename': 'export_receive_invoice', 'name': '导出收票'},
                ]
            },
            'payment_receive': {
                'name': '回款管理',
                'permissions': [
                    {'codename': 'view_payment_receive', 'name': '菜单查看'},
                    {'codename': 'add_payment_receive', 'name': '新增回款'},
                    {'codename': 'change_payment_receive', 'name': '编辑回款'},
                    {'codename': 'delete_payment_receive', 'name': '删除回款'},
                    {'codename': 'view_payment_receive_detail', 'name': '查看回款详情'},
                    {'codename': 'export_payment_receive', 'name': '导出回款'},
                ]
            },
            'payment': {
                'name': '付款管理',
                'permissions': [
                    {'codename': 'view_payment', 'name': '菜单查看'},
                    {'codename': 'add_payment', 'name': '新增付款'},
                    {'codename': 'change_payment', 'name': '编辑付款'},
                    {'codename': 'delete_payment', 'name': '删除付款'},
                    {'codename': 'view_payment_detail', 'name': '查看付款详情'},
                    {'codename': 'export_payment', 'name': '导出付款'},
                ]
            },
            'finance_statistics': {
                'name': '财务统计',
                'permissions': [{'codename': 'view_statistics', 'name': '查看全部财务统计'}],
                'children': {
                    'reimbursement_record': {
                        'name': '报销记录',
                        'permissions': [
                            {'codename': 'view_reimbursement_record', 'name': '菜单查看'},
                            {'codename': 'view_reimbursement_record_detail',
                                'name': '查看记录'},
                        ]
                    },
                    'invoice_record': {
                        'name': '开票记录',
                        'permissions': [
                            {'codename': 'view_invoice_record', 'name': '菜单查看'},
                            {'codename': 'view_invoice_record_detail', 'name': '查看记录'},
                        ]
                    },
                    'receive_invoice_record': {
                        'name': '收票记录',
                        'permissions': [
                            {'codename': 'view_receive_invoice_record', 'name': '菜单查看'},
                            {'codename': 'view_receive_invoice_record_detail',
                                'name': '查看记录'},
                        ]
                    },
                    'payment_receive_record': {
                        'name': '回款记录',
                        'permissions': [
                            {'codename': 'view_payment_receive_record', 'name': '菜单查看'},
                            {'codename': 'view_payment_receive_record_detail',
                                'name': '查看记录'},
                        ]
                    },
                    'payment_record': {
                        'name': '付款记录',
                        'permissions': [
                            {'codename': 'view_payment_record', 'name': '菜单查看'},
                            {'codename': 'view_payment_record_detail', 'name': '查看记录'},
                        ]
                    },
                }
            },
        }
    },

    # 7. 客户管理
    'customer': {
        'name': '客户管理',
        'icon': 'layui-icon-group',
        'children': {
            'customer_home': {
                'name': '客户工作台',
                'permissions': [
                    {'codename': 'view_customer', 'name': '菜单查看'},
                ]
            },
            'customer_list': {
                'name': '客户列表',
                'permissions': [
                    {'codename': 'view_customer', 'name': '菜单查看'},
                    {'codename': 'view_customer_detail', 'name': '查看客户详情'},
                    {'codename': 'add_customer', 'name': '新增客户'},
                    {'codename': 'change_customer', 'name': '编辑客户'},
                    {'codename': 'delete_customer', 'name': '删除客户'},
                    {'codename': 'batch_import_customer', 'name': '批量导入'},
                    {'codename': 'batch_delete_customer', 'name': '批量删除'},
                    {'codename': 'dial_customer', 'name': '拨号'},
                    {'codename': 'follow_customer', 'name': '跟进客户'},
                    {'codename': 'add_customer_order', 'name': '添加客户订单'},
                    {'codename': 'add_customer_contract', 'name': '添加客户合同'},
                    {'codename': 'add_customer_invoice', 'name': '添加客户发票'},
                    {'codename': 'add_customer_finance', 'name': '添加客户财务往来记录'},
                    {'codename': 'add_customer_project', 'name': '添加客户项目'},
                ]
            },
            'pool_list': {
                'name': '客户公海',
                'children': {
                    'public_customer': {
                        'name': '公海列表',
                        'permissions': [
                            {'codename': 'view_public_customer', 'name': '菜单查看'},
                            {'codename': 'add_public_customer', 'name': '新增公海客户'},
                            {'codename': 'claim_public_customer', 'name': '认领客户'},
                            {'codename': 'view_public_customer_detail',
                                'name': '公海客户详情'},
                            {'codename': 'discard_customer', 'name': '移入废弃客户'},
                        ]
                    },
                    'spider_task': {
                        'name': '爬虫任务',
                        'permissions': [
                            {'codename': 'view_spider_task', 'name': '菜单查看'},
                            {'codename': 'add_spider_task', 'name': '新增任务'},
                            {'codename': 'change_spider_task', 'name': '编辑任务'},
                            {'codename': 'delete_spider_task', 'name': '删除任务'},
                        ]
                    },
                    'ai_robot': {
                        'name': 'AI机器人',
                        'permissions': [
                            {'codename': 'view_ai_robot', 'name': '菜单查看'},
                            {'codename': 'config_ai_robot', 'name': '配置机器人'},
                            {'codename': 'view_channelcredential', 'name': '查看营销渠道'},
                            {'codename': 'add_channelcredential', 'name': '新增营销渠道'},
                            {'codename': 'change_channelcredential', 'name': '验证营销渠道'},
                            {'codename': 'add_marketingcampaign', 'name': '新增营销活动'},
                            {'codename': 'change_marketingcampaign', 'name': '管理营销活动'},
                        ]
                    },
                }
            },
            'abandoned_customer': {
                'name': '废弃客户',
                'permissions': [
                    {'codename': 'view_abandoned_customer', 'name': '菜单查看'},
                    {'codename': 'view_abandoned_customer_detail', 'name': '查看废弃客户'},
                    {'codename': 'restore_customer', 'name': '恢复客户'},
                    {'codename': 'permanently_delete_customer', 'name': '彻底删除客户'},
                ]
            },
            'customer_order': {
                'name': '客户订单',
                'permissions': [
                    {'codename': 'view_customer_order', 'name': '菜单查看'},
                    {'codename': 'view_customer_order_detail', 'name': '查看订单详情'},
                    {'codename': 'add_customer_order', 'name': '新增订单'},
                    {'codename': 'payment_customer_order', 'name': '收款订单'},
                    {'codename': 'change_customer_order', 'name': '编辑订单'},
                    {'codename': 'delete_customer_order', 'name': '删除订单'},
                ]
            },
            'follow_record': {
                'name': '跟进记录',
                'permissions': [
                    {'codename': 'view_follow_record', 'name': '菜单查看'},
                    {'codename': 'add_follow_record', 'name': '新增记录'},
                    {'codename': 'change_follow_record', 'name': '编辑记录'},
                    {'codename': 'delete_follow_record', 'name': '删除记录'},
                ]
            },
            'call_record': {
                'name': '拨号记录',
                'permissions': [
                    {'codename': 'view_call_record', 'name': '菜单查看'},
                ]
            },
            'customer_field': {
                'name': '客户字段管理',
                'permissions': [
                    {'codename': 'view_customer_field', 'name': '菜单查看'},
                    {'codename': 'add_customer_field', 'name': '新增字段'},
                    {'codename': 'change_customer_field', 'name': '编辑字段'},
                    {'codename': 'delete_customer_field', 'name': '删除字段'},
                ]
            },
            'customer_source': {
                'name': '客户来源',
                'permissions': [
                    {'codename': 'view_customer_source', 'name': '菜单查看'},
                    {'codename': 'add_customer_source', 'name': '新增来源'},
                    {'codename': 'change_customer_source', 'name': '编辑来源'},
                    {'codename': 'delete_customer_source', 'name': '删除来源'},
                ]
            },
            'customer_grade': {
                'name': '客户等级',
                'permissions': [
                    {'codename': 'view_customer_grade', 'name': '菜单查看'},
                    {'codename': 'add_customer_grade', 'name': '新增等级'},
                    {'codename': 'change_customer_grade', 'name': '编辑等级'},
                    {'codename': 'delete_customer_grade', 'name': '删除等级'},
                ]
            },
            'customer_intent': {
                'name': '客户意向',
                'permissions': [
                    {'codename': 'view_customer_intent', 'name': '菜单查看'},
                    {'codename': 'add_customer_intent', 'name': '新增意向'},
                    {'codename': 'change_customer_intent', 'name': '编辑意向'},
                    {'codename': 'delete_customer_intent', 'name': '删除意向'},
                ]
            },
            'follow_field': {
                'name': '跟进字段',
                'permissions': [
                    {'codename': 'view_follow_field', 'name': '菜单查看'},
                    {'codename': 'add_follow_field', 'name': '新增字段'},
                    {'codename': 'change_follow_field', 'name': '编辑字段'},
                    {'codename': 'delete_follow_field', 'name': '删除字段'},
                ]
            },
            'order_field': {
                'name': '订单字段',
                'permissions': [
                    {'codename': 'view_order_field', 'name': '菜单查看'},
                    {'codename': 'add_order_field', 'name': '新增字段'},
                    {'codename': 'change_order_field', 'name': '编辑字段'},
                    {'codename': 'delete_order_field', 'name': '删除字段'},
                ]
            },
        }
    },

    # 8. 产品与采购
    'basedata': {
        'name': '产品与采购',
        'icon': 'layui-icon-tabs',
        'children': {
            'product': {
                'name': '产品管理',
                'permissions': [
                    {'codename': 'view_product', 'name': '菜单查看'},
                    {'codename': 'add_product', 'name': '新增产品'},
                    {'codename': 'change_product', 'name': '编辑产品'},
                    {'codename': 'delete_product', 'name': '删除产品'},
                ]
            },
            'service': {
                'name': '服务管理',
                'permissions': [
                    {'codename': 'view_service', 'name': '菜单查看'},
                    {'codename': 'add_service', 'name': '新增服务'},
                    {'codename': 'change_service', 'name': '编辑服务'},
                    {'codename': 'delete_service', 'name': '删除服务'},
                ]
            },
            'supplier': {
                'name': '供应商管理',
                'permissions': [
                    {'codename': 'view_supplier', 'name': '菜单查看'},
                    {'codename': 'add_supplier', 'name': '新增供应商'},
                    {'codename': 'change_supplier', 'name': '编辑供应商'},
                    {'codename': 'delete_supplier', 'name': '删除供应商'},
                ]
            },
            'purchase_category': {
                'name': '采购分类',
                'permissions': [
                    {'codename': 'view_purchase_category', 'name': '菜单查看'},
                    {'codename': 'add_purchase_category', 'name': '新增分类'},
                    {'codename': 'change_purchase_category', 'name': '编辑分类'},
                    {'codename': 'delete_purchase_category', 'name': '删除分类'},
                ]
            },
            'purchase_item': {
                'name': '采购项目',
                'permissions': [
                    {'codename': 'view_purchase_item', 'name': '菜单查看'},
                    {'codename': 'add_purchase_item', 'name': '新增项目'},
                    {'codename': 'change_purchase_item', 'name': '编辑项目'},
                    {'codename': 'delete_purchase_item', 'name': '删除项目'},
                ]
            },
        }
    },

    # 9. 合同管理
    'contract': {
        'name': '合同管理',
        'icon': 'layui-icon-template-1',
        'children': {
            'contract_list': {
                'name': '合同列表',
                'permissions': [
                    {'codename': 'view_contract', 'name': '菜单查看'},
                    {'codename': 'view_contract_detail', 'name': '查看合同'},
                    {'codename': 'add_contract', 'name': '新增合同'},
                    {'codename': 'change_contract', 'name': '编辑合同'},
                    {'codename': 'delete_contract', 'name': '删除合同'},
                    {'codename': 'approve_contract', 'name': '审核合同'},
                ]
            },
            'contract_template': {
                'name': '合同模板',
                'permissions': [
                    {'codename': 'view_contract_template', 'name': '菜单查看'},
                    {'codename': 'add_contract_template', 'name': '新增模板'},
                    {'codename': 'change_contract_template', 'name': '编辑模板'},
                    {'codename': 'delete_contract_template', 'name': '删除模板'},
                    {'codename': 'approve_contract_template', 'name': '审核模板'},
                ]
            },
            'contract_archive': {
                'name': '合同归档',
                'permissions': [
                    {'codename': 'view_contract_archive', 'name': '菜单查看'},
                    {'codename': 'archive_contract', 'name': '归档合同'},
                ]
            },
            'contract_category': {
                'name': '合同分类',
                'permissions': [
                    {'codename': 'view_contract_category', 'name': '菜单查看'},
                    {'codename': 'add_contract_category', 'name': '新增分类'},
                    {'codename': 'change_contract_category', 'name': '编辑分类'},
                    {'codename': 'delete_contract_category', 'name': '删除分类'},
                ]
            },
        }
    },

    # 10. 项目管理
    'project': {
        'name': '项目管理',
        'icon': 'layui-icon-project',
        'children': {
            'project_list': {
                'name': '项目列表',
                'permissions': [
                    {'codename': 'view_project', 'name': '菜单查看'},
                    {'codename': 'view_project_detail', 'name': '查看项目'},
                    {'codename': 'add_project', 'name': '新增项目'},
                    {'codename': 'change_project', 'name': '编辑项目'},
                    {'codename': 'delete_project', 'name': '删除项目'},
                    {'codename': 'add_project_task', 'name': '新增项目任务'},
                    {'codename': 'add_project_comment', 'name': '新增项目评论'},
                    {'codename': 'change_project_comment', 'name': '编辑项目评论'},
                    {'codename': 'delete_project_comment', 'name': '删除项目评论'},
                    {'codename': 'add_project_document', 'name': '新增项目文档'},
                ]
            },
            'project_category': {
                'name': '项目分类',
                'permissions': [
                    {'codename': 'view_project_category', 'name': '菜单查看'},
                    {'codename': 'add_project_category', 'name': '新增分类'},
                    {'codename': 'change_project_category', 'name': '编辑分类'},
                    {'codename': 'delete_project_category', 'name': '删除分类'},
                ]
            },
            'task_list': {
                'name': '任务列表',
                'permissions': [
                    {'codename': 'view_task', 'name': '菜单查看'},
                    {'codename': 'add_task', 'name': '新增任务'},
                    {'codename': 'change_task', 'name': '编辑任务'},
                    {'codename': 'delete_task', 'name': '删除任务'},
                ]
            },
            'workhour': {
                'name': '工时管理',
                'permissions': [
                    {'codename': 'view_workhour', 'name': '菜单查看'},
                    {'codename': 'add_workhour', 'name': '新增工时'},
                    {'codename': 'change_workhour', 'name': '编辑工时'},
                    {'codename': 'delete_workhour', 'name': '删除工时'},
                ]
            },
            'project_document': {
                'name': '文档列表',
                'permissions': [
                    {'codename': 'view_project_document', 'name': '菜单查看'},
                    {'codename': 'add_project_document', 'name': '新增文档'},
                    {'codename': 'change_project_document', 'name': '编辑文档'},
                    {'codename': 'delete_project_document', 'name': '删除文档'},
                ]
            },
            'risk_prediction': {
                'name': '风险预测',
                'permissions': [
                    {'codename': 'view_risk_prediction', 'name': '菜单查看'},
                    {'codename': 'add_risk_prediction', 'name': '新增风险'},
                    {'codename': 'change_risk_prediction', 'name': '编辑风险'},
                    {'codename': 'delete_risk_prediction', 'name': '删除风险'},
                ]
            },
            'project_stage': {
                'name': '项目阶段',
                'permissions': [
                    {'codename': 'view_project_stage', 'name': '菜单查看'},
                    {'codename': 'add_project_stage', 'name': '新增阶段'},
                    {'codename': 'change_project_stage', 'name': '编辑阶段'},
                    {'codename': 'delete_project_stage', 'name': '删除阶段'},
                ]
            },
            'work_type': {
                'name': '工作类型',
                'permissions': [
                    {'codename': 'view_work_type', 'name': '菜单查看'},
                    {'codename': 'add_work_type', 'name': '新增类型'},
                    {'codename': 'change_work_type', 'name': '编辑类型'},
                    {'codename': 'delete_work_type', 'name': '删除类型'},
                ]
            },
        }
    },

    # 10. 生产管理
    'production': {
        'name': '生产管理',
        'icon': 'layui-icon-engine',
        'children': {
            'production_home': {
                'name': '生产工作台',
                'permissions': [
                    {'codename': 'view_production', 'name': '菜单查看'},
                    {'codename': 'manage_production_stock', 'name': '管理生产领料、退料、报废及成品入库'},
                ]
            },
            'baseinfo': {
                'name': '基础信息',
                'permissions': [{'codename': 'view_production_baseinfo', 'name': '查看生产基础信息'}],
                'children': {
                    'procedure': {
                        'name': '基本工序',
                        'permissions': [
                            {'codename': 'view_procedure', 'name': '菜单查看'},
                            {'codename': 'add_procedure', 'name': '新增工序'},
                            {'codename': 'change_procedure', 'name': '编辑工序'},
                            {'codename': 'delete_procedure', 'name': '删除工序'},
                        ]
                    },
                    'procedureset': {
                        'name': '工序集',
                        'permissions': [
                            {'codename': 'view_procedureset', 'name': '菜单查看'},
                            {'codename': 'add_procedureset', 'name': '新增工序集'},
                            {'codename': 'change_procedureset', 'name': '编辑工序集'},
                            {'codename': 'delete_procedureset', 'name': '删除工序集'},
                        ]
                    },
                    'bom': {
                        'name': 'BOM管理',
                        'permissions': [
                            {'codename': 'view_bom', 'name': '菜单查看'},
                            {'codename': 'add_bom', 'name': '新增BOM'},
                            {'codename': 'change_bom', 'name': '编辑BOM'},
                            {'codename': 'delete_bom', 'name': '删除BOM'},
                        ]
                    },
                    'equipment': {
                        'name': '设备管理',
                        'permissions': [
                            {'codename': 'view_equipment', 'name': '菜单查看'},
                            {'codename': 'add_equipment', 'name': '新增设备'},
                            {'codename': 'change_equipment', 'name': '编辑设备'},
                            {'codename': 'delete_equipment', 'name': '删除设备'},
                        ]
                    },
                    'datacollection': {
                        'name': '数据采集',
                        'permissions': [
                            {'codename': 'view_datacollection', 'name': '菜单查看'},
                            {'codename': 'add_datacollection', 'name': '新增采集'},
                            {'codename': 'change_datacollection', 'name': '编辑采集'},
                            {'codename': 'delete_datacollection', 'name': '删除采集'},
                        ]
                    },
                    'performance_analysis': {
                        'name': '性能分析',
                        'permissions': [
                            {'codename': 'view_performance_analysis', 'name': '菜单查看'},
                            {'codename': 'add_performance_analysis', 'name': '新增分析'},
                            {'codename': 'change_performance_analysis', 'name': '编辑分析'},
                            {'codename': 'delete_performance_analysis', 'name': '删除分析'},
                        ]
                    },
                    'sop': {
                        'name': 'SOP管理',
                        'permissions': [
                            {'codename': 'view_sop', 'name': '菜单查看'},
                            {'codename': 'add_sop', 'name': '新增SOP'},
                            {'codename': 'change_sop', 'name': '编辑SOP'},
                            {'codename': 'delete_sop', 'name': '删除SOP'},
                        ]
                    },
                    'production_product': {
                        'name': '产品管理',
                        'permissions': [
                            {'codename': 'view_production_product', 'name': '菜单查看'},
                            {'codename': 'add_production_product', 'name': '新增产品'},
                            {'codename': 'change_production_product', 'name': '编辑产品'},
                            {'codename': 'delete_production_product', 'name': '删除产品'},
                        ]
                    },
                    'process': {
                        'name': '工艺路线',
                        'permissions': [
                            {'codename': 'view_process', 'name': '菜单查看'},
                            {'codename': 'add_process', 'name': '新增路线'},
                            {'codename': 'change_process', 'name': '编辑路线'},
                            {'codename': 'delete_process', 'name': '删除路线'},
                        ]
                    },
                }
            },
            'production_task': {
                'name': '生产任务',
                'children': {
                    'production_plan': {
                        'name': '生产计划',
                        'permissions': [
                            {'codename': 'view_production_plan', 'name': '菜单查看'},
                            {'codename': 'add_production_plan', 'name': '新增计划'},
                            {'codename': 'change_production_plan', 'name': '编辑计划'},
                            {'codename': 'delete_production_plan', 'name': '删除计划'},
                        ]
                    },
                    'production_task': {
                        'name': '生产任务',
                        'permissions': [
                            {'codename': 'view_production_task', 'name': '菜单查看'},
                            {'codename': 'add_production_task', 'name': '新增任务'},
                            {'codename': 'change_production_task', 'name': '编辑任务'},
                            {'codename': 'delete_production_task', 'name': '删除任务'},
                        ]
                    },
                    'resource_dispatch': {
                        'name': '资源调度',
                        'permissions': [
                            {'codename': 'view_resource_dispatch', 'name': '菜单查看'},
                            {'codename': 'add_resource_dispatch', 'name': '新增调度'},
                            {'codename': 'change_resource_dispatch', 'name': '编辑调度'},
                            {'codename': 'delete_resource_dispatch', 'name': '删除调度'},
                        ]
                    },
                    'quality_check': {
                        'name': '质量管理',
                        'permissions': [
                            {'codename': 'view_quality_check', 'name': '菜单查看'},
                            {'codename': 'add_quality_check', 'name': '新增质量'},
                            {'codename': 'change_quality_check', 'name': '编辑质量'},
                            {'codename': 'delete_quality_check', 'name': '删除质量'},
                        ]
                    },
                    'equipment_monitor': {
                        'name': '设备监控',
                        'permissions': [
                            {'codename': 'view_equipment_monitor', 'name': '菜单查看'},
                            {'codename': 'add_equipment_monitor', 'name': '新增监控'},
                            {'codename': 'change_equipment_monitor', 'name': '编辑监控'},
                            {'codename': 'delete_equipment_monitor', 'name': '删除监控'},
                        ]
                    },
                }
            },
        }
    },

    # 11. 供应链管理
    'supply_chain': {
        'name': '供应链管理',
        'icon': 'layui-icon-chart-screen',
        'children': {
            'supply_chain_dashboard': {
                'name': '供应链驾驶舱',
                'permissions': [
                    {'codename': 'view_supply_chain_dashboard', 'name': '菜单查看'},
                ]
            },
            'supply_chain_inventory_analysis': {
                'name': '库存智能分析',
                'permissions': [
                    {'codename': 'view_supply_chain_inventory_analysis', 'name': '菜单查看'},
                ]
            },
            'supply_chain_forecast': {
                'name': '需求预测与备料评审',
                'permissions': [
                    {'codename': 'view_supply_chain_forecast', 'name': '菜单查看'},
                    {'codename': 'add_supply_chain_forecast', 'name': '新建预测计划'},
                    {'codename': 'approve_supply_chain_forecast', 'name': '备料评审'},
                ]
            },
            'supply_chain_outsource': {
                'name': '委外发料齐套',
                'permissions': [
                    {'codename': 'view_supply_chain_outsource', 'name': '菜单查看'},
                    {'codename': 'add_supply_chain_outsource', 'name': '新建委外发料单'},
                    {'codename': 'change_supply_chain_outsource', 'name': '齐套与发料流转'},
                ]
            },
            'supply_chain_pr_review': {
                'name': 'PR智能审核',
                'permissions': [
                    {'codename': 'view_supply_chain_pr_review', 'name': '菜单查看'},
                    {'codename': 'add_supply_chain_pr_review', 'name': '新建审核任务'},
                    {'codename': 'approve_supply_chain_pr_review', 'name': '审核与一键审批'},
                ]
            },
            'supply_chain_price_review': {
                'name': '单价智能复核',
                'permissions': [
                    {'codename': 'view_supply_chain_price_review', 'name': '菜单查看'},
                    {'codename': 'add_supply_chain_price_review', 'name': '新建复核单'},
                    {'codename': 'change_supply_chain_price_review', 'name': '规格书解析'},
                    {'codename': 'approve_supply_chain_price_review', 'name': '复核结论确认'},
                ]
            },
            'supply_chain_sample': {
                'name': '打样管理',
                'permissions': [
                    {'codename': 'view_supply_chain_sample', 'name': '菜单查看'},
                    {'codename': 'add_supply_chain_sample', 'name': '新建打样申请'},
                    {'codename': 'change_supply_chain_sample', 'name': '到货与领样处理'},
                ]
            },
        }
    },

    # 12. 进销存管理
    'inventory': {
        'name': '进销存管理',
        'icon': 'layui-icon-cart',
        'children': {
            'inventory_dashboard': {'name': '进销存工作台', 'permissions': [{'codename': 'view_inventory_dashboard', 'name': '菜单查看'}]},
            'warehouse': {'name': '仓库管理', 'permissions': [{'codename': 'view_warehouse', 'name': '菜单查看'}, {'codename': 'add_warehouse', 'name': '新增仓库'}, {'codename': 'change_warehouse', 'name': '编辑仓库'}, {'codename': 'delete_warehouse', 'name': '删除仓库'}]},
            'warehouse_location': {'name': '库位管理', 'permissions': [{'codename': 'view_warehouse_location', 'name': '菜单查看'}, {'codename': 'add_warehouse_location', 'name': '新增库位'}, {'codename': 'change_warehouse_location', 'name': '编辑库位'}, {'codename': 'delete_warehouse_location', 'name': '删除库位'}]},
            'inventory_category': {'name': '物料分类', 'permissions': [{'codename': 'view_inventory_category', 'name': '菜单查看'}, {'codename': 'add_inventory_category', 'name': '新增分类'}, {'codename': 'change_inventory_category', 'name': '编辑分类'}, {'codename': 'delete_inventory_category', 'name': '删除分类'}]},
            'inventory_item': {'name': '物料档案', 'permissions': [{'codename': 'view_inventory_item', 'name': '菜单查看'}, {'codename': 'add_inventory_item', 'name': '新增物料'}, {'codename': 'change_inventory_item', 'name': '编辑物料'}, {'codename': 'delete_inventory_item', 'name': '删除物料'}]},
            'inventory': {'name': '库存台账', 'permissions': [{'codename': 'view_inventory', 'name': '菜单查看'}]},
            'stock_transaction': {'name': '库存流水', 'permissions': [{'codename': 'view_stock_transaction', 'name': '菜单查看'}]},
            'stock_in': {'name': '入库管理', 'permissions': [{'codename': 'view_stock_in', 'name': '菜单查看'}, {'codename': 'add_stock_in', 'name': '新建入库单'}, {'codename': 'approve_stock_in', 'name': '审核与入库'}]},
            'stock_out': {'name': '出库管理', 'permissions': [{'codename': 'view_stock_out', 'name': '菜单查看'}, {'codename': 'add_stock_out', 'name': '新建出库单'}, {'codename': 'approve_stock_out', 'name': '审核与出库'}]},
            'stock_transfer': {'name': '调拨管理', 'permissions': [{'codename': 'view_stock_transfer', 'name': '菜单查看'}, {'codename': 'add_stock_transfer', 'name': '新建调拨单'}, {'codename': 'approve_stock_transfer', 'name': '审核与执行调拨'}]},
            'stock_check': {'name': '盘点管理', 'permissions': [{'codename': 'view_stock_check', 'name': '菜单查看'}, {'codename': 'add_stock_check', 'name': '新建盘点单'}, {'codename': 'approve_stock_check', 'name': '完成盘点'}]},
            'purchase_order': {'name': '采购订单', 'permissions': [{'codename': 'view_purchase_order', 'name': '菜单查看'}, {'codename': 'add_purchase_order', 'name': '新建采购单'}, {'codename': 'approve_purchase_order', 'name': '审核采购单'}]},
            'sales_order': {'name': '销售订单', 'permissions': [{'codename': 'view_sales_order', 'name': '菜单查看'}, {'codename': 'add_sales_order', 'name': '新建销售单'}, {'codename': 'approve_sales_order', 'name': '审核销售单'}]},
            'inventory_alert': {'name': '库存预警', 'permissions': [{'codename': 'view_inventory_alert', 'name': '菜单查看'}, {'codename': 'change_inventory_alert', 'name': '处理预警'}]},
            'inventory_report': {'name': '库存报表', 'permissions': [{'codename': 'view_inventory_report', 'name': '菜单查看'}, {'codename': 'export_inventory_report', 'name': '导出报表'}]},
            'inventory_cost_adjustment': {'name': '批次成本调整', 'permissions': [{'codename': 'view_inventory_cost_adjustment', 'name': '菜单查看'}, {'codename': 'add_inventory_cost_adjustment', 'name': '新建成本调整单'}, {'codename': 'approve_inventory_cost_adjustment', 'name': '审批成本调整单'}]},
            'inventory_accounting_profile': {'name': '库存会计配置', 'permissions': [{'codename': 'view_inventory_accounting_profile', 'name': '菜单查看'}, {'codename': 'change_inventory_accounting_profile', 'name': '编辑会计配置'}]},
        },
    },

    # 13. AI智能中心
    'ai': {
        'name': 'AI智能中心',
        'icon': 'layui-icon-app',
        'children': {
            'knowledge_base': {
                'name': '知识库管理',
                'permissions': [
                    {'codename': 'view_knowledge_base', 'name': '菜单查看'},
                    {'codename': 'add_knowledge_base', 'name': '新增知识库'},
                    {'codename': 'change_knowledge_base', 'name': '编辑知识库'},
                    {'codename': 'delete_knowledge_base', 'name': '删除知识库'},
                ]
            },
            'model_config': {
                'name': 'AI模型配置',
                'permissions': [
                    {'codename': 'view_model_config', 'name': '菜单查看'},
                    {'codename': 'add_model_config', 'name': '新增模型'},
                    {'codename': 'change_model_config', 'name': '编辑模型'},
                    {'codename': 'delete_model_config', 'name': '删除模型'},
                ]
            },
            'task_management': {
                'name': 'AI任务管理',
                'permissions': [
                    {'codename': 'view_ai_task', 'name': '菜单查看'},
                    {'codename': 'view_ai_task_detail', 'name': '查看任务'},
                ]
            },
            'workflow': {
                'name': 'AI工作流',
                'permissions': [
                    {'codename': 'view_ai_workflow', 'name': '菜单查看'},
                    {'codename': 'add_ai_workflow', 'name': '新增工作流'},
                    {'codename': 'change_ai_workflow', 'name': '编辑工作流'},
                    {'codename': 'delete_ai_workflow', 'name': '删除工作流'},
                ]
            },
        }
    },

    'approval': {
        'name': '审批管理',
        'permissions': [
            {'codename': 'view_approval_type', 'name': '查看审批类型'},
            {'codename': 'manage_approval_type', 'name': '管理审批类型'},
            {'codename': 'view_approval_flow', 'name': '查看审批流程'},
            {'codename': 'manage_approval_flow', 'name': '管理审批流程'},
            {'codename': 'view_approval_request', 'name': '查看本人或待办审批'},
            {'codename': 'add_approval_request', 'name': '发起审批'},
        ],
    },
    'contract_ai_review': {
        'name': 'AI 合同审查',
        'permissions': [{'codename': 'view_contract_ai_review', 'name': '访问 AI 合同审查'}],
    },

    # 13. 企业网盘
    'disk': {
        'name': '企业网盘',
        'icon': 'layui-icon-cloud',
        'children': {
            'disk_index': {
                'name': '网盘首页',
                'permissions': [
                    {'codename': 'view_disk', 'name': '菜单查看'},
                    {'codename': 'view_disk_file', 'name': '查看文件'},
                    {'codename': 'view_disk_folder', 'name': '查看文件夹'},
                    {'codename': 'add_disk_file', 'name': '新增文件'},
                    {'codename': 'add_disk_folder', 'name': '新增文件夹'},
                    {'codename': 'change_disk_file', 'name': '编辑文件'},
                    {'codename': 'change_disk_folder', 'name': '编辑文件夹'},
                    {'codename': 'delete_disk_file', 'name': '删除文件'},
                    {'codename': 'delete_disk_folder', 'name': '删除文件夹'},
                ]
            },
            'personal_file': {
                'name': '个人文件',
                'permissions': [
                    {'codename': 'view_personal_file', 'name': '菜单查看'},
                    {'codename': 'add_personal_file', 'name': '新增文件'},
                    {'codename': 'change_personal_file', 'name': '编辑文件'},
                    {'codename': 'delete_personal_file', 'name': '删除文件'},
                ]
            },
            'shared_file': {
                'name': '共享文件',
                'permissions': [
                    {'codename': 'view_shared_file', 'name': '菜单查看'},
                    {'codename': 'add_shared_file', 'name': '新增文件'},
                    {'codename': 'change_shared_file', 'name': '编辑文件'},
                    {'codename': 'delete_shared_file', 'name': '删除文件'},
                ]
            },
            'starred_file': {
                'name': '收藏文件',
                'permissions': [
                    {'codename': 'view_starred_file', 'name': '菜单查看'},
                    {'codename': 'add_starred_file', 'name': '新增文件'},
                    {'codename': 'change_starred_file', 'name': '编辑文件'},
                    {'codename': 'delete_starred_file', 'name': '删除文件'},
                ]
            },
            'share_management': {
                'name': '分享管理',
                'permissions': [
                    {'codename': 'view_share', 'name': '菜单查看'},
                    {'codename': 'add_share', 'name': '新增分享'},
                    {'codename': 'change_share', 'name': '编辑分享'},
                    {'codename': 'delete_share', 'name': '删除分享'},
                ]
            },
            'recycle': {
                'name': '回收站',
                'permissions': [
                    {'codename': 'view_recycle', 'name': '菜单查看'},
                    {'codename': 'view_recycle_list', 'name': '查看回收站'},
                    {'codename': 'clear_recycle', 'name': '清空回收站'},
                ]
            },
        }
    },
}


def get_all_permission_codenames():
    """获取所有权限节点的codename列表"""
    codenames = []
    for module_key, module_config in PERMISSION_NODES.items():
        if 'permissions' in module_config:
            for perm in module_config['permissions']:
                if perm.get('codename'):
                    codenames.append(perm['codename'])

        if 'children' in module_config:
            for child_key, child_config in module_config['children'].items():
                codenames.append(f'view_{child_key}')

                if 'permissions' in child_config:
                    for perm in child_config['permissions']:
                        if perm.get('codename'):
                            codenames.append(perm['codename'])

                if 'children' in child_config:
                    for sub_key, sub_config in child_config['children'].items(
                    ):
                        codenames.append(f'view_{sub_key}')

                        if 'permissions' in sub_config:
                            for perm in sub_config['permissions']:
                                if perm.get('codename'):
                                    codenames.append(perm['codename'])

    return codenames


def get_permission_name(codename):
    """根据codename获取权限名称"""
    for module_key, module_config in PERMISSION_NODES.items():
        if 'permissions' in module_config:
            for perm in module_config['permissions']:
                if perm.get('codename') == codename:
                    return perm.get('name', codename)

        if 'children' in module_config:
            for child_key, child_config in module_config['children'].items():
                if f'view_{child_key}' == codename:
                    return '菜单查看'

                if 'permissions' in child_config:
                    for perm in child_config['permissions']:
                        if perm.get('codename') == codename:
                            return perm.get('name', codename)

                if 'children' in child_config:
                    for sub_key, sub_config in child_config['children'].items(
                    ):
                        if f'view_{sub_key}' == codename:
                            return '菜单查看'

                        if 'permissions' in sub_config:
                            for perm in sub_config['permissions']:
                                if perm.get('codename') == codename:
                                    return perm.get('name', codename)

    return codename


def build_permission_tree():
    """构建权限树结构用于前端显示"""
    tree = []

    for module_key, module_config in PERMISSION_NODES.items():
        module_node = {
            'key': module_key,
            'title': module_config.get('name', module_key),
            'icon': module_config.get('icon', ''),
            'children': [],
            'type': 'module'
        }

        if 'children' in module_config:
            for child_key, child_config in module_config['children'].items():
                child_node = {
                    'key': child_key,
                    'title': child_config.get('name', child_key),
                    'children': [],
                    'type': 'menu'
                }

                if 'children' in child_config:
                    for sub_key, sub_config in child_config['children'].items(
                    ):
                        sub_node = {
                            'key': sub_key,
                            'title': sub_config.get('name', sub_key),
                            'permissions': sub_config.get('permissions', []),
                            'type': 'submenu'
                        }
                        child_node['children'].append(sub_node)
                else:
                    child_node['permissions'] = child_config.get(
                        'permissions', [])

                module_node['children'].append(child_node)
        else:
            module_node['permissions'] = module_config.get('permissions', [])

        tree.append(module_node)

    return tree
