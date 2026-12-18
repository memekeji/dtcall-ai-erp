# -*- coding: utf-8 -*-
"""Generate isolated, repeatable business scenarios without contacting providers."""

import hashlib
import json
import logging
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from django.apps import apps
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone


PREFIX = 'DTCALL-DEMO'
logger = logging.getLogger(__name__)
BUSINESS_APPS = {
    'user', 'department', 'enterprise', 'customer', 'contract', 'project',
    'task', 'approval', 'production', 'inventory', 'finance', 'oa', 'personal',
    'message', 'disk', 'ai', 'spider', 'crm', 'hrbp', 'payroll', 'marketing',
    'supply_chain', 'system', 'work',
}
TEST_DATABASE_MARKERS = ('test', 'demo', 'yanshi')


def is_test_database_name(name):
    name = name.lower()
    return any(marker in name for marker in TEST_DATABASE_MARKERS)


# Singletons and fixed stage keys cannot be multiplied without invalidating semantics.
LIMITED_MODELS = {
    'system.DeploymentRecord': '通过现有 get_state 初始化未授权部署单例；不伪造签名许可',
    'system.SchemaVersion': '核对实际迁移指纹后维护真实版本单例',
    'hrbp.RecruitmentConfig': '使用项目现有12个招聘阶段，不虚构额外阶段键',
    'common.GenericCustomFieldDefinition': '字段定义按业务模型配置，不作为合成业务场景重复创建',
    'common.GenericCustomFieldRecord': '字段值依赖实际业务记录，不作为合成业务场景重复创建',
}


