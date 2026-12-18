#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
系统菜单配置文件
此文件包含系统所有菜单的配置信息，如果修改这个文件，必须同步修改数据库菜单数据，需要始终保持菜单数据一致。
"""

# 系统菜单配置
system_menus = {
    1: {
        "id": 1,
        "title": "收藏文件",
        "src": "/disk/starred/",
        "pid_id": 1274,
        "sort": 138,
        "status": 1
    },
    2: {
        "id": 2,
        "title": "知识库管理",
        "src": "/ai/knowledge-base/list/",
        "pid_id": 1271,
        "sort": 130,
        "status": 1
    },
    1095: {
        "id": 1095,
        "title": "工作台",
        "src": "/dashboard/",
        "pid_id": 0,
        "sort": 1,
        "status": 1
    },
    1096: {
        "id": 1096,
        "title": "系统管理",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 2,
        "status": 1
    },
    1097: {
        "id": 1097,
        "title": "系统配置",
        "src": "/system/config/",
        "pid_id": 1096,
        "sort": 3,
        "status": 1
    },
    1098: {
        "id": 1098,
        "title": "功能模块",
        "src": "/system/module/",
        "pid_id": 1096,
        "sort": 4,
        "status": 1
    },
    1101: {
        "id": 1101,
        "title": "操作日志",
        "src": "/system/log/",
        "pid_id": 1096,
        "sort": 6,
        "status": 1
    },
    1102: {
        "id": 1102,
        "title": "菜单管理",
        "src": "/system/menu/",
        "pid_id": 1096,
        "sort": 5,
        "status": 1
    },
    1103: {
        "id": 1103,
        "title": "附件管理",
        "src": "/system/attachment/",
        "pid_id": 1096,
        "sort": 7,
        "status": 1
    },
    1104: {
        "id": 1104,
        "title": "备份数据",
        "src": "/system/backup/",
        "pid_id": 1096,
        "sort": 8,
        "status": 1
    },
    12582: {
        "id": 12582,
        "title": "通用自定义字段",
        "src": "/common/custom-fields/",
        "pid_id": 1096,
        "sort": 9,
        "status": 1
    },
    1107: {
        "id": 1107,
        "title": "人事管理",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 9,
        "status": 1
    },
    1108: {
        "id": 1108,
        "title": "部门管理",
        "src": "/system/department/",
        "pid_id": 1107,
        "sort": 10,
        "status": 1
    },
    1109: {
        "id": 1109,
        "title": "岗位职称",
        "src": "/position/",
        "pid_id": 1107,
        "sort": 11,
        "status": 1
    },
    1405: {
        "id": 1405,
        "title": "角色管理",
        "src": "/user/group/",
        "pid_id": 1107,
        "sort": 12,
        "status": 1
    },
    1411: {
        "id": 1411,
        "title": "权限列表",
        "src": "/user/group/",
        "pid_id": 1107,
        "sort": 13,
        "status": 1
    },
    1114: {
        "id": 1114,
        "title": "奖罚管理",
        "src": "/user/reward-punishment/",
        "pid_id": 1107,
        "sort": 14,
        "status": 1
    },
    1115: {
        "id": 1115,
        "title": "员工关怀",
        "src": "/user/employee-care/",
        "pid_id": 1107,
        "sort": 15,
        "status": 1
    },
    1116: {
        "id": 1116,
        "title": "AI-HRBP",
        "src": "/hrbp/positions/",
        "pid_id": 1107,
        "sort": 16,
        "status": 1
    },
    1422: {
        "id": 1422,
        "title": "薪资管理",
        "src": "/payroll/",
        "pid_id": 1107,
        "sort": 17,
        "status": 1
    },


    1416: {
        "id": 1416,
        "title": "招聘仪表盘",
        "src": "/hrbp/dashboard/",
        "pid_id": 1107,
        "sort": 18,
        "status": 1
    },
    1417: {
        "id": 1417,
        "title": "候选人筛选",
        "src": "/hrbp/screening/",
        "pid_id": 1107,
        "sort": 19,
        "status": 1
    },
    1418: {
        "id": 1418,
        "title": "面试管理",
        "src": "/hrbp/interviews/",
        "pid_id": 1107,
        "sort": 20,
        "status": 1
    },
    1419: {
        "id": 1419,
        "title": "在线考核",
        "src": "/hrbp/exams/",
        "pid_id": 1107,
        "sort": 21,
        "status": 1
    },
    1420: {
        "id": 1420,
        "title": "入职管理",
        "src": "/hrbp/onboarding/",
        "pid_id": 1107,
        "sort": 22,
        "status": 1
    },
    1421: {
        "id": 1421,
        "title": "流程配置",
        "src": "/hrbp/config/",
        "pid_id": 1107,
        "sort": 23,
        "status": 1
    },


    1122: {
        "id": 1122,
        "title": "行政办公",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 16,
        "status": 1
    },
    1123: {
        "id": 1123,
        "title": "固定资产",
        "src": "javascript:;",
        "pid_id": 1122,
        "sort": 17,
        "status": 1
    },
    1126: {
        "id": 1126,
        "title": "资产归还",
        "src": "/system/admin_office/asset/",
        "pid_id": 1123,
        "sort": 19,
        "status": 0
    },
    1127: {
        "id": 1127,
        "title": "资产维修",
        "src": "/system/admin_office/asset_repair/",
        "pid_id": 1123,
        "sort": 20,
        "status": 1
    },
    1128: {
        "id": 1128,
        "title": "资产报废",
        "src": "/system/admin_office/asset/",
        "pid_id": 1123,
        "sort": 21,
        "status": 0
    },
    1129: {
        "id": 1129,
        "title": "车辆管理",
        "src": "javascript:;",
        "pid_id": 1122,
        "sort": 22,
        "status": 1
    },
    1130: {
        "id": 1130,
        "title": "车辆信息",
        "src": "/system/admin_office/vehicle/",
        "pid_id": 1129,
        "sort": 23,
        "status": 1
    },
    1131: {
        "id": 1131,
        "title": "用车申请",
        "src": "/system/admin_office/vehicle/",
        "pid_id": 1129,
        "sort": 24,
        "status": 0
    },
    1132: {
        "id": 1132,
        "title": "车辆维修保养",
        "src": "/system/admin_office/vehicle_maintenance/",
        "pid_id": 1129,
        "sort": 25,
        "status": 1
    },
    1133: {
        "id": 1133,
        "title": "车辆调度",
        "src": "/system/admin_office/vehicle/",
        "pid_id": 1129,
        "sort": 26,
        "status": 0
    },
    1134: {
        "id": 1134,
        "title": "车辆费用",
        "src": "/system/admin_office/vehicle_fee/",
        "pid_id": 1129,
        "sort": 27,
        "status": 1
    },
    1135: {
        "id": 1135,
        "title": "车辆油耗",
        "src": "/system/admin_office/vehicle_oil/",
        "pid_id": 1129,
        "sort": 28,
        "status": 1
    },
    1136: {
        "id": 1136,
        "title": "车辆费用旧入口",
        "src": "/system/admin_office/vehicle_fee/",
        "pid_id": 1129,
        "sort": 29,
        "status": 0
    },
    1137: {
        "id": 1137,
        "title": "会议管理",
        "src": "javascript:;",
        "pid_id": 1122,
        "sort": 30,
        "status": 1
    },
    1139: {
        "id": 1139,
        "title": "会议纪要",
        "src": "/oa/meeting/minutes/",
        "pid_id": 1137,
        "sort": 33,
        "status": 0
    },
    1140: {
        "id": 1140,
        "title": "会议室管理",
        "src": "/system/admin_office/meeting_room/",
        "pid_id": 1137,
        "sort": 31,
        "status": 1
    },
    1141: {
        "id": 1141,
        "title": "会议记录",
        "src": "/oa/meeting/list/",
        "pid_id": 1137,
        "sort": 32,
        "status": 0
    },
    1142: {
        "id": 1142,
        "title": "公文管理",
        "src": "javascript:;",
        "pid_id": 1122,
        "sort": 34,
        "status": 1
    },
    1143: {
        "id": 1143,
        "title": "公文起草",
        "src": "/system/admin_office/document/create/",
        "pid_id": 1142,
        "sort": 35,
        "status": 1
    },
    1144: {
        "id": 1144,
        "title": "公文审核",
        "src": "/system/admin_office/document/",
        "pid_id": 1142,
        "sort": 36,
        "status": 0
    },
    1145: {
        "id": 1145,
        "title": "公文发布",
        "src": "/system/admin_office/document/",
        "pid_id": 1142,
        "sort": 37,
        "status": 0
    },
    1146: {
        "id": 1146,
        "title": "公文查看",
        "src": "/system/admin_office/document/",
        "pid_id": 1142,
        "sort": 38,
        "status": 1
    },
    1147: {
        "id": 1147,
        "title": "公文分类",
        "src": "/system/admin_office/document_category/",
        "pid_id": 1142,
        "sort": 39,
        "status": 1
    },
    1150: {
        "id": 1150,
        "title": "用章管理",
        "src": "javascript:;",
        "pid_id": 1122,
        "sort": 42,
        "status": 1
    },
    1151: {
        "id": 1151,
        "title": "印章管理",
        "src": "/system/admin_office/seal/",
        "pid_id": 1150,
        "sort": 43,
        "status": 1
    },
    1152: {
        "id": 1152,
        "title": "用章申请",
        "src": "/system/admin_office/seal_application/create/",
        "pid_id": 1150,
        "sort": 44,
        "status": 1
    },
    1153: {
        "id": 1153,
        "title": "用章记录",
        "src": "/system/admin_office/seal_application/",
        "pid_id": 1150,
        "sort": 45,
        "status": 1
    },
    1154: {
        "id": 1154,
        "title": "公告列表",
        "src": "/system/admin_office/notice/",
        "pid_id": 1122,
        "sort": 46,
        "status": 1
    },
    1156: {
        "id": 1156,
        "title": "资产分类",
        "src": "/system/admin_office/asset/category/",
        "pid_id": 1122,
        "sort": 48,
        "status": 1
    },
    1157: {
        "id": 1157,
        "title": "资产品牌",
        "src": "/system/admin_office/asset/brand/",
        "pid_id": 1122,
        "sort": 49,
        "status": 1
    },
    1161: {
        "id": 1161,
        "title": "通知类型旧入口",
        "src": "/system/admin_office/notice/",
        "pid_id": 1122,
        "sort": 50,
        "status": 0
    },
    1162: {
        "id": 1162,
        "title": "个人办公",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 51,
        "status": 1
    },
    1169: {
        "id": 1169,
        "title": "工作日历",
        "src": "/personal/workcalendar/",
        "pid_id": 1162,
        "sort": 52,
        "status": 1
    },
    1170: {
        "id": 1170,
        "title": "工作汇报",
        "src": "/personal/report/",
        "pid_id": 1162,
        "sort": 54,
        "status": 1
    },
    1172: {
        "id": 1172,
        "title": "财务管理",
        "src": "/finance/",
        "pid_id": 0,
        "sort": 55,
        "status": 1
    },
    1173: {
        "id": 1173,
        "title": "财务工作台",
        "src": "/finance/",
        "pid_id": 1172,
        "sort": 1,
        "status": 1
    },
    1174: {
        "id": 1174,
        "title": "费用与付款",
        "src": "javascript:;",
        "pid_id": 1172,
        "sort": 2,
        "status": 1
    },
    1175: {
        "id": 1175,
        "title": "报销管理",
        "src": "/finance/reimbursement/",
        "pid_id": 1174,
        "sort": 1,
        "status": 1
    },
    1176: {
        "id": 1176,
        "title": "付款管理",
        "src": "/finance/payment/",
        "pid_id": 1174,
        "sort": 2,
        "status": 1
    },
    1177: {
        "id": 1177,
        "title": "费用计提",
        "src": "/finance/advanced/expense-accrual/",
        "pid_id": 1174,
        "sort": 3,
        "status": 1
    },
    1178: {
        "id": 1178,
        "title": "发票与回款",
        "src": "javascript:;",
        "pid_id": 1172,
        "sort": 3,
        "status": 1
    },
    1179: {
        "id": 1179,
        "title": "开票管理",
        "src": "/finance/invoice/",
        "pid_id": 1178,
        "sort": 1,
        "status": 1
    },
    1180: {
        "id": 1180,
        "title": "收票管理",
        "src": "/finance/receiveinvoice/",
        "pid_id": 1178,
        "sort": 2,
        "status": 1
    },
    1181: {
        "id": 1181,
        "title": "开票申请",
        "src": "/finance/invoice-request/",
        "pid_id": 1178,
        "sort": 3,
        "status": 1
    },
    1182: {
        "id": 1182,
        "title": "回款管理",
        "src": "/finance/income/",
        "pid_id": 1178,
        "sort": 4,
        "status": 1
    },
    1183: {
        "id": 1183,
        "title": "资金与往来",
        "src": "javascript:;",
        "pid_id": 1172,
        "sort": 4,
        "status": 1
    },
    1184: {
        "id": 1184,
        "title": "资金账户",
        "src": "/finance/advanced/account/",
        "pid_id": 1183,
        "sort": 1,
        "status": 1
    },
    1185: {
        "id": 1185,
        "title": "应收账款",
        "src": "/finance/advanced/receivable/",
        "pid_id": 1183,
        "sort": 2,
        "status": 1
    },
    1186: {
        "id": 1186,
        "title": "应付账款",
        "src": "/finance/advanced/payable/",
        "pid_id": 1183,
        "sort": 3,
        "status": 1
    },
    1500: {
        "id": 1500,
        "title": "现金流计划",
        "src": "/finance/advanced/cash-flow-plan/",
        "pid_id": 1183,
        "sort": 4,
        "status": 1
    },
    1501: {
        "id": 1501,
        "title": "银行流水",
        "src": "/finance/advanced/bank-transaction/",
        "pid_id": 1183,
        "sort": 5,
        "status": 1
    },
    1502: {
        "id": 1502,
        "title": "银行对账",
        "src": "/finance/advanced/bank-reconciliation/",
        "pid_id": 1183,
        "sort": 6,
        "status": 1
    },
    1503: {
        "id": 1503,
        "title": "总账核算",
        "src": "javascript:;",
        "pid_id": 1172,
        "sort": 5,
        "status": 1
    },
    1504: {
        "id": 1504,
        "title": "会计科目",
        "src": "/finance/advanced/chart-account/",
        "pid_id": 1503,
        "sort": 1,
        "status": 1
    },
    1505: {
        "id": 1505,
        "title": "总账凭证",
        "src": "/finance/advanced/ledger-voucher/",
        "pid_id": 1503,
        "sort": 2,
        "status": 1
    },
    1506: {
        "id": 1506,
        "title": "凭证明细",
        "src": "/finance/advanced/voucher-line/",
        "pid_id": 1503,
        "sort": 3,
        "status": 1
    },
    1507: {
        "id": 1507,
        "title": "期间结账",
        "src": "/finance/advanced/period-close/",
        "pid_id": 1503,
        "sort": 4,
        "status": 1
    },
    1508: {
        "id": 1508,
        "title": "预算与成本",
        "src": "javascript:;",
        "pid_id": 1172,
        "sort": 6,
        "status": 1
    },
    1509: {
        "id": 1509,
        "title": "预算管理",
        "src": "/finance/advanced/budget/",
        "pid_id": 1508,
        "sort": 1,
        "status": 1
    },
    1510: {
        "id": 1510,
        "title": "成本分摊",
        "src": "/finance/advanced/cost-allocation/",
        "pid_id": 1508,
        "sort": 2,
        "status": 1
    },
    1511: {
        "id": 1511,
        "title": "订单财务",
        "src": "/finance/order-finance/",
        "pid_id": 1508,
        "sort": 3,
        "status": 1
    },
    1512: {
        "id": 1512,
        "title": "资产与税务",
        "src": "javascript:;",
        "pid_id": 1172,
        "sort": 7,
        "status": 1
    },
    1513: {
        "id": 1513,
        "title": "固定资产财务档案",
        "src": "/finance/advanced/fixed-asset/",
        "pid_id": 1512,
        "sort": 1,
        "status": 1
    },
    1514: {
        "id": 1514,
        "title": "行政资产台账",
        "src": "/system/admin_office/asset/",
        "pid_id": 1512,
        "sort": 2,
        "status": 1
    },
    1515: {
        "id": 1515,
        "title": "税务管理",
        "src": "/finance/advanced/tax/",
        "pid_id": 1512,
        "sort": 3,
        "status": 1
    },
    1516: {
        "id": 1516,
        "title": "报表分析",
        "src": "javascript:;",
        "pid_id": 1172,
        "sort": 8,
        "status": 1
    },
    1517: {
        "id": 1517,
        "title": "财务报表",
        "src": "/finance/advanced/financial-report/",
        "pid_id": 1516,
        "sort": 1,
        "status": 1
    },
    1518: {
        "id": 1518,
        "title": "财务指标",
        "src": "/finance/advanced/financial-ratio/",
        "pid_id": 1516,
        "sort": 2,
        "status": 1
    },
    1519: {
        "id": 1519,
        "title": "报销统计",
        "src": "/finance/statistics/reimbursement/",
        "pid_id": 1516,
        "sort": 3,
        "status": 1
    },
    1520: {
        "id": 1520,
        "title": "开票统计",
        "src": "/finance/statistics/invoice/",
        "pid_id": 1516,
        "sort": 4,
        "status": 1
    },
    1521: {
        "id": 1521,
        "title": "收票统计",
        "src": "/finance/statistics/receiveinvoice/",
        "pid_id": 1516,
        "sort": 5,
        "status": 1
    },
    1522: {
        "id": 1522,
        "title": "回款统计",
        "src": "/finance/statistics/paymentreceive/",
        "pid_id": 1516,
        "sort": 6,
        "status": 1
    },
    1523: {
        "id": 1523,
        "title": "付款统计",
        "src": "/finance/statistics/payment/",
        "pid_id": 1516,
        "sort": 7,
        "status": 1
    },
    1524: {
        "id": 1524,
        "title": "业务关联",
        "src": "javascript:;",
        "pid_id": 1172,
        "sort": 9,
        "status": 0
    },
    1525: {
        "id": 1525,
        "title": "客户列表",
        "src": "/customer/",
        "pid_id": 1524,
        "sort": 1,
        "status": 0
    },
    1526: {
        "id": 1526,
        "title": "客户订单",
        "src": "/customer/orders/",
        "pid_id": 1524,
        "sort": 2,
        "status": 0
    },
    1527: {
        "id": 1527,
        "title": "项目列表",
        "src": "/project/",
        "pid_id": 1524,
        "sort": 3,
        "status": 0
    },
    1187: {
        "id": 1187,
        "title": "客户管理",
        "src": "/customer/",
        "pid_id": 0,
        "sort": 69,
        "status": 1
    },
    1188: {
        "id": 1188,
        "title": "客户列表",
        "src": "/customer/list/",
        "pid_id": 1187,
        "sort": 70,
        "status": 1
    },
    1189: {
        "id": 1189,
        "title": "客户公海",
        "src": "javascript:;",
        "pid_id": 1187,
        "sort": 71,
        "status": 1
    },
    1190: {
        "id": 1190,
        "title": "公海列表",
        "src": "/customer/public/list/",
        "pid_id": 1189,
        "sort": 72,
        "status": 1
    },
    1191: {
        "id": 1191,
        "title": "爬虫任务",
        "src": "/customer/spider_task/",
        "pid_id": 1189,
        "sort": 73,
        "status": 1
    },
    1192: {
        "id": 1192,
        "title": "AI机器人",
        "src": "/customer/public/ai-robot/",
        "pid_id": 1189,
        "sort": 74,
        "status": 1
    },
    1193: {
        "id": 1193,
        "title": "废弃客户",
        "src": "/customer/discard/",
        "pid_id": 1187,
        "sort": 75,
        "status": 1
    },
    1194: {
        "id": 1194,
        "title": "客户订单",
        "src": "/customer/order/",
        "pid_id": 1187,
        "sort": 76,
        "status": 1
    },
    1196: {
        "id": 1196,
        "title": "跟进记录",
        "src": "/customer/followup/",
        "pid_id": 1187,
        "sort": 77,
        "status": 1
    },
    1197: {
        "id": 1197,
        "title": "拨号记录",
        "src": "/customer/callrecord/",
        "pid_id": 1187,
        "sort": 78,
        "status": 1
    },
    1201: {
        "id": 1201,
        "title": "客户字段管理",
        "src": "/customer/field-management/",
        "pid_id": 1187,
        "sort": 79,
        "status": 1
    },
    1207: {
        "id": 1207,
        "title": "合同管理",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 85,
        "status": 1
    },
    1208: {
        "id": 1208,
        "title": "合同列表",
        "src": "/contract/sales/",
        "pid_id": 1207,
        "sort": 86,
        "status": 0
    },
    1209: {
        "id": 1209,
        "title": "合同模板",
        "src": "/contract/category/",
        "pid_id": 1207,
        "sort": 87,
        "status": 0
    },
    1210: {
        "id": 1210,
        "title": "合同审核",
        "src": "/contract/sales/",
        "pid_id": 1207,
        "sort": 88,
        "status": 0
    },
    1212: {
        "id": 1212,
        "title": "合同归档",
        "src": "/contract/archive/",
        "pid_id": 1207,
        "sort": 89,
        "status": 1
    },
    1213: {
        "id": 1213,
        "title": "销售合同",
        "src": "/contract/sales/",
        "pid_id": 1207,
        "sort": 90,
        "status": 1
    },
    1214: {
        "id": 1214,
        "title": "采购合同",
        "src": "/contract/purchase/",
        "pid_id": 1207,
        "sort": 91,
        "status": 1
    },
    1215: {
        "id": 1215,
        "title": "中止合同",
        "src": "/contract/terminate/",
        "pid_id": 1207,
        "sort": 92,
        "status": 1
    },
    1216: {
        "id": 1216,
        "title": "作废合同",
        "src": "/contract/cancel/",
        "pid_id": 1207,
        "sort": 93,
        "status": 1
    },
    1217: {
        "id": 1217,
        "title": "合同分类",
        "src": "/contract/category/",
        "pid_id": 1207,
        "sort": 94,
        "status": 1
    },
    1690: {
        "id": 1690,
        "title": "产品与采购",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 95,
        "status": 1
    },
    1218: {
        "id": 1218,
        "title": "产品分类",
        "src": "/contract/productcategory/",
        "pid_id": 1690,
        "sort": 95,
        "status": 1
    },
    1219: {
        "id": 1219,
        "title": "产品管理",
        "src": "/contract/product/",
        "pid_id": 1690,
        "sort": 96,
        "status": 1
    },
    1220: {
        "id": 1220,
        "title": "服务管理",
        "src": "/contract/service/",
        "pid_id": 1690,
        "sort": 97,
        "status": 1
    },
    1231: {
        "id": 1231,
        "title": "服务分类",
        "src": "/contract/servicecategory/",
        "pid_id": 1690,
        "sort": 98,
        "status": 1
    },
    1221: {
        "id": 1221,
        "title": "供应商管理",
        "src": "/contract/supplier/",
        "pid_id": 1690,
        "sort": 99,
        "status": 1
    },
    1222: {
        "id": 1222,
        "title": "采购分类",
        "src": "/contract/purchasecategory/",
        "pid_id": 1690,
        "sort": 100,
        "status": 1
    },
    1223: {
        "id": 1223,
        "title": "采购项目",
        "src": "/contract/purchaseitem/",
        "pid_id": 1690,
        "sort": 101,
        "status": 1
    },
    # ── AI 合同审查 ──
    1600: {
        "id": 1600,
        "title": "AI 合同审查",
        "src": "/contract/ai/review/list/",
        "pid_id": 1207,
        "sort": 101,
        "status": 1
    },

    1224: {
        "id": 1224,
        "title": "项目管理",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 101,
        "status": 1
    },
    1225: {
        "id": 1225,
        "title": "项目列表",
        "src": "/project/list/",
        "pid_id": 1224,
        "sort": 102,
        "status": 1
    },
    1226: {
        "id": 1226,
        "title": "项目分类",
        "src": "/project/category/",
        "pid_id": 1224,
        "sort": 103,
        "status": 1
    },
    1227: {
        "id": 1227,
        "title": "任务列表",
        "src": "/project/task/",
        "pid_id": 1224,
        "sort": 104,
        "status": 1
    },
    1228: {
        "id": 1228,
        "title": "工时管理",
        "src": "/task/workhour/",
        "pid_id": 1224,
        "sort": 105,
        "status": 1
    },
    1229: {
        "id": 1229,
        "title": "文档列表",
        "src": "/project/document/",
        "pid_id": 1224,
        "sort": 106,
        "status": 1
    },
    1230: {
        "id": 1230,
        "title": "风险预测",
        "src": "/project/ai/risk-prediction/",
        "pid_id": 1224,
        "sort": 107,
        "status": 1
    },
    1232: {
        "id": 1232,
        "title": "项目阶段",
        "src": "/project/stage/",
        "pid_id": 1224,
        "sort": 108,
        "status": 1
    },
    1233: {
        "id": 1233,
        "title": "项目分类旧入口",
        "src": "/project/category/",
        "pid_id": 1224,
        "sort": 109,
        "status": 0
    },
    1234: {
        "id": 1234,
        "title": "工作类型",
        "src": "/project/worktype/",
        "pid_id": 1224,
        "sort": 111,
        "status": 1
    },
    1235: {
        "id": 1235,
        "title": "生产管理",
        "src": "/production/",
        "pid_id": 0,
        "sort": 112,
        "status": 1
    },
    1236: {
        "id": 1236,
        "title": "基础信息",
        "src": "/production/baseinfo/",
        "pid_id": 1235,
        "sort": 113,
        "status": 1
    },
    1237: {
        "id": 1237,
        "title": "基本工序",
        "src": "/production/procedure/",
        "pid_id": 1236,
        "sort": 114,
        "status": 1
    },
    1238: {
        "id": 1238,
        "title": "工序集",
        "src": "/production/procedureset/",
        "pid_id": 1236,
        "sort": 115,
        "status": 1
    },
    1239: {
        "id": 1239,
        "title": "BOM管理",
        "src": "/production/bom/",
        "pid_id": 1236,
        "sort": 116,
        "status": 1
    },
    1240: {
        "id": 1240,
        "title": "设备管理",
        "src": "/production/equipment/",
        "pid_id": 1236,
        "sort": 117,
        "status": 1
    },
    1241: {
        "id": 1241,
        "title": "数据采集",
        "src": "/production/data/",
        "pid_id": 1236,
        "sort": 118,
        "status": 1
    },
    1242: {
        "id": 1242,
        "title": "数据源配置",
        "src": "/production/data/source/",
        "pid_id": 1241,
        "sort": 1181,
        "status": 1
    },
    1243: {
        "id": 1243,
        "title": "数据映射",
        "src": "/production/data/mapping/",
        "pid_id": 1241,
        "sort": 1182,
        "status": 1
    },
    1244: {
        "id": 1244,
        "title": "采集记录",
        "src": "/production/data/record/",
        "pid_id": 1241,
        "sort": 1183,
        "status": 1
    },
    1245: {
        "id": 1245,
        "title": "数据采集任务",
        "src": "/production/data/task/",
        "pid_id": 1241,
        "sort": 1184,
        "status": 1
    },
    1246: {
        "id": 1246,
        "title": "性能分析",
        "src": "/production/analysis/",
        "pid_id": 1236,
        "sort": 119,
        "status": 1
    },
    1247: {
        "id": 1247,
        "title": "SOP管理",
        "src": "/production/sop/",
        "pid_id": 1236,
        "sort": 120,
        "status": 1
    },
    1248: {
        "id": 1248,
        "title": "工艺路线",
        "src": "/production/process/",
        "pid_id": 1236,
        "sort": 122,
        "status": 1
    },
    1249: {
        "id": 1249,
        "title": "物料管理",
        "src": "/production/material/",
        "pid_id": 1235,
        "sort": 1225,
        "status": 1
    },
    1250: {
        "id": 1250,
        "title": "领料申请",
        "src": "/production/material/request/",
        "pid_id": 1249,
        "sort": 1226,
        "status": 1
    },
    1251: {
        "id": 1251,
        "title": "生产领料单",
        "src": "/production/material/issue/",
        "pid_id": 1249,
        "sort": 1227,
        "status": 1
    },
    1252: {
        "id": 1252,
        "title": "生产退料单",
        "src": "/production/material/return/",
        "pid_id": 1249,
        "sort": 1228,
        "status": 1
    },
    12525: {
        "id": 12525,
        "title": "废料/报废",
        "src": "/production/material/scrap/",
        "pid_id": 1249,
        "sort": 1229,
        "status": 1
    },
    1253: {
        "id": 1253,
        "title": "生产任务",
        "src": "/production/task/",
        "pid_id": 1235,
        "sort": 123,
        "status": 1
    },
    1254: {
        "id": 1254,
        "title": "生产计划",
        "src": "/production/task/plan/",
        "pid_id": 1253,
        "sort": 124,
        "status": 1
    },
    1255: {
        "id": 1255,
        "title": "生产任务",
        "src": "/production/task/execution/",
        "pid_id": 1253,
        "sort": 125,
        "status": 1
    },
    1256: {
        "id": 1256,
        "title": "资源调度",
        "src": "/production/technology/",
        "pid_id": 1253,
        "sort": 126,
        "status": 1
    },
    1257: {
        "id": 1257,
        "title": "生产线日计划",
        "src": "/production/line/dayplan/",
        "pid_id": 1256,
        "sort": 1261,
        "status": 1
    },
    1258: {
        "id": 1258,
        "title": "订单变更",
        "src": "/production/order/change/",
        "pid_id": 1256,
        "sort": 1262,
        "status": 1
    },
    1259: {
        "id": 1259,
        "title": "质量管理",
        "src": "/production/quality/",
        "pid_id": 1253,
        "sort": 127,
        "status": 1
    },
    1260: {
        "id": 1260,
        "title": "设备监控",
        "src": "/production/equipment/monitor/",
        "pid_id": 1253,
        "sort": 128,
        "status": 1
    },
    1261: {
        "id": 1261,
        "title": "完工申报",
        "src": "/production/completion/report/",
        "pid_id": 1253,
        "sort": 1281,
        "status": 1
    },
    1262: {
        "id": 1262,
        "title": "完工红冲",
        "src": "/production/completion/red-flush/",
        "pid_id": 1253,
        "sort": 1282,
        "status": 1
    },
    1263: {
        "id": 1263,
        "title": "成品入库",
        "src": "/production/product/receipt/",
        "pid_id": 1253,
        "sort": 1283,
        "status": 1
    },
    1264: {
        "id": 1264,
        "title": "订单材料确认",
        "src": "/production/order/confirmation/",
        "pid_id": 1253,
        "sort": 1284,
        "status": 1
    },
    1265: {
        "id": 1265,
        "title": "资源消耗",
        "src": "/production/resource/consumption/",
        "pid_id": 1253,
        "sort": 1285,
        "status": 1
    },
    1700: {
        "id": 1700,
        "title": "供应链管理",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 128,
        "status": 1
    },
    1701: {
        "id": 1701,
        "title": "供应链驾驶舱",
        "src": "/supply-chain/",
        "pid_id": 1700,
        "sort": 1,
        "status": 1
    },
    1702: {
        "id": 1702,
        "title": "库存智能分析",
        "src": "/supply-chain/inventory-analysis/",
        "pid_id": 1700,
        "sort": 2,
        "status": 1
    },
    1703: {
        "id": 1703,
        "title": "需求预测与备料评审",
        "src": "/supply-chain/forecast/",
        "pid_id": 1700,
        "sort": 3,
        "status": 1
    },
    1704: {
        "id": 1704,
        "title": "委外发料齐套",
        "src": "/supply-chain/outsource/",
        "pid_id": 1700,
        "sort": 4,
        "status": 1
    },
    1705: {
        "id": 1705,
        "title": "PR智能审核",
        "src": "/supply-chain/pr-review/",
        "pid_id": 1700,
        "sort": 5,
        "status": 1
    },
    1706: {
        "id": 1706,
        "title": "单价智能复核",
        "src": "/supply-chain/price-review/",
        "pid_id": 1700,
        "sort": 6,
        "status": 1
    },
    1707: {
        "id": 1707,
        "title": "打样管理",
        "src": "/supply-chain/sample/",
        "pid_id": 1700,
        "sort": 7,
        "status": 1
    },
    1710: {
        "id": 1710,
        "title": "进销存管理",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 129,
        "status": 1
    },
    1711: {"id": 1711, "title": "进销存工作台", "src": "/inventory/", "pid_id": 1710, "sort": 1, "status": 1},
    1712: {"id": 1712, "title": "仓库管理", "src": "/inventory/warehouse/", "pid_id": 1710, "sort": 2, "status": 1},
    1713: {"id": 1713, "title": "库位管理", "src": "/inventory/location/", "pid_id": 1710, "sort": 3, "status": 1},
    1714: {"id": 1714, "title": "物料分类", "src": "/inventory/category/", "pid_id": 1710, "sort": 4, "status": 1},
    1715: {"id": 1715, "title": "物料档案", "src": "/inventory/item/", "pid_id": 1710, "sort": 5, "status": 1},
    1716: {"id": 1716, "title": "库存台账", "src": "/inventory/inventory/", "pid_id": 1710, "sort": 6, "status": 1},
    1717: {"id": 1717, "title": "库存流水", "src": "/inventory/transaction/", "pid_id": 1710, "sort": 7, "status": 1},
    1718: {"id": 1718, "title": "入库管理", "src": "/inventory/stockin/", "pid_id": 1710, "sort": 8, "status": 1},
    1719: {"id": 1719, "title": "出库管理", "src": "/inventory/stockout/", "pid_id": 1710, "sort": 9, "status": 1},
    1720: {"id": 1720, "title": "调拨管理", "src": "/inventory/transfer/", "pid_id": 1710, "sort": 10, "status": 1},
    1721: {"id": 1721, "title": "盘点管理", "src": "/inventory/check/", "pid_id": 1710, "sort": 11, "status": 1},
    1722: {"id": 1722, "title": "采购订单", "src": "/inventory/purchase/", "pid_id": 1710, "sort": 12, "status": 1},
    1723: {"id": 1723, "title": "销售订单", "src": "/inventory/sales/", "pid_id": 1710, "sort": 13, "status": 1},
    1724: {"id": 1724, "title": "库存预警", "src": "/inventory/alert/", "pid_id": 1710, "sort": 14, "status": 1},
    1725: {"id": 1725, "title": "库存报表", "src": "/inventory/report/summary/", "pid_id": 1710, "sort": 15, "status": 1},
    1726: {"id": 1726, "title": "批次成本调整", "src": "/inventory/cost-adjustment/", "pid_id": 1710, "sort": 16, "status": 1},
    1727: {"id": 1727, "title": "库存会计配置", "src": "/inventory/accounting-profile/", "pid_id": 1710, "sort": 17, "status": 1},
    1728: {"id": 1728, "title": "物流费用账单", "src": "/inventory/logistics-charges/", "pid_id": 1710, "sort": 18, "status": 1},
    1271: {
        "id": 1271,
        "title": "AI智能中心",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 129,
        "status": 1
    },
    1272: {
        "id": 1272,
        "title": "AI模型配置",
        "src": "/ai/model-config/list/",
        "pid_id": 1271,
        "sort": 131,
        "status": 1
    },
    1273: {
        "id": 1273,
        "title": "AI任务管理",
        "src": "/ai/tasks/",
        "pid_id": 1271,
        "sort": 132,
        "status": 1
    },
    1274: {
        "id": 1274,
        "title": "企业网盘",
        "src": "javascript:;",
        "pid_id": 0,
        "sort": 134,
        "status": 1
    },
    1275: {
        "id": 1275,
        "title": "网盘首页",
        "src": "/disk/",
        "pid_id": 1274,
        "sort": 135,
        "status": 1
    },
    1276: {
        "id": 1276,
        "title": "个人文件",
        "src": "/disk/personal/",
        "pid_id": 1274,
        "sort": 136,
        "status": 1
    },
    1277: {
        "id": 1277,
        "title": "共享文件",
        "src": "/disk/share/",
        "pid_id": 1274,
        "sort": 137,
        "status": 1
    },
    1278: {
        "id": 1278,
        "title": "回收站",
        "src": "/disk/recycle/",
        "pid_id": 1274,
        "sort": 139,
        "status": 1
    },
    1279: {
        "id": 1279,
        "title": "员工管理",
        "src": "/user/employee/",
        "pid_id": 1107,
        "sort": 13,
        "status": 1
    },
    1280: {
        "id": 1280,
        "title": "资产管理",
        "src": "/system/admin_office/asset/",
        "pid_id": 1123,
        "sort": 18,
        "status": 1
    },
    1281: {
        "id": 1281,
        "title": "AI工作流",
        "src": "/ai/workflow/list/",
        "pid_id": 1271,
        "sort": 133,
        "status": 1
    },
    1282: {
        "id": 1282,
        "title": "智能体中心",
        "src": "/ai/agent-center/",
        "pid_id": 1271,
        "sort": 134,
        "status": 1
    },
    # 审批流程菜单 - 个人办公
    1300: {
        "id": 1300,
        "title": "审批流程",
        "src": "javascript:;",
        "pid_id": 1162,
        "sort": 55,
        "status": 1
    },
    1301: {
        "id": 1301,
        "title": "审批类型",
        "src": "/approval/approval_type/",
        "pid_id": 1300,
        "sort": 1,
        "status": 1
    },
    1302: {
        "id": 1302,
        "title": "审批流程",
        "src": "/approval/approvalflow/",
        "pid_id": 1300,
        "sort": 2,
        "status": 1
    },
    1303: {
        "id": 1303,
        "title": "我的审批",
        "src": "/approval/my/",
        "pid_id": 1300,
        "sort": 3,
        "status": 1
    },
    1304: {
        "id": 1304,
        "title": "发起审批",
        "src": "/approval/apply/",
        "pid_id": 1300,
        "sort": 4,
        "status": 1
    },
    1305: {
        "id": 1305,
        "title": "待我审批",
        "src": "/approval/pending/",
        "pid_id": 1300,
        "sort": 5,
        "status": 1
    },
    # 在线沟通菜单 - 个人办公
    1400: {
        "id": 1400,
        "title": "在线沟通",
        "src": "javascript:;",
        "pid_id": 1162,
        "sort": 56,
        "status": 1
    },
    1401: {
        "id": 1401,
        "title": "沟通中心",
        "src": "/message/conversations/page/",
        "pid_id": 1400,
        "sort": 1,
        "status": 1
    },
    1402: {
        "id": 1402,
        "title": "通知中心",
        "src": "/message/page/",
        "pid_id": 1400,
        "sort": 2,
        "status": 1
    },
    1403: {
        "id": 1403,
        "title": "通知偏好",
        "src": "/message/preference/",
        "pid_id": 1400,
        "sort": 3,
        "status": 1
    },
    1404: {
        "id": 1404,
        "title": "消息统计",
        "src": "/message/stats/page/",
        "pid_id": 1400,
        "sort": 4,
        "status": 1
    },
    12570: {"id": 12570, "title": "我的考勤", "src": "/oa/attendance/", "pid_id": 1162, "sort": 56, "status": 1},
    12571: {"id": 12571, "title": "排班与日结", "src": "/oa/attendance/manage/", "pid_id": 1107, "sort": 57, "status": 1},
    12572: {"id": 12572, "title": "外出拜访", "src": "/oa/visits/", "pid_id": 1162, "sort": 58, "status": 1},
    12573: {"id": 12573, "title": "外勤审核", "src": "/oa/visits/manage/", "pid_id": 1107, "sort": 59, "status": 1},
    12574: {"id": 12574, "title": "访客预约", "src": "/oa/visitors/", "pid_id": 1162, "sort": 60, "status": 1},
    12575: {"id": 12575, "title": "访客前台", "src": "/oa/visitors/desk/", "pid_id": 1107, "sort": 61, "status": 1},
    12576: {"id": 12576, "title": "访客管理", "src": "/oa/visitors/manage/", "pid_id": 1107, "sort": 62, "status": 1},
    12577: {"id": 12577, "title": "我的工资单", "src": "/payroll/mine/", "pid_id": 1162, "sort": 63, "status": 1},
    12578: {"id": 12578, "title": "个人办公首页", "src": "/personal/", "pid_id": 1162, "sort": 51, "status": 1},
    12579: {"id": 12579, "title": "个人任务", "src": "/personal/task/", "pid_id": 1162, "sort": 64, "status": 1},
    12580: {"id": 12580, "title": "个人笔记", "src": "/personal/note/", "pid_id": 1162, "sort": 65, "status": 1},
    12581: {"id": 12581, "title": "个人通讯录", "src": "/personal/contact/", "pid_id": 1162, "sort": 66, "status": 1},
    12530: {"id": 12530, "title": "销售工作台", "src": "/customer/crm/workbench/", "pid_id": 1187, "sort": 69, "status": 1},
    12531: {"id": 12531, "title": "销售线索", "src": "/customer/crm/leads/", "pid_id": 1187, "sort": 70, "status": 1},
    12532: {"id": 12532, "title": "商机管道", "src": "/customer/crm/opportunities/", "pid_id": 1187, "sort": 71, "status": 1},
    12533: {"id": 12533, "title": "活动与任务", "src": "/customer/crm/activities-tasks/", "pid_id": 1187, "sort": 72, "status": 1},
    12534: {"id": 12534, "title": "报价管理", "src": "/customer/crm/quotes/", "pid_id": 1187, "sort": 73, "status": 1},
    12535: {"id": 12535, "title": "销售驾驶舱", "src": "/customer/crm/dashboard/", "pid_id": 1187, "sort": 74, "status": 0},
    12536: {"id": 12536, "title": "销售预测", "src": "/customer/crm/forecast/", "pid_id": 1187, "sort": 75, "status": 1}
}

# 菜单树结构


def get_menu_tree():
    """构建菜单树结构"""
    menu_tree = []
    menu_map = {}

    # 构建菜单映射
    for menu_id, menu in system_menus.items():
        menu_map[menu_id] = menu.copy()
        menu_map[menu_id]['submenus'] = []

    # 构建菜单树
    for menu_id, menu in menu_map.items():
        if menu['pid_id'] == 0:
            menu_tree.append(menu)
        else:
            parent = menu_map.get(menu['pid_id'])
            if parent:
                parent['submenus'].append(menu)

    return menu_tree