class Command(BaseCommand):
    help = '生成当前业务模型的合成测试场景，默认每项主要功能60条，关联明细另计'

    def add_arguments(self, parser):
        parser.add_argument('--data-count', type=int, default=60, help='每项主要功能至少60条，不设上限，默认60')
        parser.add_argument('--user-count', type=int, default=None, help='用户数至少60，不设上限，默认与data-count一致')
        parser.add_argument('--as-of', type=date.fromisoformat, default=None, help='固定场景日期 YYYY-MM-DD')
        parser.add_argument('--confirm-test-database', action='store_true', help='确认当前数据库为隔离测试库')
        parser.add_argument('--report-file', type=Path, help='保存模型覆盖和本次场景数量报告JSON')
        parser.add_argument('--clear', action='store_true', help='已禁用，不会清空业务数据')

    def handle(self, *args, **options):
        if options['clear']:
            raise CommandError('--clear 已禁用；请使用独立测试数据库，不要清空业务库。')
        self.count = options['data_count']
        self.user_count = self.count if options['user_count'] is None else options['user_count']
        if self.count < 60 or self.user_count < 60:
            raise CommandError('--data-count 和 --user-count 不能少于60，不设上限。')
        if self.user_count < self.count:
            raise CommandError('--user-count 不能小于 --data-count。')
        if options['report_file'] and options['report_file'].suffix.lower() != '.json':
            raise CommandError('--report-file 必须是JSON文件，不能覆盖数据库或配置。')
        if not options['confirm_test_database']:
            raise CommandError('请确认使用隔离测试数据库后添加 --confirm-test-database。')
        database_name = str(connection.settings_dict['NAME'])
        if connection.vendor == 'sqlite' and database_name != ':memory:':
            database_path = Path(database_name).resolve()
            protected = {
                (Path(settings.BASE_DIR) / 'db.sqlite3').resolve(),
                (Path(settings.BASE_DIR) / 'dev-verify.sqlite3').resolve(),
            }
            if database_path in protected:
                raise CommandError('拒绝向项目已有业务库写入；请显式配置独立测试数据库。')
        if connection.vendor != 'sqlite' and not is_test_database_name(database_name):
            markers = '、'.join(TEST_DATABASE_MARKERS)
            raise CommandError(f'非SQLite测试数据库名称必须包含 {markers}，且需显式确认。')
        self.day = options['as_of'] or (timezone.localdate() if settings.USE_TZ else date.today())
        self.at = datetime.combine(self.day, time(9))
        if settings.USE_TZ:
            self.at = timezone.make_aware(self.at)
        self.ids = defaultdict(set)
        self.primary = set()
        self.created = defaultdict(int)
        self.files_created = []
        self.storage = FileSystemStorage(location=settings.MEDIA_ROOT)
        steps = (
            self.foundation, self.customers, self.contracts, self.projects,
            self.approvals, self.production, self.inventory, self.finance,
            self.crm, self.oa, self.personal, self.messages, self.disk,
            self.ai, self.spider, self.recruitment, self.payroll,
            self.supply_chain, self.marketing, self.system, self.configuration,
            self.configuration_samples, self.relationships, self.infrastructure,
        )
        try:
            with transaction.atomic():
                from apps.common.test_data_context import test_data_generation
                from apps.user.auth_backend import clear_user_permission_caches
                from apps.user.models.menu import (
                    clear_menu_cache_data,
                    clear_module_access_cache_data,
                    suspend_menu_cache_invalidation,
                )

                with test_data_generation(), suspend_menu_cache_invalidation():
                    for step in steps:
                        self.stdout.write(f'生成场景: {step.__name__}')
                        step()
                    report = self.coverage_report()
                    if report['uncovered']:
                        raise CommandError('存在未覆盖模型: ' + ', '.join(report['uncovered']))
                    insufficient = [name for name in self.ids if name not in LIMITED_MODELS
                                    and len(self.ids[name]) < self.count]
                    if insufficient:
                        raise CommandError('模型样本数量不足: ' + ', '.join(sorted(insufficient)))

                def flush_test_data_caches():
                    try:
                        clear_menu_cache_data()
                        clear_module_access_cache_data()
                        clear_user_permission_caches((user.pk, user.did) for user in self.users)
                    except Exception:
                        logger.exception('测试数据已提交，但权限或菜单缓存失效失败')

                transaction.on_commit(flush_test_data_caches)
                from apps.message.services import ConversationService
                ConversationService.sync_system_conversations()
        except BaseException as exc:
            for name in self.files_created:
                self.storage.delete(name)
            if isinstance(exc, CommandError):
                raise
            if not isinstance(exc, Exception):
                raise
            raise CommandError(f'生成失败，所有数据库写入已回滚: {exc}') from exc
        if options['report_file']:
            path = options['report_file']
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(
            f'生成完成: {len(self.ids)}种模型，{len(self.primary)}项主要功能；'
            f'本次新增{sum(self.created.values())}条，本次场景记录{sum(map(len, self.ids.values()))}条。'
        ))

    def code(self, kind, index):
        return f'{PREFIX}-{kind}-{index + 1:04d}'

    def row(self, label, key, *, primary=False, **values):
        """Only explicit business values; never infer foreign keys or invent fields."""
        model = apps.get_model(label)
        obj = model.objects.filter(**key).first()
        if obj is None:
            obj = model(**values, **key)
            obj.save()
            # Avoid duplicate uniqueness/check queries when the database enforces these constraints.
            exclude = [f.name for f in model._meta.fields
                       if not f.primary_key and not f.blank
                       and getattr(obj, f.attname) in ('', None, [], {})
                       and f.get_default() in ('', None, [], {})]
            try:
                obj.full_clean(
                    exclude=exclude,
                    validate_unique=False,
                    validate_constraints=not connection.features.supports_table_check_constraints,
                )
            except Exception as exc:
                raise CommandError(f'{label} 测试记录校验失败: {exc}') from exc
            self.created[label] += 1
        self.ids[label].add(obj.pk)
        if primary:
            self.primary.add(label)
        return obj

    def file(self, name, content):
        from django.core.files.base import ContentFile
        path = f'test-data/{PREFIX}/{name}'
        if self.storage.exists(path):
            with self.storage.open(path, 'rb') as existing:
                if existing.read() != content:
                    raise CommandError(f'测试文件已被修改，拒绝覆盖: {path}')
        else:
            saved = self.storage.save(path, ContentFile(content))
            self.files_created.append(saved)
            if saved != path:
                raise CommandError(f'测试文件发生并发冲突: {path}')
        return path

    def coverage_report(self):
        labels = {m._meta.label for m in apps.get_models() if m._meta.app_config.name.startswith('apps.')}
        limited = set(LIMITED_MODELS)
        return {
            'as_of': str(self.day), 'data_count': self.count, 'user_count': self.user_count,
            'models': {label: {'table': apps.get_model(label)._meta.db_table,
                               'scenario_count': len(ids), 'created': self.created[label],
                               'primary': label in self.primary}
                       for label, ids in sorted(self.ids.items())},
            'limited_models': LIMITED_MODELS,
            'through_tables': self.through_counts,
            'uncovered': sorted(labels - self.ids.keys() - limited),
        }

    def foundation(self):
        self.depts, self.user_depts, self.users = [], [], []
        self.positions = []
        for i, name in enumerate(('研发', '销售', '财务', '人事', '行政', '生产')):
            self.depts.append(self.row('department.Department', {'name': f'{PREFIX}-{name}部'}, status=1))
            self.user_depts.append(self.row('user.Department', {'title': f'{PREFIX}-{name}部'}, status=1))
            self.positions.append(self.row('user.Position', {'title': f'{PREFIX}-{name}专员'}, status=1))
        for i in range(self.user_count):
            dept = self.depts[i % len(self.depts)]
            position = self.positions[i % len(self.positions)]
            username = f'dtcall_demo_{i + 1:04d}'
            user = self.row('user.Admin', {'username': username}, primary=True,
                            name=f'测试员工{i + 1:04d}', password='!', thumb='',
                            email=f'{username}@example.invalid', mobile=f'199000{i + 1:05d}',
                            did=dept.pk, position_id=position.pk, position_name=position.title,
                            job_number=self.code('EMP', i), status=1, is_staff=1,
                            birthday=int(datetime(1990, 1, 1).timestamp()), sex=1 if i % 2 else 2,
                            nation='测试民族', native_place='测试地区', current_address='测试园区',
                            education='bachelor', contact='测试紧急联系人', contact_mobile='19900000000',
                            entry_time=int((self.at - timedelta(days=365)).timestamp()))
            self.users.append(user)
            self.row('user.AdminSecondaryDepartment', {'admin': user, 'department': self.user_depts[i % 6]})
            self.row('user.EmployeeFile', {'employee': user}, primary=True,
                     gender='male' if i % 2 else 'female', birth_date=date(1990, 1, 1),
                     native_place='测试地区', address='测试园区', education='bachelor',
                     marital_status='single', emergency_contact='测试紧急联系人', emergency_phone='19900000000')
        self.admin = self.users[0]
        for i in range(self.count):
            user, dept = self.users[i], self.depts[i % 6]
            self.row('enterprise.Enterprise', {'title': self.code('ENTERPRISE', i)}, primary=True,
                     city='测试城市', address='合成测试园区', status=1)
            self.row('user.EmployeeTransfer', {'employee': user, 'transfer_reason': self.code('TRANSFER', i)},
                     primary=True, from_department=dept, to_department=self.depts[(i + 1) % 6],
                     from_position='专员', to_position='高级专员', transfer_date=self.day, applicant=self.admin,
                     status='pending')
            self.row('user.EmployeeDimission', {'employee': user, 'dimission_reason': self.code('DIMISSION', i)},
                     primary=True, dimission_type='resignation', apply_date=self.day,
                     dimission_date=self.day + timedelta(days=30), status='pending')
            self.row('user.RewardPunishment', {'title': self.code('REWARD', i)}, primary=True,
                     employee=user, type='reward', level='monetary', reason='合成奖励场景',
                     amount=Decimal('500'), effective_date=self.day, executor=self.admin)
            self.row('user.EmployeeCare', {'title': self.code('CARE', i)}, primary=True,
                     employee=user, care_type='birthday', content='合成关怀记录', care_date=self.day, executor=self.admin)
            self.row('user.EmployeeContract', {'contract_number': self.code('EMP-CONTRACT', i)}, primary=True,
                     employee=user, contract_type='fixed', start_date=self.day - timedelta(days=180),
                     end_date=self.day + timedelta(days=180), salary=Decimal('12000'), position='专员', department=dept)
            self.row('user.AdminLog', {'title': self.code('LOGIN-LOG', i)}, primary=True,
                     admin_id=user.pk, username=user.username, content='合成日志，非真实登录', ip='127.0.0.1')
            self.row('user.SystemLog', {'action': self.code('SYS-LOG', i)}, primary=True,
                     user=user, log_type='other', module='test-data', content='合成审计样例', ip_address='127.0.0.1')
            self.row('user.SystemOperationLog', {'action': self.code('OP-LOG', i)}, primary=True,
                     user=user, content='合成操作日志，非真实业务事件', ip='127.0.0.1')
            self.row('task.Task', {'title': self.code('TASK', i)}, primary=True,
                     description='合成普通任务，不注册后台定时作业', assignee=user, status=i % 2)
        for i, title in enumerate(('项目管理', '日常工作', '会议', '技术支持', '行政事务')):
            self.row('work.WorkCate', {'title': f'{PREFIX}-{title}', 'pid': 0}, sort=i, status=1)

    def customers(self):
        self.customers_list, self.contacts, self.orders, self.customer_contracts = [], [], [], []
        grade = self.row('customer.CustomerGrade', {'title': f'{PREFIX}-重点客户'}, status=1)
        source = self.row('customer.CustomerSource', {'title': f'{PREFIX}-测试来源'}, status=1)
        intent = self.row('customer.CustomerIntent', {'name': f'{PREFIX}-评估中'}, status=1)
        field = self.row('customer.CustomerField', {'field_name': 'dtcall_demo_scale'}, name='测试规模', field_type='text')
        follow_field = self.row('customer.FollowField', {'field_name': 'dtcall_demo_feedback'}, name='测试反馈', field_type='text')
        order_field = self.row('customer.OrderField', {'field_name': 'dtcall_demo_delivery'}, name='测试交付', field_type='text')
        for i in range(self.count):
            user = self.users[i]
            customer = self.row('customer.Customer', {'name': self.code('CUSTOMER', i)}, primary=True,
                                customer_source=source, grade_id=grade.pk, services_id=intent.pk,
                                province='测试省', city='测试市', address=f'测试园区{i + 1}号',
                                admin_id=user.pk, belong_uid=user.pk, belong_did=user.did,
                                principal=user, content='完全合成测试企业，不代表真实客户')
            self.customers_list.append(customer)
            contact = self.row('customer.Contact', {'customer': customer, 'contact_person': f'测试联系人{i + 1:04d}'},
                               primary=True, phone=f'199100{i + 1:05d}', email=f'contact-{i + 1}@example.invalid',
                               position='采购经理', is_primary=True)
            self.contacts.append(contact)
            self.row('customer.CustomerCreditProfile', {'customer': customer}, primary=True,
                     credit_limit=Decimal('100000'), is_active=True, approved_by=self.admin, approved_at=self.at)
            self.row('customer.CustomerCustomFieldValue', {'customer': customer, 'field': field}, value='中型')
            follow = self.row('customer.FollowRecord', {'customer': customer, 'content': self.code('FOLLOW', i)},
                              primary=True, follow_type=('phone', 'visit', 'email')[i % 3], follow_user=user,
                              next_follow_time=self.at + timedelta(days=7))
            self.row('customer.FollowRecordCustomFieldValue', {'follow_record': follow, 'field': follow_field}, value='等待报价')
            contract = self.row('customer.CustomerContract', {'contract_number': self.code('CUSTOMER-CT', i)},
                                primary=True, customer=customer, name=f'测试客户服务合同{i + 1}',
                                amount=Decimal('10000'), sign_date=self.day - timedelta(days=30),
                                end_date=self.day + timedelta(days=90), status='draft', create_user=user)
            self.customer_contracts.append(contract)
            order = self.row('customer.CustomerOrder', {'order_number': self.code('CUSTOMER-ORDER', i)},
                             primary=True, customer=customer, contract=contract, product_name='测试服务',
                             amount=Decimal('10000'), order_date=self.day, expiry_date=self.day + timedelta(days=30),
                             status=('pending', 'confirmed', 'processing')[i % 3], create_user=user,
                             reminder_channels=['email'])
            self.orders.append(order)
            self.row('customer.CustomerOrderCustomFieldValue', {'order': order, 'field': order_field}, value='电子交付')
            self.row('customer.CustomerOrderReminder', {'order': order, 'trigger': 'pre_expiry', 'channel': 'employee',
                                                        'scheduled_date': self.day}, primary=True,
                     status='suppressed', error='合成样例：禁止实际发送')
            self.row('customer.CustomerInvoice', {'invoice_number': self.code('CUSTOMER-INV', i)}, primary=True,
                     customer=customer, amount=Decimal('10000'), tax_rate=Decimal('13'), tax_amount=Decimal('1300'),
                     invoice_date=self.day, invoice_type='special', status='draft', create_user=user)
            self.row('customer.CallRecord', {'flow_id': self.code('CALL', i)}, primary=True,
                     customer=customer, customer_name=customer.name, phone=contact.phone,
                     duration=60 + i, status=i % 4, create_user=user, remark='合成通话，不会外呼')
            self.row('customer.SpiderTask', {'task_name': self.code('LEGACY-SPIDER', i)}, primary=True,
                     customer=customer, spider_keywords='合成企业', insured_count='不限', contact_phone='不限',
                     create_user=user, status=2)

    def contracts(self):
        self.products, self.suppliers, self.contract_list = [], [], []
        category = self.row('contract.ContractCate', {'title': f'{PREFIX}-销售合同'}, status=1)
        self.contract_cate = category
        self.row('contract.ContractCategory', {'name': f'{PREFIX}-销售'}, code=f'{PREFIX}-CC')
        pc = self.row('contract.ProductCategory', {'code': f'{PREFIX}-PC'}, name='测试产品分类')
        sc = self.row('contract.ServiceCategory', {'code': f'{PREFIX}-SC'}, name='测试服务分类')
        purc = self.row('contract.PurchaseCategory', {'code': f'{PREFIX}-PURC'}, name='测试采购分类')
        self.row('contract.ProductCate', {'title': f'{PREFIX}-历史产品分类'})
        for i in range(self.count):
            user = self.users[i]
            supplier = self.row('contract.Supplier', {'code': self.code('SUPPLIER', i)}, primary=True,
                                name=f'测试供应商{i + 1:04d}', contact_person=f'测试供应商联系人{i + 1}',
                                contact_phone=f'199200{i + 1:05d}', contact_email=f'supplier-{i + 1}@example.invalid')
            self.suppliers.append(supplier)
            product = self.row('contract.Product', {'code': self.code('PRODUCT', i)}, primary=True,
                               name=f'测试产品{i + 1:04d}', category=pc, unit='件', specs='标准测试规格',
                               price=Decimal('100'), admin=user)
            self.products.append(product)
            self.row('contract.Service', {'code': self.code('SERVICE', i)}, primary=True,
                     name=f'测试服务{i + 1}', category=sc, unit='次', price=Decimal('1000'), duration=8)
            self.row('contract.Services', {'code': self.code('OLD-SERVICE', i)}, primary=True,
                     title=f'测试兼容服务{i + 1}', unit='次', price=Decimal('1000'), admin=user)
            self.row('contract.PurchaseItem', {'code': self.code('PUR-ITEM', i)}, primary=True,
                     name=f'测试采购物品{i + 1}', category=purc, supplier=supplier, unit='件', reference_price=Decimal('80'))
            contract = self.row('contract.Contract', {'code': self.code('CONTRACT', i)}, primary=True,
                                name=f'测试销售合同{i + 1}', cate_id=category.pk, customer_id=self.customers_list[i].pk,
                                customer=self.customers_list[i].name, admin_id=user.pk, did=user.did,
                                cost=Decimal('10000'), content='完全合成测试合同', check_status=0,
                                sign_time=int(self.at.timestamp()), start_time=int(self.at.timestamp()),
                                end_time=int((self.at + timedelta(days=90)).timestamp()))
            self.contract_list.append(contract)
            framework = self.row('contract.SupplierFrameworkContract', {'name': self.code('FRAMEWORK', i)}, primary=True,
                                 supplier=supplier, contract_type='our', owner=user, status='draft',
                                 start_date=self.day, end_date=self.day + timedelta(days=365))
            attachment = self.file(f'contracts/{i + 1:04d}.txt', f'Synthetic contract {i + 1}\n'.encode())
            self.row('contract.SupplierFrameworkContractRevision', {'contract': framework, 'version': 1},
                     file=attachment, change_notes='合成初版', content='测试合同正文', created_by=user)
            self.row('contract.ContractAIReview', {'contract': contract, 'review_version': 1}, primary=True,
                     overall_risk_level='low', overall_summary='合成审核样例，不代表真实AI结论', reviewed_by=user)
            self.row('contract.ContractDiffRecord', {'contract': contract, 'compare_file': attachment}, primary=True,
                     original_text='测试合同原文', compare_text='测试合同修订文', compared_by=user)
            self.row('contract.ContractLegalConsultRecord', {'contract': contract, 'question': self.code('LEGAL', i)},
                     primary=True, user=user, query_type='consultation', answer='合成咨询样例，未请求外部服务', success=True)
            self.row('contract.ContractTitleChange', {'contract': contract, 'version': 1}, primary=True,
                     old_subject_id='test-old', new_subject_id='test-new', old_title='测试旧抬头',
                     new_title='测试新抬头', reason='合成变更历史', effective_at=self.at, created_by=user)

    def projects(self):
        from django.contrib.contenttypes.models import ContentType
        self.project_list, self.project_tasks = [], []
        category = self.row('project.ProjectCategory', {'code': f'{PREFIX}-PROJC'}, name='测试研发项目')
        self.row('project.ProjectStage', {'code': f'{PREFIX}-STAGE'}, name='测试实施阶段')
        self.row('project.WorkType', {'code': f'{PREFIX}-WORKTYPE'}, name='测试研发', hourly_rate=Decimal('100'))
        ct = ContentType.objects.get_for_model(apps.get_model('project.Project'))
        for i in range(self.count):
            user = self.users[i]
            project = self.row('project.Project', {'code': self.code('PROJECT', i)}, primary=True,
                               name=f'测试项目{i + 1}', category=category, manager=user, creator=self.admin,
                               customer_id=self.customers_list[i].pk, contract_id=self.customer_contracts[i].pk,
                               start_date=self.day - timedelta(days=30), end_date=self.day + timedelta(days=60),
                               department=self.depts[i % 6], budget=Decimal('10000'), actual_cost=Decimal('3000'),
                               status=2, progress=30)
            self.project_list.append(project)
            project.members.add(user, self.admin)
            self.row('project.ProjectStep', {'project': project, 'name': '测试实施阶段'},
                     manager=user, start_date=self.day - timedelta(days=30), end_date=self.day + timedelta(days=60),
                     progress=30, is_current=True)
            task = self.row('project.Task', {'project': project, 'title': self.code('PROJECT-TASK', i)}, primary=True,
                            assignee=user, creator=self.admin, status=2, progress=30,
                            start_date=self.day, end_date=self.day + timedelta(days=7), estimated_hours=8, actual_hours=3)
            self.project_tasks.append(task)
            self.row('project.WorkHour', {'task': task, 'description': '合成研发工时'}, primary=True,
                     user=user, work_date=self.day, hours=Decimal('3'))
            self.row('project.ProjectDocument', {'project': project, 'title': self.code('PROJECT-DOC', i)}, primary=True,
                     content='测试项目说明', creator=user)
            self.row('project.Comment', {'content_type': ct, 'object_id': project.pk, 'content': self.code('COMMENT', i)},
                     primary=True, user=user)
            self.row('project.ProjectRiskAnalysis', {'project': project, 'summary': self.code('RISK', i)}, primary=True,
                     risk_level='low', risk_score=20, triggered_by=user, metrics={'synthetic': True})
            self.row('contract.Purchase', {'code': self.code('PUR-CONTRACT', i)}, primary=True,
                     name=f'测试采购合同{i + 1}', cate=self.contract_cate, project=project, amount=Decimal('8000'),
                     sign_time=self.day, start_time=self.day, end_time=self.day + timedelta(days=90), admin=user)

    def approvals(self):
        self.approval_list = []
        types = []
        for i, (code, name) in enumerate((('expense', '报销'), ('leave', '请假'), ('contract', '合同'),
                                         ('purchase', '采购'), ('travel', '出差'), ('overtime', '加班'))):
            atype = self.row('approval.ApprovalType', {'code': f'{PREFIX}-{code}'}, name=f'测试{name}审批')
            flow = self.row('approval.ApprovalFlow', {'code': f'{PREFIX}-{code}-flow'},
                            name=f'测试{name}流程', approval_type=atype, form_fields='[]', is_active=False)
            step = self.row('approval.ApprovalStep', {'flow': flow, 'step_order': 1},
                            step_name='人工审核', step_type='specific_user', approver=self.admin)
            self.row('approval.ApprovalFlowEdge', {'flow': flow, 'from_node': 'start', 'to_node': str(step.pk)},
                     to_step=step, edge_type='success')
            self.row('approval.ApprovalFlowEdge', {'flow': flow, 'from_node': str(step.pk), 'to_node': 'end'},
                     from_step=step, edge_type='success')
            types.append((atype, flow, step))
        for i in range(self.count):
            atype, flow, step = types[i % len(types)]
            status = i % 5
            approval = self.row('approval.Approval', {'title': self.code('APPROVAL', i)}, primary=True,
                                flow=flow, type_id=atype.pk, applicant_id=self.users[i].pk, status=status,
                                content=json.dumps({'synthetic': True, 'amount': 500}, ensure_ascii=False),
                                reviewer=self.admin, current_step_order=1)
            self.approval_list.append(approval)
            self.row('approval.ApprovalRecord', {'approval': approval, 'step_order': 0}, step_name='提交',
                     action='submit', comment='合成审批历史', handler=self.users[i])
            self.row('approval.ApprovalTask', {'approval': approval, 'step': step}, primary=True,
                     handler=self.admin, status='pending' if status in (0, 1) else 'completed',
                     result='' if status in (0, 1) else '测试处理结果',
                     completed_at=None if status in (0, 1) else self.at)

    def production(self):
        self.plans, self.prod_tasks, self.bom_items = [], [], []
        procedure = self.row('production.ProductionProcedure', {'code': f'{PREFIX}-PROC'},
                             name='测试组装工序', standard_time=Decimal('1'), cost_per_hour=Decimal('100'), creator=self.admin)
        pset = self.row('production.ProcedureSet', {'code': f'{PREFIX}-PROCSET'}, name='测试标准工序集', creator=self.admin)
        self.row('production.ProcedureSetItem', {'procedure_set': pset, 'procedure': procedure},
                 sequence=1, estimated_time=Decimal('1'))
        for i in range(self.count):
            user, product = self.users[i], self.products[i]
            route = self.row('production.ProcessRoute', {'code': self.code('ROUTE', i)}, primary=True,
                             name=f'测试工艺路线{i + 1}', product=product, creator=user)
            self.row('production.ProcessRouteItem', {'process_route': route, 'sequence': 1}, procedure=procedure,
                     estimated_time=Decimal('1'), workstation='测试工位')
            bom = self.row('production.BOM', {'code': self.code('BOM', i)}, primary=True,
                           name=f'测试BOM{i + 1}', product=product, creator=user)
            bi = self.row('production.BOMItem', {'bom': bom, 'material_code': self.code('MATERIAL', i)},
                          material_name=f'测试物料{i + 1}', unit='件', quantity=Decimal('1'),
                          unit_cost=Decimal('80'), total_cost=Decimal('80'))
            self.bom_items.append(bi)
            equipment = self.row('production.Equipment', {'code': self.code('EQUIP', i)}, primary=True,
                                 name=f'测试设备{i + 1}', department=self.depts[i % 6], status=1, creator=user)
            plan = self.row('production.ProductionPlan', {'code': self.code('PLAN', i)}, primary=True,
                            name=f'测试生产计划{i + 1}', product=product, bom=bom, procedure_set=pset,
                            process_route=route, quantity=Decimal('100'), unit='件',
                            plan_start_date=self.day, plan_end_date=self.day + timedelta(days=30),
                            status=2, manager=user, creator=user)
            self.plans.append(plan)
            task = self.row('production.ProductionTask', {'code': self.code('PROD-TASK', i)}, primary=True,
                            plan=plan, name=f'测试生产任务{i + 1}', procedure=procedure, equipment=equipment,
                            quantity=Decimal('100'), completed_quantity=Decimal('20'), qualified_quantity=Decimal('19'),
                            defective_quantity=Decimal('1'), plan_start_time=self.at,
                            plan_end_time=self.at + timedelta(days=7), status=3, assignee=user, creator=user)
            self.prod_tasks.append(task)
            self.row('production.QualityCheck', {'task': task}, primary=True,
                     check_quantity=Decimal('20'), qualified_quantity=Decimal('19'), defective_quantity=Decimal('1'),
                     check_time=self.at, created_by=user, result=1)
            self.row('production.SOP', {'code': self.code('SOP', i)}, primary=True, name=f'测试SOP{i + 1}',
                     procedure=procedure, content='测试操作: 检查物料、组装、记录检验结果。', creator=user)
            source = self.row('production.DataSource', {'code': self.code('SOURCE', i)}, primary=True,
                              name=f'测试文件数据源{i + 1}', source_type='file', is_active=False, creator=user)
            self.row('production.DataMapping', {'data_source': source, 'name': '温度'},
                     source_path='temperature', field_type='float', target_table='production_data_point', target_field='metric_value')
            collection = self.row('production.DataCollection', {'task': task, 'parameter_name': 'temperature'},
                                  primary=True, equipment=equipment, parameter_value=Decimal('25'), unit='C',
                                  collect_time=self.at, created_by=user)
            self.row('production.DataCollectionRecord', {'data_source': source}, primary=True,
                     status='success', raw_data={'temperature': 25, 'synthetic': True},
                     processed_data={'temperature': 25}, record_count=1, success_count=1, collection_time=self.at)
            self.row('production.ProductionDataPoint', {'equipment': equipment, 'metric_name': 'temperature'},
                     primary=True, data_source=source, collection=collection, metric_value='25', metric_unit='C',
                     timestamp=self.at, task=task, procedure=procedure, metadata={'synthetic': True})
            collect_task = self.row('production.DataCollectionTask', {'name': self.code('COLLECT-TASK', i)},
                                    primary=True, task_type='manual', status='cancelled', is_active=False, creator=user)
            collect_task.data_sources.add(source)
            self.row('production.ProductionOrderChange', {'production_plan': plan, 'change_reason': self.code('PLAN-CHANGE', i)},
                     primary=True, change_type='quantity', old_value={'quantity': 100}, new_value={'quantity': 120}, creator=user)
            self.row('production.ProductionLineDayPlan', {'code': self.code('DAY-PLAN', i)}, primary=True,
                     name=f'测试产线日计划{i + 1}', production_line='测试产线', plan_date=self.day,
                     production_plan=plan, quantity=Decimal('100'), manager=user, creator=user)
            request = self.row('production.MaterialRequest', {'code': self.code('MR', i)}, primary=True,
                               production_plan=plan, production_task=task, request_date=self.day,
                               created_by=user, status=1, total_amount=Decimal('8000'))
            request_item = self.row('production.MaterialRequestItem', {'material_request': request, 'material_code': bi.material_code},
                                    bom_item=bi, material_name=bi.material_name, unit='件', request_quantity=Decimal('100'),
                                    unit_cost=Decimal('80'), amount=Decimal('8000'))
            issue = self.row('production.MaterialIssue', {'code': self.code('MI', i)}, primary=True,
                             material_request=request, production_plan=plan, issue_date=self.day,
                             created_by=user, status=1, total_amount=Decimal('8000'))
            issue_item = self.row('production.MaterialIssueItem', {'material_issue': issue, 'material_code': bi.material_code},
                                  material_request_item=request_item, material_name=bi.material_name, unit='件',
                                  issue_quantity=Decimal('100'), unit_cost=Decimal('80'), amount=Decimal('8000'))
            returned = self.row('production.MaterialReturn', {'code': self.code('MRETURN', i)}, primary=True,
                                material_issue=issue, production_plan=plan, return_date=self.day,
                                created_by=user, return_reason='测试退料', total_amount=Decimal('160'))
            self.row('production.MaterialReturnItem', {'material_return': returned, 'material_code': bi.material_code},
                     material_issue_item=issue_item, material_name=bi.material_name, unit='件',
                     return_quantity=Decimal('2'), unit_cost=Decimal('80'), amount=Decimal('160'))
            completion = self.row('production.WorkCompletionReport', {'code': self.code('COMPLETE', i)}, primary=True,
                                  production_task=task, report_date=self.day, reported_quantity=Decimal('20'),
                                  qualified_quantity=Decimal('19'), defective_quantity=Decimal('1'), created_by=user,
                                  work_hours=Decimal('2'), remarks='合成报工草稿')
            self.row('production.WorkCompletionRedFlush', {'code': self.code('RED-FLUSH', i)}, primary=True,
                     completion_report=completion, red_flush_reason='合成红冲草稿', red_flush_quantity=Decimal('1'),
                     red_flush_date=self.day, created_by=user)
            self.row('production.ProductReceipt', {'code': self.code('PROD-RECEIPT', i)}, primary=True,
                     completion_report=completion, production_plan=plan, receipt_date=self.day,
                     receipt_quantity=Decimal('19'), storage_location='测试待入库区', created_by=user)
            scrap = self.row('production.MaterialScrap', {'code': self.code('SCRAP', i)}, primary=True,
                             material_issue=issue, production_plan=plan, scrap_date=self.day,
                             scrap_reason='测试报废草稿', total_amount=Decimal('80'), created_by=user)
            self.row('production.MaterialScrapItem', {'material_scrap': scrap, 'material_code': bi.material_code},
                     material_issue_item=issue_item, material_name=bi.material_name, unit='件',
                     scrap_quantity=Decimal('1'), unit_cost=Decimal('80'), amount=Decimal('80'))
            self.row('production.OrderMaterialConfirmation', {'production_plan': plan, 'material_issue': issue},
                     primary=True, confirmed_quantity=Decimal('100'), confirmed_by=user, remarks='合成确认样例')
            self.row('production.ResourceConsumption', {'production_task': task, 'resource_name': '测试电力'},
                     primary=True, resource_type='electricity', consumed_quantity=Decimal('10'), unit='kWh',
                     cost=Decimal('8'), created_by=user)

    def inventory(self):
        self.items, self.purchase_orders, self.sales_orders, self.delivery_notes, self.inventories = [], [], [], [], []
        self.warehouses = [self.row('inventory.Warehouse', {'code': f'{PREFIX}-WH-{n}'},
                                   name=f'测试仓库{n}', manager=self.admin, status=1) for n in (1, 2)]
        category = self.row('inventory.InventoryCategory', {'code': f'{PREFIX}-IC'}, name='测试原材料', category_type='material')
        locations = [self.row('inventory.WarehouseLocation', {'warehouse': wh, 'code': f'{wh.code}-A'},
                              name='测试A区', location_type='area') for wh in self.warehouses]
        for i in range(self.count):
            user, customer, supplier = self.users[i], self.customers_list[i], self.suppliers[i]
            wh, location = self.warehouses[0], locations[0]
            item = self.row('inventory.InventoryItem', {'code': self.code('ITEM', i)}, primary=True,
                            name=f'测试物料{i + 1}', category=category, unit='件', standard_cost=Decimal('80'),
                            average_cost=Decimal('80'), min_stock=Decimal('10'), max_stock=Decimal('1000'), reorder_point=Decimal('20'))
            self.items.append(item)
            po = self.row('inventory.PurchaseOrder', {'code': self.code('PO', i)}, primary=True,
                          supplier=supplier, warehouse=wh, order_date=self.day, expected_date=self.day + timedelta(days=7),
                          total_quantity=Decimal('100'), total_amount=Decimal('8000'), creator=user, status=1)
            self.purchase_orders.append(po)
            poi = self.row('inventory.PurchaseOrderItem', {'purchase_order': po, 'item': item}, quantity=Decimal('100'),
                           unit_price=Decimal('80'), unit_cost=Decimal('80'), amount=Decimal('8000'))
            self.row('inventory.PurchasePriceHistory', {'item': item, 'supplier': supplier, 'effective_date': self.day},
                     primary=True, unit_price=Decimal('80'), creator=user)
            so = self.row('inventory.SalesOrder', {'code': self.code('SO', i)}, primary=True,
                          customer=customer, contract=self.contract_list[i], warehouse=wh, order_date=self.day,
                          expected_date=self.day + timedelta(days=14), total_quantity=Decimal('10'),
                          total_amount=Decimal('1000'), creator=user, status=1)
            self.sales_orders.append(so)
            soi = self.row('inventory.SalesOrderItem', {'sales_order': so, 'item': item}, quantity=Decimal('10'),
                           unit_price=Decimal('100'), unit_cost=Decimal('80'), amount=Decimal('1000'), cost_amount=Decimal('800'))
            si = self.row('inventory.StockIn', {'code': self.code('STOCK-IN', i)}, primary=True,
                          stock_in_type='purchase', warehouse=wh, supplier=supplier, purchase_order=po,
                          total_quantity=Decimal('100'), total_amount=Decimal('8000'), status=1, stocker=user)
            sii = self.row('inventory.StockInItem', {'stock_in': si, 'item': item}, purchase_order_item=poi,
                           location=location, batch_number=self.code('BATCH', i), quantity=Decimal('100'),
                           unit_cost=Decimal('80'), amount=Decimal('8000'))
            stock_out = self.row('inventory.StockOut', {'code': self.code('STOCK-OUT', i)}, primary=True,
                                 stock_out_type='sale', warehouse=wh, customer=customer, sales_order=so,
                                 total_quantity=Decimal('10'), total_amount=Decimal('800'), status=1, stocker=user)
            self.row('inventory.StockOutItem', {'stock_out': stock_out, 'item': item}, sales_order_item=soi,
                     location=location, batch_number=self.code('BATCH', i), quantity=Decimal('10'),
                     unit_cost=Decimal('80'), amount=Decimal('800'))
            inv = self.row('inventory.Inventory', {'item': item, 'warehouse': wh, 'location': location,
                                                   'batch_number': self.code('BATCH', i)}, primary=True,
                           quantity=Decimal('90'), unit_cost=Decimal('80'))
            self.inventories.append(inv)
            self.row('inventory.InventoryCostAdjustment', {'code': self.code('COST-ADJUST', i)}, primary=True,
                     inventory=inv, before_unit_cost=Decimal('80'), new_unit_cost=Decimal('81'),
                     quantity=Decimal('90'), adjustment_amount=Decimal('90'), creator=user)
            self.row('inventory.StockTransaction', {'transaction_code': self.code('STOCK-TX', i)}, primary=True,
                     transaction_type='stock_in', item=item, warehouse=wh, location=location,
                     batch_number=self.code('BATCH', i), quantity=Decimal('90'), unit_cost=Decimal('80'),
                     total_cost=Decimal('7200'), before_quantity=Decimal('0'), after_quantity=Decimal('90'),
                     operator=user, remark='合成期初余额交易')
            transfer = self.row('inventory.StockTransfer', {'code': self.code('TRANSFER', i)}, primary=True,
                                from_warehouse=wh, to_warehouse=self.warehouses[1], requester=user,
                                total_quantity=Decimal('5'), total_amount=Decimal('400'), status=1)
            self.row('inventory.StockTransferItem', {'stock_transfer': transfer, 'item': item},
                     from_location=location, to_location=locations[1], quantity=Decimal('5'), unit_cost=Decimal('80'), amount=Decimal('400'))
            check = self.row('inventory.StockCheck', {'code': self.code('CHECK', i)}, primary=True,
                             warehouse=wh, total_items=1, checked_items=1, checker=user, status=1)
            self.row('inventory.StockCheckItem', {'stock_check': check, 'item': item}, location=location,
                     system_quantity=Decimal('90'), actual_quantity=Decimal('90'), difference=Decimal('0'),
                     unit_cost=Decimal('80'), difference_amount=Decimal('0'))
            self.row('inventory.PurchaseFlowRecord', {'flow_id': self.code('PUR-FLOW', i)}, primary=True,
                     purchase_order_item=poi, flow_type='sample', quantity=Decimal('1'), receiver='测试收样人', handler=user)
            allocation = self.row('inventory.CargoAllocation', {'allocation_id': self.code('ALLOCATION', i)}, primary=True,
                                  sales_order_item=soi, stock_in_item=sii, quantity=Decimal('10'))
            self.row('inventory.OverdueFulfillmentRequest', {'sales_order_item': soi, 'stock_in_item': sii},
                     primary=True, quantity=Decimal('1'), amount=Decimal('100'), applicant=user, status='pending')
            shipment = self.row('inventory.Shipment', {'code': self.code('SHIPMENT', i)}, primary=True,
                                sales_order=so, status='planned', origin='测试仓库', destination='测试客户仓库')
            self.row('inventory.ShipmentItem', {'shipment': shipment, 'allocation': allocation}, quantity=Decimal('10'))
            note = self.row('inventory.DeliveryNote', {'code': self.code('DELIVERY', i)}, primary=True,
                            sales_order=so, customer=customer, total_amount=Decimal('1000'), total_weight=Decimal('10'), status='draft')
            self.delivery_notes.append(note)
            self.row('inventory.DeliveryNoteItem', {'delivery_note': note, 'allocation': allocation},
                     quantity=Decimal('10'), unit_price=Decimal('100'), amount=Decimal('1000'), weight=Decimal('10'))
            fee = self.row('inventory.TransportFee', {'code': self.code('FREIGHT', i)}, primary=True,
                           shipment=shipment, amount=Decimal('100'), total_weight=Decimal('10'), status='draft')
            self.row('inventory.TransportFeeAllocation', {'fee': fee, 'delivery_note': note},
                     amount=Decimal('100'), weight=Decimal('10'), ratio=Decimal('1'))
            self.row('inventory.LogisticsChargeBill', {'code': self.code('CHARGE', i)}, primary=True,
                     warehouse=wh, customer=customer, sales_order=so, delivery_note=note, fee_type='storage',
                     period_start=self.day, period_end=self.day + timedelta(days=1), quantity=Decimal('10'),
                     billable_days=1, unit_price=Decimal('1'), amount=Decimal('10'), created_by=user)
            self.row('inventory.DeliveryNoteFee', {'import_hash': self.code('FEE-IMPORT', i), 'source_row': 1}, primary=True,
                     delivery_note=note, fee_type='transport', amount=Decimal('100'), status='pending', created_by=user)
            self.row('inventory.FrameworkSettlement', {'code': self.code('SETTLEMENT', i)}, primary=True,
                     purchase_order=po, settlement_date=self.day, actual_quantity=Decimal('100'),
                     payment_amount=Decimal('8000'), market_unit_price=Decimal('80'), derived_unit_price=Decimal('80'), created_by=user)
            self.row('inventory.ContractDeposit', {'purchase_order': po}, primary=True, amount=Decimal('800'), status='held')
            self.row('inventory.QualityClaim', {'code': self.code('CLAIM', i)}, primary=True,
                     purchase_order=po, item=item, claim_type='quality', quantity=Decimal('1'), amount=Decimal('80'),
                     description='合成质量索赔草稿', handler=user)
            self.row('inventory.CargoLoan', {'code': self.code('LOAN', i)}, primary=True,
                     item=item, sales_order=so, borrower='测试借用单位', quantity=Decimal('1'), due_date=self.day + timedelta(days=7))
            self.row('inventory.CargoRepurchase', {'code': self.code('REPURCHASE', i)}, primary=True,
                     sales_order=so, customer=customer, item=item, quantity=Decimal('1'), original_unit_price=Decimal('100'),
                     repurchase_unit_price=Decimal('90'), difference_amount=Decimal('10'), created_by=user)
            self.row('inventory.CargoStatusEvent', {'sales_order': so, 'event_type': 'synthetic_planned'}, primary=True,
                     sales_order_item=soi, shipment=shipment, delivery_note=note, domain='fulfillment',
                     status='planned', occurred_at=self.at, actor=user, note='合成货物状态样例')
            self.row('inventory.CargoInsuranceTask', {'sales_order': so}, primary=True,
                     trade_term='CIF', status='pending', coverage_amount=Decimal('1000'), requested_by=user, assignee=user)
            self.row('inventory.InventoryAlert', {'item': item, 'warehouse': wh, 'alert_type': 'reorder'}, primary=True,
                     current_quantity=Decimal('90'), threshold_value=Decimal('100'), message='合成补货预警', status=1)
            self.row('inventory.InventoryReport', {'report_name': self.code('INV-REPORT', i)}, primary=True,
                     report_type='summary', report_params={'synthetic': True},
                     report_data={'quantity': 90, 'value': 7200, 'synthetic': True}, creator=user)
        self.row('inventory.WarehouseFeeRule', {'warehouse': self.warehouses[0], 'fee_type': 'storage',
                                               'effective_from': self.day}, unit_price=Decimal('1'), is_active=False)

    def finance(self):
        debit = self.row('finance.ChartOfAccount', {'code': f'{PREFIX}-ASSET'}, name='测试资产科目',
                         account_type='asset', balance_direction='debit')
        credit = self.row('finance.ChartOfAccount', {'code': f'{PREFIX}-INCOME'}, name='测试收入科目',
                          account_type='income', balance_direction='credit')
        self.test_asset_account, self.test_income_account = debit, credit
        account = self.row('finance.FinanceAccount', {'name': f'{PREFIX}-资金账户'},
                           account_type='bank', opening_balance=Decimal('1000000'), current_balance=Decimal('1000000'))
        for i in range(self.count):
            user, customer, order = self.users[i], self.customers_list[i], self.orders[i]
            period = f'{self.day.year - i // 12:04d}-{12 - i % 12:02d}'
            self.row('finance.Expense', {'code': self.code('EXPENSE', i)}, primary=True,
                               admin_id=user.pk, did=user.did, cost=Decimal('1000'), expense_time=int(self.at.timestamp()),
                               check_status=0, remark='合成报销草稿')
            invoice = self.row('finance.Invoice', {'code': self.code('INVOICE', i)}, primary=True,
                               customer_id=customer.pk, contract_id=self.customer_contracts[i].pk,
                               admin_id=user.pk, amount=Decimal('10000'), invoice_title=customer.name, check_status=0)
            income = self.row('finance.Income', {'invoice_id': invoice.pk, 'remark': self.code('INCOME', i)},
                              primary=True, order_id=order.pk, amount=Decimal('100'), income_date=self.at)
            self.row('finance.InvoiceVerifyRecord', {'invoice_id': invoice.pk, 'income': income}, amount=Decimal('100'))
            self.row('finance.Payment', {'remark': self.code('PAYMENT', i)}, primary=True,
                     amount=Decimal('100'), payment_date=self.at, purchase_order_id=self.purchase_orders[i].pk)
            self.row('finance.InvoiceRequest', {'order_id': order.pk, 'reason': self.code('INVOICE-REQ', i)}, primary=True,
                     applicant_id=user.pk, department_id=user.did, amount=Decimal('1000'), invoice_title=customer.name,
                     delivery_note=self.delivery_notes[i], status='pending')
            self.row('finance.TaxRecord', {'period': period, 'tax_type': 'vat'}, primary=True,
                     taxable_amount=Decimal('10000'), tax_rate=Decimal('13'), tax_amount=Decimal('1300'), status='draft')
            self.row('finance.CostAllocation', {'allocation_no': self.code('COST-ALLOC', i)}, primary=True,
                     period=period, source_type='synthetic', total_amount=Decimal('1000'), department_id=user.did,
                     project_id=self.project_list[i].pk, status='draft')
            self.row('finance.FinancialPeriodClose', {'period': period}, primary=True,
                     income_amount=Decimal('10000'), expense_amount=Decimal('8000'), profit_amount=Decimal('2000'), status='open')
            self.row('finance.FinancialReport', {'report_no': self.code('FIN-REPORT', i)}, primary=True,
                     report_type=('balance_sheet', 'income_statement', 'cash_flow')[i % 3], period=period,
                     total_assets=Decimal('100000'), total_liabilities=Decimal('30000'), total_equity=Decimal('70000'),
                     revenue_amount=Decimal('10000'), cost_amount=Decimal('8000'), profit_amount=Decimal('2000'), status='draft')
            voucher = self.row('finance.LedgerVoucher', {'voucher_no': self.code('VOUCHER', i)}, primary=True,
                               voucher_date=self.day, summary='合成平衡凭证', debit_amount=Decimal('100'), credit_amount=Decimal('100'))
            for seq, coa in enumerate((debit, credit)):
                self.row('finance.LedgerVoucherLine', {'voucher': voucher, 'summary': f'测试分录{seq + 1}'}, account=coa,
                         debit_amount=Decimal('100') if seq == 0 else Decimal('0'),
                         credit_amount=Decimal('100') if seq == 1 else Decimal('0'))
            self.row('finance.CashFlowPlan', {'plan_no': self.code('CASH-PLAN', i)}, primary=True,
                     flow_type='in' if i % 2 else 'out', expected_date=self.day + timedelta(days=7),
                     expected_amount=Decimal('1000'), account=account)
            self.row('finance.FinancialRatio', {'period': period, 'name': self.code('RATIO', i)}, primary=True,
                     ratio_type='profitability', value=Decimal('20'), target_value=Decimal('25'), unit='%')
            self.row('finance.ExpenseAccrual', {'accrual_no': self.code('ACCRUAL', i)}, primary=True,
                     period=period, expense_type='测试租金', amount=Decimal('1000'), department_id=user.did,
                     project_id=self.project_list[i].pk, voucher=voucher)
            self.row('finance.OrderFinanceRecord', {'order_id': order.pk}, primary=True, total_amount=order.amount,
                     paid_amount=Decimal('0'), payment_status='pending')
            # The order post_save signal owns its receivable; reuse that service-created row.
            from apps.finance.services import FinanceLinkageService
            receivable = FinanceLinkageService.ensure_customer_order_account(order)[1]
            self.ids[receivable._meta.label].add(receivable.pk)
            self.primary.add(receivable._meta.label)
            self.row('finance.FinanceBudget', {'name': self.code('BUDGET', i)}, primary=True,
                     department_id=user.did, project_id=self.project_list[i].pk,
                     period_type='month', start_date=self.day, end_date=self.day + timedelta(days=30),
                     budget_amount=Decimal('10000'), used_amount=Decimal('1000'), status='draft')
            self.row('finance.AccountsPayable', {'code': self.code('PAYABLE', i)}, primary=True,
                     supplier_id=self.suppliers[i].pk, purchase_order_id=self.purchase_orders[i].pk,
                     amount=Decimal('8000'), paid_amount=Decimal('0'), status='pending')
            self.row('finance.BankTransaction', {'transaction_no': self.code('BANK-TX', i)}, primary=True,
                               account=account, transaction_date=self.at, direction='in', amount=Decimal('100'),
                               counterparty=customer.name, related_type='income', related_id=income.pk)
            self.row('finance.BankReconciliation', {'account': account, 'period': period}, primary=True,
                     book_balance=Decimal('1000000'), bank_balance=Decimal('1000000'), difference_amount=Decimal('0'), status='balanced')
            balance = self.row('finance.CustomerBalanceAccount', {'customer': customer}, primary=True,
                               balance=Decimal('100'), currency='CNY')
            self.row('finance.CustomerBalanceEntry', {'account': balance, 'source_type': 'synthetic', 'source_id': order.pk},
                     primary=True, entry_type='credit', amount=Decimal('100'), description='合成期初余额', created_by=user)

    def crm(self):
        self.opportunities = []
        pipeline = self.row('crm.SalesPipeline', {'code': f'{PREFIX}-PIPE'}, name='测试销售流程', created_by=self.admin)
        stages = []
        for i, (code, name, probability) in enumerate((('discovery', '需求发现', 20), ('proposal', '报价', 60), ('negotiation', '谈判', 85))):
            stages.append(self.row('crm.OpportunityStage', {'pipeline': pipeline, 'code': code},
                                   name=name, sort_order=i + 1, probability=Decimal(probability)))
        policy = self.row('crm.CPQApprovalPolicy', {'name': f'{PREFIX}-折扣政策'},
                          min_discount_rate=Decimal('20'), min_margin_rate=Decimal('10'), approver=self.admin, is_active=False)
        book = self.row('crm.PriceBook', {'name': f'{PREFIX}-价目表'}, currency='CNY', created_by=self.admin)
        rule = self.row('crm.AutomationRule', {'code': f'{PREFIX}-RULE'}, name='测试规则', trigger_type='synthetic',
                        status='draft', conditions={'synthetic': True}, actions=[{'type': 'create_task', 'title': '测试待办'}], created_by=self.admin)
        model_version = self.row('crm.CRMModelVersion', {'name': f'{PREFIX}-模型', 'version': '1.0'},
                                 model_type='synthetic', status='draft', config={'synthetic': True},
                                 feature_schema={'type': 'object'}, metrics={'synthetic': True})
        for i in range(self.count):
            user, customer, contact, product = self.users[i], self.customers_list[i], self.contacts[i], self.products[i]
            stage = stages[i % len(stages)]
            lead = self.row('crm.Lead', {'company_name': self.code('LEAD', i)}, primary=True,
                            contact_name=contact.contact_person, phone=contact.phone, email=contact.email,
                            owner=user, created_by=user, department=self.depts[i % 6], score=20 + i % 80,
                            status=('new', 'assigned', 'contacted', 'nurturing', 'qualified', 'invalid')[i % 6])
            opportunity = self.row('crm.Opportunity', {'name': self.code('OPPORTUNITY', i)}, primary=True,
                                   customer=customer, primary_contact=contact, source_lead=lead, pipeline=pipeline, stage=stage,
                                   owner=user, department=self.depts[i % 6], amount=Decimal('1000'), probability=stage.probability,
                                   expected_close_date=self.day + timedelta(days=30), description='合成测试商机')
            self.opportunities.append(opportunity)
            self.row('crm.CustomerTeamMember', {'customer': customer, 'user': user}, role='owner', can_edit=True)
            self.row('crm.OpportunityProduct', {'opportunity': opportunity, 'product': product},
                     product_name=product.name, product_code=product.code, spec=product.specs, unit='件',
                     quantity=Decimal('10'), list_price=Decimal('100'), unit_price=Decimal('100'), cost_price=Decimal('80'))
            self.row('crm.OpportunityStageHistory', {'opportunity': opportunity, 'reason': '合成创建历史'},
                     to_stage=stage, changed_by=user, amount=Decimal('1000'), probability=stage.probability)
            competitor = self.row('crm.Competitor', {'name': self.code('COMPETITOR', i)}, primary=True,
                                  website='https://example.invalid', strengths='测试优势', weaknesses='测试劣势')
            self.row('crm.OpportunityCompetitor', {'opportunity': opportunity, 'competitor': competitor}, notes='合成竞品对比')
            activity = self.row('crm.SalesActivity', {'subject': self.code('ACTIVITY', i)}, primary=True,
                                activity_type='visit', content='合成拜访记录', occurred_at=self.at, owner=user,
                                customer=customer, contact=contact, opportunity=opportunity, lead=lead, created_by=user)
            self.row('crm.MobileActivityEvidence', {'activity': activity, 'provider_reference': self.code('EVIDENCE', i)},
                     evidence_type='checkin', latitude=Decimal('22.54'), longitude=Decimal('114.06'),
                     accuracy_meters=Decimal('10'), address='合成测试地点', created_by=user)
            sales_task = self.row('crm.SalesTask', {'title': self.code('SALES-TASK', i)}, primary=True,
                                  owner=user, customer=customer, contact=contact, opportunity=opportunity,
                                  status='pending', due_at=self.at + timedelta(days=7), created_by=user)
            quote = self.row('crm.Quote', {'quote_number': self.code('QUOTE', i)}, primary=True,
                             opportunity=opportunity, customer=customer, status='draft', created_by=user,
                             valid_until=self.day + timedelta(days=30))
            self.row('crm.QuoteLine', {'quote': quote, 'line_no': 1}, product=product,
                     product_name=product.name, product_code=product.code, quantity=Decimal('10'),
                     unit_price=Decimal('100'), list_price=Decimal('100'), cost_price=Decimal('80'), tax_rate=Decimal('13'))
            quote.refresh_from_db()
            self.row('crm.QuoteVersion', {'quote': quote, 'version_no': 1},
                     snapshot={'total_amount': str(quote.total_amount), 'synthetic': True}, created_by=user)
            self.row('crm.CPQApproval', {'quote': quote, 'policy': policy}, primary=True, reason='合成折扣审批草稿')
            self.row('crm.PriceBookEntry', {'price_book': book, 'product': product}, list_price=Decimal('100'), floor_price=Decimal('80'))
            event = self.row('crm.CRMEvent', {'idempotency_key': self.code('CRM-EVENT', i)}, primary=True,
                             event_type='synthetic', aggregate_type='opportunity', aggregate_id=str(opportunity.pk),
                             payload={'synthetic': True}, status='completed', processed_at=self.at)
            self.row('crm.AutomationExecution', {'idempotency_key': self.code('AUTO-EXEC', i)}, primary=True,
                     rule=rule, event=event, status='skipped', input_snapshot={'synthetic': True}, result={'reason': '不实际执行自动化'})
            health = self.row('crm.CustomerHealthSnapshot', {'customer': customer, 'snapshot_date': self.day}, primary=True,
                              score=50 + i % 50, level='healthy', created_by=user,
                              factors={'synthetic': True}, facts={'synthetic': True})
            self.row('crm.RenewalPlan', {'customer': customer, 'contract': self.customer_contracts[i]}, primary=True,
                     owner=user, health_snapshot=health, opportunity=opportunity, task=sales_task,
                     renewal_date=self.day + timedelta(days=90), target_amount=Decimal('10000'))
            self.row('crm.DataExportAudit', {'request_id': self.code('EXPORT', i)}, primary=True,
                     user=user, resource='synthetic', purpose='合成审计样例，未导出真实数据', row_count=1, masked=True)
            campaign = self.row('crm.MarketingCampaign', {'name': self.code('CRM-CAMPAIGN', i)}, primary=True,
                                channel='email', content_template='合成营销内容', owner=user, created_by=user, status='draft')
            self.row('crm.ContactChannelPreference', {'contact': contact, 'reason': self.code('OPT-OUT', i)},
                     channel='email', status='opted_out', changed_by=user)
            self.row('crm.CampaignMember', {'campaign': campaign, 'customer': customer, 'contact': contact},
                     status='suppressed', suppression_reason='合成数据禁止发送')
            territory = self.row('crm.SalesTerritory', {'code': self.code('TERRITORY', i)}, primary=True,
                                 name=f'测试区域{i + 1}', owner=user)
            self.row('crm.SalesQuota', {'owner': user, 'period_start': self.day, 'period_end': self.day + timedelta(days=30)},
                     primary=True, territory=territory, target_amount=Decimal('10000'))
            partner = self.row('crm.PartnerAccount', {'name': self.code('PARTNER', i)}, primary=True,
                               partner_type='referral', owner=user, customer=customer)
            self.row('crm.PartnerReferral', {'partner': partner, 'customer': customer}, primary=True,
                     opportunity=opportunity, registered_by=user)
            journey = self.row('crm.MarketingJourney', {'name': self.code('JOURNEY', i)}, primary=True, owner=user, status='draft')
            self.row('crm.MarketingJourneyStep', {'journey': journey, 'step_no': 1}, action_type='wait', wait_days=7)
            self.row('crm.JourneyEnrollment', {'journey': journey, 'customer': customer}, primary=True,
                     contact=contact, status='suppressed')
            self.row('crm.ForecastSnapshot', {'opportunity': opportunity, 'snapshot_date': self.day}, primary=True,
                     owner=user, department=self.depts[i % 6], stage=stage, amount=Decimal('1000'), probability=stage.probability,
                     weighted_amount=Decimal('1000') * stage.probability / 100, model_version=model_version.version)
            self.row('crm.CRMAuditLog', {'request_id': self.code('CRM-AUDIT', i)}, primary=True, actor=user,
                     object_type='synthetic', object_id=str(opportunity.pk), action='synthetic',
                     before_data={'synthetic': True}, after_data={'synthetic': True})

    def oa(self):
        self.meetings, self.schedules = [], []
        room = self.row('oa.MeetingRoom', {'code': f'{PREFIX}-ROOM'}, name='测试会议室', location='测试园区一楼',
                        capacity=20, manager=self.admin)
        self.meeting_room = room
        flow = self.row('oa.ApprovalFlow', {'code': f'{PREFIX}-OA-FLOW'}, name='测试OA审核流程', creator=self.admin, is_active=False)
        step = self.row('oa.ApprovalStep', {'flow': flow, 'step_order': 1}, name='人工审核', approver_type='user')
        step.approvers.add(self.admin)
        self.row('oa.AttendanceRule', {'name': f'{PREFIX}-考勤规则'}, starts=time(9), ends=time(18))
        for i in range(self.count):
            user = self.users[i]
            starts = self.at + timedelta(days=i, hours=1)
            ends = starts + timedelta(hours=1)
            meeting = self.row('oa.MeetingRecord', {'title': self.code('MEETING', i)}, primary=True,
                               meeting_type=('regular', 'project', 'training', 'review', 'emergency', 'other')[i % 6],
                               meeting_date=starts, meeting_end_time=ends, room=room, location=room.location,
                               host=user, recorder=user, department=self.user_depts[i % 6], status='scheduled', content='合成会议记录')
            self.meetings.append(meeting)
            for label in ('MeetingRecordParticipant', 'MeetingRecordAttendee', 'MeetingRecordSharedUser'):
                self.row(f'oa.{label}', {'meetingrecord': meeting, 'user': user})
            msg = self.row('oa.OAMessage', {'title': self.code('OA-MESSAGE', i)}, primary=True,
                           content='合成站内消息', sender=user, receiver_type='user', is_draft=True)
            msg.receivers.add(self.admin)
            self.row('oa.OAMessageReadRecord', {'message': msg, 'user': self.admin}, is_read=False)
            request = self.row('oa.ApprovalRequest', {'title': self.code('OA-REQUEST', i)}, primary=True,
                               content='合成OA审核申请', applicant=user, department=self.user_depts[i % 6],
                               flow=flow, current_step=step, status='pending')
            self.row('oa.ApprovalRecord', {'request': request, 'step': step}, approver=self.admin,
                     result='returned', comment='合成退回记录')
            schedule = self.row('oa.Schedule', {'title': self.code('SCHEDULE', i)}, primary=True,
                                start_time=starts, end_time=ends, admin_id=user.pk, did=user.did,
                                labor_time=1, content='合成工作日程')
            self.schedules.append(schedule)
            attendance = self.row('oa.AttendanceDay', {'employee': user, 'work_date': self.day}, primary=True,
                                  department_id=user.did, starts_at=self.at, ends_at=self.at + timedelta(hours=9),
                                  rule_snapshot={'starts': '09:00', 'ends': '18:00'}, result={'synthetic': True})
            for kind, at in (('in', self.at), ('out', self.at + timedelta(hours=9))):
                self.row('oa.AttendancePunch', {'day': attendance, 'kind': kind}, recorded_at=at, device='synthetic')
            self.row('oa.AttendanceCorrection', {'day': attendance, 'kind': 'in'}, primary=True,
                     corrected_at=self.at, reason='合成补卡申请', approval=self.approval_list[i])
            self.row('oa.FieldVisit', {'employee': user, 'purpose': self.code('VISIT', i)}, primary=True,
                     department_id=user.did, customer=self.customers_list[i], contact=self.contacts[i],
                     opportunity=self.opportunities[i], order=self.orders[i], customer_name=self.customers_list[i].name,
                     address='测试客户园区', starts_at=starts, ends_at=ends)
            self.row('oa.VisitorAppointment', {'reference': uuid5(NAMESPACE_URL, self.code('VISITOR', i))}, primary=True,
                     host=user, created_by=user, department_id=user.did, visitor_name=f'测试访客{i + 1}',
                     phone=f'199300{i + 1:05d}', purpose='合成访问预约', starts_at=starts, ends_at=ends,
                     schedule=schedule, meeting=meeting, status='booked')
            self.row('oa.VisitorRestriction', {'visitor_name': self.code('RESTRICTED', i)}, primary=True,
                     phone=f'199400{i + 1:05d}', reason='合成访客限制样例', active=False, created_by=user)

    def personal(self):
        for i in range(self.count):
            user = self.users[i]
            self.row('personal.WorkRecord', {'title': self.code('WORK', i), 'user': user}, primary=True,
                     content='合成工作记录', work_date=self.day, start_time=time(9), end_time=time(12),
                     duration=3, progress=100, department=self.depts[i % 6])
            report = self.row('personal.WorkReport', {'title': self.code('REPORT', i), 'user': user}, primary=True,
                              report_type=('daily', 'weekly', 'monthly', 'project', 'special')[i % 5],
                              report_date=self.day, summary='合成工作总结', completed_work='完成测试工作',
                              next_work='继续验证', department=self.depts[i % 6], is_submitted=True, submitted_at=self.at)
            report.recipient_users.add(self.admin)
            self.row('personal.PersonalNote', {'title': self.code('NOTE', i), 'user': user}, primary=True,
                     content='合成笔记内容', category='work', is_private=True)
            done = i % 3 == 0
            self.row('personal.PersonalTask', {'title': self.code('PERSONAL-TASK', i), 'user': user}, primary=True,
                     description='合成个人任务', status='completed' if done else 'todo', progress=100 if done else 0,
                     due_date=self.at + timedelta(days=7), completed_at=self.at if done else None)
            self.row('personal.PersonalContact', {'name': self.code('PERSONAL-CONTACT', i), 'user': user}, primary=True,
                     company='测试合作企业', position='业务经理', mobile=f'199500{i + 1:05d}',
                     email=f'personal-{i + 1}@example.invalid')
            self.row('personal.MeetingMinutes', {'title': self.code('MINUTES', i), 'user': user}, primary=True,
                     meeting_date=self.at, recorder=user, content='合成会议纪要', decisions='继续测试验收', is_public=False)

    def messages(self):
        categories = []
        for kind in ('announcement', 'approval', 'task', 'system', 'comment'):
            categories.append(self.row('message.MessageCategory', {'code': f'{PREFIX}-{kind}'},
                                        name=f'测试{kind}', type=kind))
        for i in range(self.count):
            user, other = self.users[i], self.users[(i + 1) % len(self.users)]
            msg = self.row('message.Message', {'title': self.code('MESSAGE', i)}, primary=True,
                           category=categories[i % 5], user=user, sender=self.admin, content='合成站内通知',
                           is_broadcast=False, expire_time=self.at + timedelta(days=90))
            self.row('message.MessageUserRelation', {'message': msg, 'user': user}, is_read=False)
            self.row('message.NotificationPreference', {'user': user}, primary=True, enable_email=False,
                     enable_browser=True)
            conversation = self.row('message.Conversation', {'name': self.code('CONVERSATION', i)}, primary=True,
                                    conversation_type='group', owner=user, created_by=user, metadata={'synthetic': True})
            for member, role in ((user, 'owner'), (other, 'member')):
                self.row('message.ConversationMember', {'conversation': conversation, 'user': member}, role=role)
            cm = self.row('message.ConversationMessage', {'conversation': conversation, 'content': self.code('CHAT-MESSAGE', i)},
                          primary=True, sender=user, message_type='text', metadata={'synthetic': True})
            self.row('message.ConversationMessageReceipt', {'message': cm, 'user': other}, status='delivered')
            self.row('message.ConversationTaskLink', {'message': cm, 'task': self.project_tasks[i]}, created_by=user)
            if conversation.last_message_id is None:
                conversation.last_message = cm
                conversation.last_message_at = cm.created_at
                conversation.save(update_fields=['last_message', 'last_message_at'])

    def disk(self):
        for i in range(self.count):
            user = self.users[i]
            folder = self.row('disk.DiskFolder', {'name': self.code('FOLDER', i), 'owner': user},
                              primary=True, department=self.depts[i % 6], is_public=False)
            name = f'{self.code("FILE", i)}.txt'
            content = f'Synthetic DTCall test document {i + 1}\nNo customer data.\n'.encode()
            path = self.file(f'disk/{name}', content)
            file = self.row('disk.DiskFile', {'name': name, 'owner': user}, primary=True,
                            original_name=name, file_path=path, file_size=len(content), file_ext='.txt',
                            file_type='document', mime_type='text/plain', folder=folder, is_public=False)
            self.row('disk.DiskShare', {'share_code': self.code('SHARE', i)}, primary=True,
                     share_type='file', file=file, creator=user, permission_type='view', allow_download=False,
                     is_active=False, expire_time=self.at - timedelta(days=1))
            self.row('disk.DiskOperation', {'description': self.code('DISK-OP', i)}, primary=True,
                     user=user, operation_type='upload', file=file, folder=folder, ip_address='127.0.0.1')

    def ai(self):
        config = self.row('ai.AIModelConfig', {'name': f'{PREFIX}-禁用模型'}, api_base='https://example.invalid/v1',
                          api_key='', model_names=['synthetic'], is_active=False, is_default=False)
        for kind in dict(apps.get_model('ai.AIIntentRecognition')._meta.get_field('intent_type').choices):
            self.row('ai.AIIntentRecognition', {'intent_type': kind}, keywords=[kind], examples=['合成意图样例'], is_active=False)
        for kind in dict(apps.get_model('ai.AIEmotionAnalysis')._meta.get_field('emotion_type').choices):
            self.row('ai.AIEmotionAnalysis', {'emotion_type': kind}, keywords=[kind], description='合成情绪样例', is_active=False)
        self.row('ai.WorkflowNodeType', {'code': f'{PREFIX}-start'}, name='测试开始节点', category='basic',
                             config_schema={'type': 'object', 'properties': {}}, is_active=False)
        for i in range(self.count):
            user = self.users[i]
            workflow = self.row('ai.AIWorkflow', {'name': self.code('WORKFLOW', i)}, primary=True,
                                owner=user, created_by=user, status='draft', is_public=False, description='离线合成工作流')
            start = self.row('ai.WorkflowNode', {'workflow': workflow, 'name': '开始'}, node_type='start', config={'synthetic': True})
            end = self.row('ai.WorkflowNode', {'workflow': workflow, 'name': '结束'}, node_type='end', config={'synthetic': True}, position_x=300)
            self.row('ai.WorkflowConnection', {'workflow': workflow, 'source_node': start, 'target_node': end})
            execution = self.row('ai.AIWorkflowExecution', {'workflow': workflow, 'input_data': {'synthetic': True}},
                                 primary=True, status='cancelled', created_by=user, completed_at=self.at,
                                 error_message='合成取消样例，不执行真实AI')
            node_execution = self.row('ai.NodeExecution', {'workflow_execution': execution, 'node': start},
                                      status='skipped', started_at=self.at, completed_at=self.at, input_data={'synthetic': True})
            chat = self.row('ai.AIChat', {'session_id': self.code('AI-CHAT', i), 'user': user}, primary=True,
                            title=f'测试AI对话{i + 1}')
            self.row('ai.AIChatMessage', {'chat': chat, 'role': 'user', 'content': '请列出测试项目'},
                     runtime_payload={'synthetic': True})
            reply = self.row('ai.AIChatMessage', {'chat': chat, 'role': 'assistant', 'content': '这是合成回复，未调用AI模型。'},
                             runtime_payload={'synthetic': True})
            kb = self.row('ai.AIKnowledgeBase', {'name': self.code('KNOWLEDGE', i)}, primary=True,
                          creator=user, visibility='private', status='draft')
            item = self.row('ai.AIKnowledgeItem', {'knowledge_base': kb, 'title': self.code('KNOWLEDGE-ITEM', i)}, primary=True,
                            content='合成知识条目，用于离线全文检索验证。', creator=user, uploaded_by=user,
                            knowledge_type=('faq', 'product', 'policy', 'sales')[i % 4], status='draft', metadata={'synthetic': True})
            digest = hashlib.sha256(item.content.encode()).hexdigest()
            version = self.row('ai.AIKnowledgeDocumentVersion', {'knowledge_item': item, 'version': 1},
                               content_hash=digest, parser_name='synthetic', status='ready', indexed_at=self.at)
            self.row('ai.AIKnowledgeChunk', {'version': version, 'position': 0}, content=item.content,
                     content_hash=digest, token_count=20, source_metadata={'synthetic': True}, embedding=[], embedding_model='')
            self.row('ai.AIKnowledgeIndexJob', {'knowledge_item': item, 'version': version}, primary=True,
                     status='cancelled', cancel_requested=True, error_message='合成任务，禁止调用嵌入模型')
            self.row('ai.AISalesStrategy', {'name': self.code('STRATEGY', i)}, primary=True,
                     strategy_type='solution', config={'synthetic': True}, description='合成销售策略', is_active=False)
            self.row('ai.AIComplianceRule', {'content': self.code('COMPLIANCE', i)}, primary=True,
                     rule_type='sensitive_word', description='合成合规规则', is_active=False)
            self.row('ai.AIActionTrigger', {'name': self.code('TRIGGER', i)}, primary=True,
                     action_type='create_task', conditions={'synthetic': True}, config={'synthetic': True}, is_active=False)
            self.row('ai.AILog', {'user': user, 'content': {'synthetic_id': self.code('AI-LOG', i)}}, primary=True,
                     log_type='chat_interaction', ip_address='127.0.0.1')
            self.row('ai.AIIntentRecognitionLog', {'query_text': self.code('INTENT-LOG', i)}, primary=True,
                     user=user, recognized_intent='DATA_QUERY', confidence=0.9, action_taken='synthetic',
                     entities={'synthetic': True}, result='uncertain')
            self.row('ai.AIFeedback', {'task_id': self.code('FEEDBACK', i)}, primary=True,
                     task_type='chat_completion', user=user, rating=1 + i % 5, ai_output=reply.content, input_content='合成反馈输入')
            ab = self.row('ai.AIBatchTest', {'name': self.code('AB', i)}, primary=True,
                          created_by=user, status='draft', traffic_allocation={'A': 100})
            variant = self.row('ai.AIBatchTestVariant', {'ab_test': ab, 'name': 'A'},
                               model_config=config, config_params={'synthetic': True}, is_control=True)
            self.row('ai.AIBatchTestResult', {'ab_test': ab, 'variant': variant}, metrics={'synthetic': True}, test_count=1)
            self.row('ai.WorkflowVariable', {'workflow': workflow, 'name': 'input'}, data_type='string', default_value='test')
            self.row('ai.WorkflowDataAccessConfig', {'workflow': workflow, 'resource_name': 'synthetic'},
                     access_type='memory', resource_identifier='synthetic', operations=['read'], is_active=False)
            self.row('ai.AITask', {'task_params': {'synthetic_id': self.code('AI-TASK', i)}, 'user': user}, primary=True,
                     task_type='workflow_execution', status='cancelled', cancel_requested=True)
            self.row('ai.AIWorkflowAuditLog', {'resource_id': str(workflow.pk), 'operation_type': 'other'}, primary=True,
                     user=user, resource_type='workflow', details={'synthetic': True})
            self.row('ai.WorkflowTemplate', {'name': self.code('WF-TEMPLATE', i)}, primary=True,
                     category='other', workflow_data={'nodes': [], 'edges': [], 'synthetic': True}, created_by=user)
            self.row('ai.WorkflowSchedule', {'workflow': workflow, 'name': self.code('WF-SCHEDULE', i)}, primary=True,
                     frequency_type='once', status='paused', created_by=user)
            self.row('ai.WorkflowVersion', {'workflow': workflow, 'version_number': '1.0'}, workflow_data={'synthetic': True},
                     nodes=[{'id': str(start.pk), 'type': 'start'}, {'id': str(end.pk), 'type': 'end'}],
                     connections=[{'source': str(start.pk), 'target': str(end.pk)}], created_by=user)
            operation = self.row('ai.AIOperation', {'confirmation_token': self.code('AI-OP', i)}, primary=True,
                                 user=user, chat=chat, operation_type='query', resource_type='synthetic', status='cancelled',
                                 preview_payload={'synthetic': True}, requires_confirmation=True)
            self.row('ai.AIOperationChangeSet', {'operation': operation, 'sequence': 1},
                     app_label='project', model_name='Project', object_pk=str(self.project_list[i].pk),
                     change_type='update', before_snapshot={'synthetic': True}, after_snapshot={'synthetic': True},
                     changed_fields=[], is_rollback_supported=False)
            self.row('ai.AIOperationConfirmation', {'operation': operation}, token=self.code('AI-CONFIRM', i),
                     expires_at=self.at - timedelta(days=1), is_used=True)
            self.row('ai.AIOperationRollback', {'operation': operation}, primary=True, requested_by=user,
                     status='failed', error_message='合成回滚记录：未实际执行变更')
            self.row('ai.WorkflowInteraction', {'workflow_execution': execution, 'title': self.code('INTERACTION', i)},
                     primary=True, node_execution=node_execution, interaction_type='confirmation', status='cancelled', requester=user)
            self.row('ai.WorkflowInteractionTemplate', {'name': self.code('INTERACTION-TPL', i)}, primary=True,
                     interaction_type='confirmation', input_schema={'type': 'object'}, default_title='测试确认', is_active=False)
            self.row('ai.NodeInputForm', {'node': start, 'field_name': 'input'}, field_label='测试输入', field_type='text')
            self.row('ai.WorkflowCheckpoint', {'workflow_execution': execution, 'name': '合成检查点'},
                     checkpoint_type='manual', context_data={'synthetic': True}, node_states={str(start.pk): 'skipped'})

    def spider(self):
        records = {
            'EnterpriseShareholder': {'name': '测试股东', 'ownership_ratio': Decimal('50')},
            'EnterpriseKeyPerson': {'name': '测试负责人', 'position': '经理'},
            'EnterpriseTender': {'project_name': '合成招投标项目', 'amount': Decimal('10000')},
            'EnterpriseJobPosting': {'title': '测试岗位', 'salary': '10000', 'status': '测试发布'},
            'EnterpriseNews': {'title': '合成企业新闻', 'sentiment': 'neutral'},
            'EnterpriseIPAsset': {'asset_type': 'synthetic', 'name': '合成知识产权'},
            'EnterpriseFinancing': {'round': 'A', 'amount': '100万元', 'investor_name': '合成投资单位'},
            'EnterpriseCertificate': {'name': '合成企业资质', 'status': '测试样例'},
            'EnterpriseDigitalProduct': {'product_type': 'software', 'name': '合成软件产品'},
            'EnterpriseSoftwareCopyright': {'name': '合成软件著作权', 'version': '1.0'},
            'EnterprisePatent': {'name': '合成专利', 'patent_type': '测试'},
            'EnterpriseTrademark': {'name': '合成商标', 'international_class': '9'},
            'EnterpriseAppStoreListing': {'name': '合成App', 'platform': 'android'},
            'EnterpriseRelationship': {'name': '合成关联企业', 'relationship_type': 'affiliate'},
            'EnterpriseAnnualReport': {'report_year': self.day.year - 1, 'revenue': '100万元'},
            'EnterpriseLegalRisk': {'risk_type': 'synthetic', 'title': '合成风险样例，非真实案件'},
            'EnterpriseWebAsset': {'name': '合成域名资产', 'asset_type': 'domain', 'domain': 'example.invalid'},
            'EnterprisePublicChannel': {'name': '合成公开渠道', 'channel_type': 'synthetic'},
            'EnterprisePublicRecord': {'title': '合成公开记录', 'category': 'other'},
        }
        for i in range(self.count):
            customer, user = self.customers_list[i], self.users[i]
            self.row('spider.Company', {'name': self.code('COMPANY', i)}, primary=True,
                     legal_person='测试法人', registered_capital='100万元', establishment_date=date(2010, 1, 1),
                     registration_status='合成样例', business_scope='合成企业资料，不代表真实工商数据', address='测试园区')
            task = self.row('spider.AcquisitionTask', {'name': self.code('ACQUISITION', i)}, primary=True,
                            target_description='合成采集场景，禁止真实抓取', target_count=1,
                            target_spec={'synthetic': True}, created_by=user, status='cancelled')
            run = self.row('spider.AcquisitionRun', {'task': task, 'attempt': 1}, primary=True,
                           status='cancelled', started_at=self.at, finished_at=self.at, stats={'synthetic': True})
            step = self.row('spider.AcquisitionStep', {'run': run, 'source_key': 'synthetic'}, status='skipped')
            url = f'https://example.invalid/companies/{i + 1}'
            text = f'合成企业资料{i + 1}'
            document = self.row('spider.SourceDocument', {'source_key': 'synthetic', 'source_record_key': self.code('SOURCE-DOC', i)},
                                primary=True, step=step, source_url=url, observed_at=self.at,
                                content_hash=hashlib.sha256(text.encode()).hexdigest(), content_text=text,
                                status='extracted', metadata={'synthetic': True})
            profile = self.row('spider.EnterpriseProfile', {'customer': customer}, primary=True,
                               name=customer.name, legal_person='测试法人', website=url,
                               completeness=Decimal('0.80'), confidence=Decimal('0.90'),
                               marketing_eligible=False, source_urls=[url], extended_fields={'synthetic': True})
            self.row('spider.FieldEvidence', {'profile': profile, 'document': document, 'field_name': 'name', 'field_value': profile.name},
                     evidence_snippet=text, observed_at=self.at, confidence=Decimal('0.9'))
            self.row('spider.EnterpriseContact', {'profile': profile, 'source_document': document, 'source_record_key': 'contact'},
                     primary=True, source_url=url, observed_at=self.at, name=f'测试公开联系人{i + 1}',
                     email=f'public-{i + 1}@example.invalid', public_purpose='合成公开业务联系方式样例',
                     verification_status='unverified', confidence=Decimal('0.9'))
            for model, values in records.items():
                self.row(f'spider.{model}', {'profile': profile, 'source_document': document, 'source_record_key': model},
                         primary=True, source_url=url, observed_at=self.at, **values)
            filing = self.row('spider.EnterpriseFiling', {'profile': profile, 'source_document': document, 'source_record_key': 'filing'},
                              primary=True, source_url=url, observed_at=self.at, domain=f'company-{i + 1}.example.invalid',
                              website_name=profile.name, filing_number=self.code('FILING', i), status='合成样例')
            self.row('spider.EnterpriseFilingExtraField', {'filing': filing, 'name': '测试说明'}, value='合成字段')
            self.row('spider.EnterpriseWebsiteResolution', {'profile': profile, 'source_document': document, 'source_record_key': 'dns'},
                     primary=True, source_url=url, observed_at=self.at, domain=f'company-{i + 1}.example.invalid',
                     ip_address='192.0.2.1', ip_version='ipv4', operator='合成运营商', extra_fields={'synthetic': True})

    def recruitment(self):
        for order, (stage, name) in enumerate(apps.get_model('hrbp.CandidatePipeline').STAGE_CHOICES):
            self.row('hrbp.RecruitmentConfig', {'stage': stage}, stage_name=name, exec_mode='manual', sort_order=order)
        for i in range(self.count):
            user = self.users[i]
            position = self.row('hrbp.JobPosition', {'title': self.code('JOB', i)}, primary=True,
                                department=self.depts[i % 6], location='测试园区', salary_min=Decimal('8000'),
                                salary_max=Decimal('16000'), description='合成招聘岗位', requirements='相关专业',
                                responsibilities='参与测试工作', publisher=user, status='draft')
            resume_path = self.file(f'resumes/{i + 1:04d}.pdf', self.resume_pdf(i))
            resume = self.row('hrbp.ResumeSubmission', {'file_path': resume_path}, primary=True,
                              position=position, candidate_name=f'测试候选人{i + 1}', candidate_email=f'candidate-{i + 1}@example.invalid',
                              candidate_phone=f'199600{i + 1:05d}', file_type='pdf', file_name=f'test-resume-{i + 1}.pdf',
                              file_size=len(self.resume_pdf(i)), submitter=user, status='completed', analyzed_at=self.at)
            report = self.row('hrbp.ResumeAnalysisReport', {'resume': resume}, primary=True,
                              match_score=Decimal(60 + i % 40), match_level='good', extracted_name=resume.candidate_name,
                              extracted_email=resume.candidate_email, extracted_phone=resume.candidate_phone,
                              strength_analysis='合成分析：技能匹配', weakness_analysis='合成分析：需进一步面试',
                              skill_match_detail='合成技能匹配', experience_match_detail='合成经验匹配',
                              education_match_detail='合成学历匹配', comprehensive_evaluation='离线合成分析，不代表实际AI推断',
                              recommendation='人工复核')
            self.row('hrbp.InterviewInvitation', {'resume_report': report, 'message_content': self.code('INVITE', i)},
                     primary=True, notification_type='email', interview_type='offline', interview_location='测试会议室',
                     interview_time=self.at + timedelta(days=7), sender=user, status='failed', error_message='合成样例，不实际发送')
            pipeline = self.row('hrbp.CandidatePipeline', {'resume_submission': resume}, primary=True,
                                position=position, current_stage='hr_review', stage_result='pending', is_active=False)
            self.row('hrbp.PipelineStageLog', {'pipeline': pipeline, 'detail': self.code('STAGE-LOG', i)},
                     stage='hr_review', action='enter', operator=user, metadata={'synthetic': True})
            exam = self.row('hrbp.OnlineExam', {'title': self.code('EXAM', i)}, primary=True,
                            exam_type='technical', difficulty='easy', duration_minutes=15,
                            total_score=Decimal('100'), passing_score=Decimal('60'), creator=user, is_active=False)
            group = self.row('hrbp.QuestionBankGroup', {'name': self.code('QUESTION-GROUP', i)}, primary=True,
                             position=position, creator=user, difficulty='easy', tags=['synthetic'])
            question = self.row('hrbp.ExamQuestion', {'exam': exam, 'sort_order': 1}, primary=True,
                                question_type='single', content='测试环境应该使用哪种数据？',
                                options={'A': '合成数据', 'B': '真实客户资料'}, correct_answer='A', score=Decimal('100'), bank_group=group)
            candidate_exam = self.row('hrbp.CandidateExam', {'pipeline': pipeline, 'exam': exam}, primary=True,
                                      status='assigned', total_questions=1)
            self.row('hrbp.CandidateExamAnswer', {'candidate_exam': candidate_exam, 'question': question},
                     answer='A', is_correct=True, ai_comment='合成答题样例')
            self.row('hrbp.OnboardingRecord', {'pipeline': pipeline}, primary=True,
                     status='cancelled', expected_date=self.day + timedelta(days=30), handler=user, remarks='合成入职流程样例')
            self.row('hrbp.RecruitmentNotification', {'pipeline': pipeline, 'title': self.code('HR-NOTIFY', i)}, primary=True,
                     notify_type='email', scene='custom', recipient=resume.candidate_name, contact_info=resume.candidate_email,
                     content='合成通知，不会发送', status='failed', error_message='合成样例，禁止真实发送', sender=user)
            rule = self.row('hrbp.ExamAutoGenerationRule', {'name': self.code('EXAM-RULE', i)}, primary=True,
                            total_questions=1, total_score=Decimal('100'), difficulty_distribution={'easy': 100},
                            question_type_distribution={'single': 1}, position_filter=position, creator=user, status='draft')
            rule.bank_groups.add(group)

    @staticmethod
    def resume_pdf(index):
        # A valid one-page PDF with a cross-reference table; no PDF dependency needed.
        stream = f'BT /F1 12 Tf 50 750 Td (Synthetic candidate {index + 1}) Tj ET'.encode('ascii')
        objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
                   b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
                   b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
                   b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
        data, offsets = b'%PDF-1.4\n', [0]
        for number, obj in enumerate(objects, 1):
            offsets.append(len(data))
            data += f'{number} 0 obj\n'.encode() + obj + b'\nendobj\n'
        xref = len(data)
        data += b'xref\n0 6\n0000000000 65535 f \n'
        data += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
        return data + f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()

    def payroll(self):
        period = self.row('payroll.PayrollPeriod', {'year': self.day.year, 'month': self.day.month},
                          name=f'{PREFIX}-{self.day:%Y-%m}', status='open', auto_generate=False)
        for i, user in enumerate(self.users):
            salary = Decimal(8000 + i * 100)
            self.row('payroll.Payslip', {'period': period, 'employee': user}, primary=True,
                     department_id=user.did, position_name=user.position_name, base_salary=salary,
                     gross_salary=salary, social_security=Decimal('800'), housing_fund=Decimal('800'),
                     net_salary=salary - Decimal('1600'), source_snapshot={'synthetic': True}, status='draft')

    def supply_chain(self):
        rule = self.row('supply_chain.PRReviewRule', {'code': f'{PREFIX}-PR-RULE'}, name='测试PR人工复核规则',
                        condition_json={'synthetic': True}, recommended_action='manual_review', is_active=False)
        for i in range(self.count):
            user, product, supplier, item = self.users[i], self.products[i], self.suppliers[i], self.items[i]
            plan = self.row('supply_chain.DemandForecastPlan', {'code': self.code('FORECAST', i)}, primary=True,
                            name=f'测试需求预测{i + 1}', product=product, period_start=self.day,
                            period_end=self.day + timedelta(days=30), status='generated', created_by=user,
                            source_type='synthetic', source_snapshot={'synthetic': True})
            self.row('supply_chain.DemandForecastSnapshot', {'forecast_plan': plan},
                     product=product, shipped_quantity=Decimal('100'), inventory_quantity=Decimal('90'))
            result = self.row('supply_chain.DemandForecastResult', {'forecast_plan': plan}, primary=True,
                              predicted_quantity=Decimal('150'), safety_stock=Decimal('20'), recommended_quantity=Decimal('80'),
                              confidence=Decimal('85'), risk_level='medium', summary='合成预测结果，未调用真实AI')
            self.row('supply_chain.MaterialPreparationReview', {'code': self.code('PREPARE', i)}, primary=True,
                     forecast_result=result, status='pending', reviewer=user, comment='合成备料评审')
            issue = self.row('supply_chain.OutsourceIssueOrder', {'code': self.code('OUTSOURCE', i)}, primary=True,
                             product=product, supplier=supplier, production_plan=self.plans[i], quantity=Decimal('100'),
                             status='draft', created_by=user)
            self.row('supply_chain.OutsourceIssueItem', {'issue_order': issue, 'material_code': item.code},
                     bom_item=self.bom_items[i], inventory_item=item, material_name=item.name,
                     required_quantity=Decimal('100'), available_quantity=Decimal('90'), status='shortage')
            self.row('supply_chain.OutsourceIssueStatusLog', {'issue_order': issue, 'to_status': 'draft'},
                     message='合成创建记录', operator=user)
            pr = self.row('supply_chain.PRReviewTask', {'code': self.code('PR', i)}, primary=True,
                          title=f'测试PR评审{i + 1}', source_type='synthetic', status='manual_review',
                          recommended_action='manual_review', created_by=user)
            self.row('supply_chain.PRReviewEvidence', {'review_task': pr, 'label': '合成证据'}, rule=rule, value='需人工复核')
            price = self.row('supply_chain.PriceReviewOrder', {'code': self.code('PRICE', i)}, primary=True,
                             purchase_order=self.purchase_orders[i], inventory_item=item, supplier=supplier,
                             quoted_price=Decimal('80'), status='draft', created_by=user)
            path = self.file(f'prices/{i + 1:04d}.txt', b'Synthetic quote: materials 60 + labor 20 = 80\n')
            self.row('supply_chain.PriceReviewDocument', {'review_order': price, 'file_name': f'test-price-{i + 1}.txt'},
                     file_path=path, raw_text='合成报价: 材料60、人工20', parsed_payload={'synthetic': True})
            for kind, amount in (('material', '60'), ('labor', '20')):
                self.row('supply_chain.PriceReviewComponent', {'review_order': price, 'component_type': kind},
                         component_name=kind, amount=Decimal(amount), reference_amount=Decimal(amount))
            self.row('supply_chain.PriceReviewConclusion', {'review_order': price}, primary=True,
                     result='manual_review', risk_level='low', summary='合成价格结论，未审批', reviewer=user)
            sample = self.row('supply_chain.SampleRequest', {'code': self.code('SAMPLE', i)}, primary=True,
                              material_name=item.name, supplier=supplier, engineer=user, requested_by=user,
                              required_date=self.day + timedelta(days=7), quantity=Decimal('5'), status='received')
            self.row('supply_chain.SampleReceipt', {'sample_request': sample}, primary=True,
                     received_quantity=Decimal('5'), received_at=self.at, location='测试样品区', receiver=user)
            self.row('supply_chain.SamplePickupRecord', {'sample_request': sample}, primary=True,
                     picked_by=user, note='合成待领样记录')
            self.row('supply_chain.SupplyChainEventLog', {'title': self.code('SC-EVENT', i)}, primary=True,
                     event_type='synthetic', object_type='sample', object_id=sample.pk, payload={'synthetic': True}, operator=user)
            self.row('supply_chain.SupplyChainAIInsight', {'scope': 'synthetic', 'object_type': 'forecast', 'object_id': plan.pk},
                     primary=True, status='success', content='合成分析样例，未调用AI', result_payload={'synthetic': True}, generated_by=user)

    def marketing(self):
        for i in range(self.count):
            user, customer, contact = self.users[i], self.customers_list[i], self.contacts[i]
            campaign = self.row('marketing.MarketingCampaign', {'name': self.code('MKT', i)}, primary=True,
                                objective='合成活动，绝不提交外部发送', owner=user, created_by=user,
                                status='draft', target_definition={'synthetic': True}, policy={'test_data': True})
            step = self.row('marketing.MarketingJourneyStep', {'campaign': campaign, 'key': 'synthetic'},
                            position=1, channel='email', template_subject='测试主题', template_body='合成测试内容', is_active=False)
            snapshot = self.row('marketing.AudienceSnapshot', {'campaign': campaign, 'version': 1}, primary=True,
                                selection_criteria={'synthetic': True})
            member = self.row('marketing.AudienceMember', {'snapshot': snapshot, 'channel': 'email', 'destination': contact.email},
                              primary=True, customer=customer, contact=contact, qualification_evidence={'synthetic': True})
            if snapshot.status == 'building':
                snapshot.freeze(actor=user)
            task = self.row('marketing.OutreachTask', {'idempotency_key': self.code('OUTREACH', i)}, primary=True,
                            campaign=campaign, audience_member=member, journey_step=step, status='suppressed',
                            last_error='合成样例，禁止真实触达', outcome_source='manual', audited_by=user,
                            audit_reference='synthetic-test-data')
            self.row('marketing.DeliveryAttempt', {'outreach_task': task, 'attempt_number': 1}, primary=True,
                     status='failed', outcome_source='manual', audited_by=user, audit_reference='synthetic-test-data',
                     error_code='SYNTHETIC', error_message='合成失败样例，未发起网络请求', request_summary={'synthetic': True})
            digest = hashlib.sha256(contact.email.lower().encode()).hexdigest()
            self.row('marketing.SuppressionEntry', {'identifier_type': 'email', 'identifier_hash': digest, 'scope_key': 'global'},
                     primary=True, masked_identifier=f'te***@example.invalid', scope='global', reason='manual', created_by=user)
            self.row('marketing.ConversationThread', {'external_key': self.code('THREAD', i)}, primary=True,
                     campaign=campaign, audience_member=member, customer=customer, contact=contact,
                     channel='email', status='closed', reply_class='unknown', next_action='合成样例禁止触达')

    def system(self):
        category = self.row('system.AssetCategory', {'code': f'{PREFIX}-ASSET-CAT'}, name='测试资产分类')
        brand = self.row('system.AssetBrand', {'code': f'{PREFIX}-BRAND'}, name='测试品牌')
        doc_category = self.row('system.DocumentCategory', {'code': f'{PREFIX}-DOC-CAT'}, name='测试公文分类')
        seal = self.row('system.Seal', {'name': f'{PREFIX}-SEAL'}, seal_type='other', keeper=self.admin, is_active=False)
        for i in range(self.count):
            user, dept = self.users[i], self.depts[i % 6]
            path = self.file(f'attachments/{i + 1:04d}.txt', b'Synthetic system attachment\n')
            self.row('system.SystemAttachment', {'name': self.code('ATTACHMENT', i)}, primary=True,
                     original_name=f'test-{i + 1}.txt', file_path=path,
                     file_size=len(b'Synthetic system attachment\n'), file_type='txt', module='test-data', uploader=user)
            self.row('system.SystemTask', {'name': self.code('SYSTEM-TASK', i)}, primary=True,
                     command='python -c "pass"', cron_expression='0 0 1 1 *', status='inactive', creator=user)
            asset = self.row('system.Asset', {'asset_number': self.code('ASSET', i)}, primary=True,
                             name=f'测试资产{i + 1}', category=category, brand=brand, purchase_date=self.day,
                             purchase_price=Decimal('12000'), responsible_person=user, department=dept)
            self.row('finance.FixedAsset', {'asset': asset}, primary=True,
                     salvage_value=Decimal('0'), depreciation_months=60, status='active')
            self.row('system.AssetRepair', {'asset': asset, 'fault_description': self.code('REPAIR', i)}, primary=True,
                     reporter=user, status='pending', repair_cost=Decimal('100'))
            vehicle = self.row('system.Vehicle', {'license_plate': f'测A{i + 1:05d}'}, primary=True,
                               brand='测试品牌', model='测试车型', color='白色', engine_number=self.code('ENGINE', i),
                               frame_number=self.code('FRAME', i), purchase_date=self.day, purchase_price=Decimal('100000'), driver=user)
            self.row('system.VehicleMaintenance', {'vehicle': vehicle, 'description': self.code('MAINTENANCE', i)}, primary=True,
                     maintenance_type='maintain', maintenance_date=self.day, mileage=1000,
                     cost=Decimal('200'), service_provider='合成维修单位', operator=user)
            self.row('system.VehicleFee', {'vehicle': vehicle, 'description': self.code('VEHICLE-FEE', i)}, primary=True,
                     fee_type='parking', amount=Decimal('50'), fee_date=self.day, operator=user)
            self.row('system.VehicleOil', {'vehicle': vehicle, 'gas_station': self.code('OIL', i)}, primary=True,
                     oil_amount=Decimal('20'), oil_cost=Decimal('160'), mileage=1000, oil_date=self.day, operator=user)
            notice = self.row('system.Notice', {'title': self.code('NOTICE', i)}, primary=True,
                              content='合成通知公告', author=user, is_published=False)
            self.row('system.NoticeRead', {'notice': notice, 'user': user})
            self.row('system.NoticeTargetDepartment', {'notice': notice, 'department': dept})
            self.row('system.NoticeTargetUser', {'notice': notice, 'user': user})
            self.row('system.SealApplication', {'document_title': self.code('SEAL-APPLY', i)}, primary=True,
                     seal=seal, applicant=user, purpose='合成用章申请', use_date=self.day, status='pending')
            doc = self.row('system.Document', {'document_number': self.code('DOCUMENT', i)}, primary=True,
                           title=f'测试公文{i + 1}', category=doc_category, content='合成公文内容',
                           author=user, department=dept, status='draft')
            self.row('system.DocumentReview', {'document': doc, 'review_order': 1}, reviewer=self.admin, result='pending')
            self.row('system.DocumentRead', {'document': doc, 'user': user})
            self.row('system.DocumentTargetDepartment', {'document': doc, 'department': dept})
            self.row('system.DocumentTargetUser', {'document': doc, 'user': user})
            self.row('system.MeetingReservation', {'title': self.code('RESERVATION', i)}, primary=True,
                     meeting_room=self.meeting_room, organizer=user, start_time=self.at + timedelta(days=i, hours=1),
                     end_time=self.at + timedelta(days=i, hours=2), status='pending')

    def configuration(self):
        from django.contrib.auth.models import Permission
        from apps.customer.crm.customer_merge import merge_customers
        from struct import pack

        permission = Permission.objects.filter(codename='view_project', content_type__app_label='project').first()
        if permission is None:
            raise CommandError('缺少 project.view_project 权限，请先执行 migrate 初始化权限。')
        for i in range(self.count):
            user = self.users[i]
            policy = self.row('system.BackupPolicy', {'name': self.code('BACKUP-POLICY', i)}, primary=True,
                              interval='daily', is_active=False, creator=user, description='禁用合成备份策略')
            path = self.file(f'backup-samples/{i + 1:04d}.txt', b'Synthetic failed-backup sample; not a restorable backup.\n')
            self.row('system.SystemBackup', {'name': self.code('BACKUP', i)}, primary=True,
                     backup_type='full', file_path=path, policy=policy, status='failed', verification_status='failed',
                     error_message='合成失败样例，不是可恢复的数据库备份', creator=user)
            self.row('system.StorageConfiguration', {'name': self.code('STORAGE', i)}, primary=True,
                     storage_type='local', local_path=f'test-data/{PREFIX}/', status='inactive',
                     is_default=False, creator=user, description='禁用测试配置')
            self.row('system.ServiceConfiguration', {'name': self.code('SERVICE-CONFIG', i)}, primary=True,
                     category='sms', provider='synthetic', base_url='https://example.invalid',
                     is_enabled=False, status='inactive', creator=user)
            module = self.row('user.SystemModule', {'code': self.code('MODULE', i)}, primary=True,
                              name=f'测试模块{i + 1}', description='禁用合成模块', is_active=False)
            menu = self.row('user.Menu', {'title': self.code('MENU', i), 'module': module},
                            primary=True, src='', status=0)
            self.row('user.UserMenuPreference', {'user': user, 'menu': menu},
                     primary=True, use_count=1, is_pinned=False)
            self.row('user.SystemConfiguration', {'key': self.code('CONFIG', i)}, primary=True,
                     value='synthetic', description='独立测试键，不用于运行配置', is_active=False)
            group = self.row('auth.Group', {'name': self.code('GROUP', i)})
            group.permissions.add(permission)
            user.user_permissions.add(permission)
            user.groups.add(group)
            self.row('user.GroupExtension', {'group': group}, primary=True,
                     description='只读测试项目权限，仅关联测试员工', status=True)
            self.row('user.DepartmentGroup', {'department': self.depts[i % len(self.depts)], 'group': group},
                     primary=True, is_default=False)
            self.row('spider.SourceCircuitState', {'source_key': self.code('CIRCUIT', i)}, primary=True,
                     state='closed', failures=0, last_error='独立合成来源，无运行采集器')
            self.row('spider.EnterpriseIdentityLock', {'identity_hash': hashlib.sha256(self.code('LOCK', i).encode()).hexdigest()},
                     primary=True, identity_key=self.code('SYNTHETIC-IDENTITY', i))
            self.row('supply_chain.SupplyChainSequence', {'prefix': f'DEMO{i + 1:012d}', 'business_date': self.day},
                     primary=True, current_value=1)
            self.row('oa.Approval', {'content': self.code('LEGACY-APPROVAL', i)}, primary=True,
                     action_id=self.orders[i].pk, check_table='test-data', check_uid=user.pk, check_status=0)
            self.row('inventory.InventoryAccountingProfile', {'inventory_account': self.test_asset_account,
                                                               'cost_variance_account': self.test_income_account,
                                                               'purchase_clearing_account': self.test_asset_account,
                                                               'cost_of_sales_account': self.test_income_account},
                     is_active=False)
            workflow = apps.get_model('ai.AIWorkflow').objects.get(name=self.code('WORKFLOW', i))
            self.row('ai.WorkflowPermission', {'workflow_id': workflow.pk, 'user_id': user.pk}, primary=True,
                     role='viewer', granted_by=user, is_active=True)
            self.row('ai.WorkflowWebhook', {'workflow': workflow, 'name': self.code('WEBHOOK', i)}, primary=True,
                     trigger_type='workflow_completed', webhook_url='https://example.invalid/webhook',
                     is_active=False, status='inactive', created_by=user)
            knowledge = apps.get_model('ai.AIKnowledgeItem').objects.get(title=self.code('KNOWLEDGE-ITEM', i))
            self.row('ai.AIKnowledgeVector', {'knowledge_item': knowledge}, primary=True,
                     vector=pack('3f', 1.0, 0.0, 0.0), dimension=3)
            credential = self.row('marketing.ChannelCredential', {'name': self.code('CREDENTIAL', i)}, primary=True,
                                  channel='email', provider='synthetic', status='disabled', encrypted_payload='',
                                  masked_summary={'synthetic': True, 'not_configured': True}, created_by=user)
            self.row('marketing.ChannelWebhookEvent', {'credential': credential, 'provider_event_id': self.code('CALLBACK', i)},
                     primary=True, event_type='failed', status='rejected', signature_verified=False,
                     payload={'synthetic': True}, error='合成拒绝验签样例，未接收真实回调')
            self.row('crm.CustomerPortalAccess', {'token_digest': hashlib.sha256(self.code('REVOKED-PORTAL', i).encode()).hexdigest()},
                     primary=True, contact=self.contacts[i], scopes=['view'], expires_at=self.at - timedelta(days=1),
                     status='revoked', issued_by=user)
            duplicate = self.row('customer.Customer', {'name': self.code('MERGED-CUSTOMER', i)},
                                 admin_id=user.pk, belong_uid=user.pk, belong_did=user.did, content='仅供真实合并流程的合成重复客户')
            merge_record = merge_customers(primary_customer=self.customers_list[i], merged_customer=duplicate, actor=user)
            self.ids['crm.CustomerMergeRecord'].add(merge_record.pk)
            self.primary.add('crm.CustomerMergeRecord')

    def relationships(self):
        for i in range(self.count):
            user = self.users[i]
            payslip = apps.get_model('payroll.Payslip').objects.get(employee=user, period__year=self.day.year,
                                                                  period__month=self.day.month)
            payslip.linked_approvals.add(self.approval_list[i])
            oa_message = apps.get_model('oa.OAMessage').objects.get(title=self.code('OA-MESSAGE', i))
            oa_message.receiver_departments.add(self.user_depts[i % len(self.user_depts)])
            self.project_list[i].steps.get(name='测试实施阶段').members.add(user)
            self.project_tasks[i].participants.add(user)
            folder = apps.get_model('disk.DiskFolder').objects.get(name=self.code('FOLDER', i), owner=user)
            folder.shared_users.add(user)
            folder.shared_departments.add(self.depts[i % len(self.depts)])
            file = apps.get_model('disk.DiskFile').objects.get(name=f'{self.code("FILE", i)}.txt', owner=user)
            file.shared_users.add(user)
            file.shared_departments.add(self.depts[i % len(self.depts)])
            visit = apps.get_model('oa.FieldVisit').objects.get(employee=user, purpose=self.code('VISIT', i))
            visit.attachments.add(file)
            reservation = apps.get_model('system.MeetingReservation').objects.get(title=self.code('RESERVATION', i))
            reservation.attendees.add(user)
            report = apps.get_model('personal.WorkReport').objects.get(title=self.code('REPORT', i), user=user)
            report.cc_users.add(user)
            kb = apps.get_model('ai.AIKnowledgeBase').objects.get(name=self.code('KNOWLEDGE', i))
            kb.members.add(user)
            pr = apps.get_model('supply_chain.PRReviewTask').objects.get(code=self.code('PR', i))
            pr.matched_rules.add(apps.get_model('supply_chain.PRReviewRule').objects.get(code=f'{PREFIX}-PR-RULE'))
        flow = apps.get_model('oa.ApprovalFlow').objects.get(code=f'{PREFIX}-OA-FLOW')
        flow.departments.add(*self.user_depts)

    def configuration_samples(self):
        """Explicit configuration records, kept inactive when they could execute work."""
        for i in range(self.count):
            user = self.users[i]
            dept = self.row('department.Department', {'name': self.code('DEPT', i)}, status=1)
            user_dept = self.row('user.Department', {'title': self.code('USER-DEPT', i)}, status=1)
            self.row('user.Position', {'title': self.code('POSITION', i)}, did=dept.pk, status=1)
            self.row('work.WorkCate', {'title': self.code('WORK-CAT', i), 'pid': 0}, status=1)
            for label, kind in (
                ('contract.ContractCategory', 'CT-CAT'), ('contract.ProductCategory', 'PC-CAT'),
                ('contract.ServiceCategory', 'SC-CAT'), ('contract.PurchaseCategory', 'PUR-CAT'),
                ('project.ProjectCategory', 'PROJ-CAT'), ('project.ProjectStage', 'PROJ-STAGE'),
                ('project.WorkType', 'WORK-TYPE'), ('system.AssetBrand', 'BRAND-CFG'),
                ('system.AssetCategory', 'ASSET-CFG'), ('system.DocumentCategory', 'DOC-CFG'),
            ):
                self.row(label, {'code': f'DEMO-{kind}-{i + 1:04d}'}, name=f'合成分类{i + 1}')
            self.row('contract.ContractCate', {'title': self.code('CT-CATE', i)}, status=1)
            self.row('contract.ProductCate', {'title': self.code('PRODUCT-CATE', i)}, status=1)
            self.row('customer.CustomerGrade', {'title': self.code('GRADE', i)}, status=1)
            self.row('customer.CustomerSource', {'title': self.code('CUST-SOURCE', i)}, status=1)
            self.row('customer.CustomerIntent', {'name': self.code('CUST-INTENT', i)}, status=1)
            for label, kind in (('customer.CustomerField', 'CF'), ('customer.FollowField', 'FF'), ('customer.OrderField', 'OF')):
                self.row(label, {'field_name': f'dtcall_demo_{kind.lower()}_{i + 1:05d}'},
                         name=f'合成字段{i + 1}', field_type='text')
            account = self.row('finance.ChartOfAccount', {'code': self.code('ACCOUNT', i)}, name=f'测试科目{i + 1}',
                               account_type='asset', balance_direction='debit')
            self.row('finance.FinanceAccount', {'name': self.code('FIN-ACCOUNT', i)}, account_type='cash', status='disabled')
            self.row('inventory.InventoryAccountingProfile', {'inventory_account': account}, is_active=False)
            warehouse = self.row('inventory.Warehouse', {'code': self.code('WH-CFG', i)}, name=f'测试附属仓{i + 1}', status=1)
            self.row('inventory.WarehouseLocation', {'warehouse': warehouse, 'code': self.code('LOC-CFG', i)},
                     name='测试库区', location_type='area')
            self.row('inventory.InventoryCategory', {'code': self.code('IC-CFG', i)}, name=f'测试库存分类{i + 1}', category_type='material')
            self.row('inventory.WarehouseFeeRule', {'warehouse': warehouse, 'fee_type': 'storage', 'effective_from': self.day},
                     unit_price=Decimal('1'), is_active=False)
            self.row('oa.MeetingRoom', {'code': self.code('ROOM-CFG', i)}, name=f'测试附属会议室{i + 1}', location='测试园区')
            self.row('oa.AttendanceRule', {'name': self.code('RULE-CFG', i)}, starts=time(9), ends=time(18))
            flow = self.row('oa.ApprovalFlow', {'code': self.code('OA-FLOW-CFG', i)}, name=f'测试审核流程{i + 1}',
                            creator=user, is_active=False)
            step = self.row('oa.ApprovalStep', {'flow': flow, 'step_order': 1}, name='测试审核节点', approver_type='user')
            step.approvers.add(user)
            flow.departments.add(user_dept)
            atype = self.row('approval.ApprovalType', {'code': self.code('AT-CFG', i)}, name=f'测试审批类型{i + 1}', is_active=False)
            aflow = self.row('approval.ApprovalFlow', {'code': self.code('AF-CFG', i)}, name=f'测试审批流程{i + 1}',
                             approval_type=atype, form_fields='[]', is_active=False)
            astep = self.row('approval.ApprovalStep', {'flow': aflow, 'step_order': 1}, step_name='测试审核节点', approver=user)
            self.row('approval.ApprovalFlowEdge', {'flow': aflow, 'from_node': 'start', 'to_node': str(astep.pk)}, to_step=astep)
            self.row('system.Seal', {'name': self.code('SEAL-CFG', i)}, seal_type='other', keeper=user, is_active=False)
            self.row('message.MessageCategory', {'code': self.code('MSG-CFG', i)}, name=f'测试消息类型{i + 1}', type='system', is_active=False)
            proc = self.row('production.ProductionProcedure', {'code': self.code('PROC-CFG', i)}, name=f'测试工序{i + 1}', creator=user)
            pset = self.row('production.ProcedureSet', {'code': self.code('PS-CFG', i)}, name=f'测试工序集{i + 1}', creator=user)
            self.row('production.ProcedureSetItem', {'procedure_set': pset, 'procedure': proc}, sequence=1, estimated_time=Decimal('1'))
            self.row('supply_chain.PRReviewRule', {'code': self.code('PR-CFG', i)}, name=f'测试规则{i + 1}', is_active=False)
            pipeline = self.row('crm.SalesPipeline', {'code': self.code('PIPE-CFG', i)}, name=f'测试漏斗{i + 1}', is_active=False)
            self.row('crm.OpportunityStage', {'pipeline': pipeline, 'code': 'discovery'}, name='需求发现', sort_order=1, probability=Decimal('20'))
            self.row('crm.AutomationRule', {'code': self.code('AUTO-CFG', i)}, name=f'测试自动化{i + 1}',
                     trigger_type='synthetic', status='draft', conditions={'synthetic': True}, actions=[{'type': 'create_task'}])
            self.row('crm.CPQApprovalPolicy', {'name': self.code('CPQ-CFG', i)}, approver=user, is_active=False)
            self.row('crm.PriceBook', {'name': self.code('PRICE-CFG', i)}, is_active=False, created_by=user)
            self.row('crm.CRMModelVersion', {'name': self.code('CRM-MODEL-CFG', i), 'version': '1.0'},
                     model_type='synthetic', status='draft', feature_schema={'synthetic': True}, config={'synthetic': True}, metrics={'synthetic': True})
            self.row('ai.AIModelConfig', {'name': self.code('AI-CFG', i)}, api_base='https://example.invalid/v1',
                     api_key='', model_names=['synthetic'], is_default=False, is_active=False)
            intent = apps.get_model('ai.AIIntentRecognition').INTENT_TYPES[i % 12][0]
            self.row('ai.AIIntentRecognition', {'intent_type': intent, 'description': self.code('INTENT-CFG', i)},
                     keywords=['synthetic'], examples=['测试意图'], is_active=False)
            emotion = apps.get_model('ai.AIEmotionAnalysis').EMOTION_TYPES[i % 8][0]
            self.row('ai.AIEmotionAnalysis', {'emotion_type': emotion, 'description': self.code('EMOTION-CFG', i)},
                     keywords=['synthetic'], is_active=False)
            self.row('ai.WorkflowNodeType', {'code': self.code('NODE-CFG', i)}, name=f'测试节点类型{i + 1}',
                     category='basic', config_schema={'type': 'object'}, is_active=False)
            # Periods and recruitment stages have semantic keys, not arbitrary identifiers.
            month_index = self.day.year * 12 + self.day.month - 1 - i
            year, month = divmod(month_index, 12)
            if year < 1:
                raise CommandError('请求的月份样例数量超过日历范围；请为工资期间选取有效日期。')
            self.row('payroll.PayrollPeriod', {'year': year, 'month': month + 1}, name=f'{PREFIX}-{year}-{month + 1:02d}',
                     status='open', auto_generate=False)

    def infrastructure(self):
        from apps.system.deployment import get_state
        from apps.system.schema_startup import migration_state

        version, pending, _ = migration_state()
        if pending:
            raise CommandError('数据库迁移未完成，请先执行 migrate。')
        get_state()  # Initialize only the normal unlicensed singleton; no network or license mutation.
        self.ids['system.DeploymentRecord'].add(1)
        schema = apps.get_model('system.SchemaVersion')
        existing = schema.objects.filter(pk=1).first()
        if existing and existing.version != version:
            raise CommandError('已有数据库版本标记与实际迁移不符，请使用 prepare_database 修复。')
        self.row('system.SchemaVersion', {'pk': 1}, version=version)
        through = {}
        for model in apps.get_models():
            if model._meta.label not in self.ids:
                continue
            for field in model._meta.local_many_to_many:
                relation = field.remote_field.through
                if relation._meta.auto_created:
                    count = relation.objects.filter(**{
                        f'{field.m2m_field_name()}__pk__in': self.ids[model._meta.label],
                    }).count()
                    through[relation._meta.db_table] = count
                    if count < self.count:
                        raise CommandError(f'关联表测试数据不足{self.count}条: {relation._meta.db_table}')
        self.through_counts = through
