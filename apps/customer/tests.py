import os
import json
from importlib import import_module
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from requests.exceptions import ConnectionError

from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.auth.models import Permission
from django.template.loader import get_template
from django.db import IntegrityError, connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.common.constants import CUSTOMER_INDUSTRY_CHOICES
from apps.contract.models import Contract, Supplier
from apps.customer.forms import ContactForm, ContactFormSet
from apps.customer.models import (
    CallRecord,
    Contact,
    Customer,
    CustomerField,
    CustomerCustomFieldValue,
    CustomerContract,
    CustomerIntent,
    CustomerOrder,
    CustomerOrderReminder,
    CustomerSource,
    FollowRecord,
    FollowField,
    OrderField,
    SpiderTask,
)
from apps.project.models import Project
from apps.user.models import Admin
from apps.finance.models import AccountsPayable, AccountsReceivable, Income, Payment
from apps.finance.services import IncomeService, PaymentService


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


class CustomerOrderTemplateTests(SimpleTestCase):
    def test_customer_order_form_uses_layui_jquery_for_submit(self):
        """订单保存回调必须使用 Layui 注入的 jQuery，避免原生表单误提交。"""
        template = get_template('customer/customer_order_form.html')
        source = template.origin.loader.get_contents(template.origin)

        self.assertIn('var $ = layui.$ || layui.jquery;', source)

    def test_customer_order_form_exposes_purchase_and_sales_types(self):
        template = get_template('customer/customer_order_form.html')
        source = template.origin.loader.get_contents(template.origin)

        self.assertIn('name="order_type"', source)
        self.assertIn('value="sales"', source)
        self.assertIn('value="purchase"', source)

    def test_customer_order_create_template_does_not_require_unbound_form(self):
        """创建视图使用手工提交上下文，模板不能依赖不存在的 Django Form。"""
        template = get_template('customer/customer_order_form.html')
        source = template.origin.loader.get_contents(template.origin)

        self.assertNotIn('form.instance', source)
        self.assertNotIn('form.order_', source)
        self.assertNotIn('form.product_', source)
        self.assertNotIn('form.contract_', source)
        self.assertNotIn('form.status', source)

    def test_order_list_escapes_layui_template_syntax(self):
        template = get_template('customer/order/list.html')
        source = template.origin.loader.get_contents(template.origin)

        self.assertIn('{% verbatim %}', source)
        self.assertIn("{{# if(d.order_type === 'purchase'){ }}", source)
        self.assertIn('lay-filter="orderSearch"', source)
        self.assertIn("$('#searchForm').on('submit'", source)


class ContactFormCompatibilityTests(TestCase):
    def test_contact_form_accepts_email_only_and_requires_one_channel(self):
        email_only_form = ContactForm(
            data={
                'contact_person': '',
                'phone': '',
                'email': 'sales@example.com',
                'position': '',
                'is_primary': '',
            }
        )
        missing_channels_form = ContactForm(
            data={
                'contact_person': '李经理',
                'phone': '',
                'email': '',
                'position': '销售经理',
                'is_primary': '',
            }
        )
        blank_extra_formset = ContactFormSet(
            data={
                'contacts-TOTAL_FORMS': '1',
                'contacts-INITIAL_FORMS': '0',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
                'contacts-0-contact_person': '',
                'contacts-0-phone': '',
                'contacts-0-email': '',
                'contacts-0-position': '',
                'contacts-0-is_primary': '',
            },
            instance=Customer(),
        )
        customer = Customer.objects.create(name='删除联系人测试')
        contact = customer.contacts.create(
            contact_person='待删除联系人',
            phone='13800138000',
        )
        deleted_formset = ContactFormSet(
            data={
                'contacts-TOTAL_FORMS': '1',
                'contacts-INITIAL_FORMS': '1',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
                'contacts-0-id': str(contact.pk),
                'contacts-0-contact_person': '',
                'contacts-0-phone': '',
                'contacts-0-email': '',
                'contacts-0-position': '',
                'contacts-0-is_primary': '',
                'contacts-0-DELETE': 'on',
            },
            instance=customer,
        )
        origin = get_template('customer/customer_form.html').origin
        template_source = origin.loader.get_contents(origin)

        self.assertTrue(email_only_form.is_valid(), email_only_form.errors)
        self.assertFalse(missing_channels_form.is_valid())
        self.assertIn(
            '请至少填写联系电话或电子邮箱',
            missing_channels_form.non_field_errors(),
        )
        self.assertTrue(blank_extra_formset.is_valid(), blank_extra_formset.errors)
        self.assertTrue(deleted_formset.is_valid(), deleted_formset.errors)
        self.assertNotIn(
            '<label class="layui-form-label required-field">联系人</label>',
            template_source,
        )
        self.assertNotIn(
            '<label class="layui-form-label required-field">联系电话</label>',
            template_source,
        )
        self.assertNotIn(
            "-contact_person\" class=\"layui-input\" required>",
            template_source,
        )
        self.assertNotIn(
            "-phone\" class=\"layui-input\" required>",
            template_source,
        )
        self.assertIn(
            "'<input type=\"email\" name=\"contacts-' + newIndex + '-email\"",
            template_source,
        )


class SpiderTaskActionDataCollectionTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create(username='spider-user', name='采集员')

    def test_generated_spider_remark_detection_preserves_manual_remark(self):
        from apps.customer.views import _is_generated_spider_remark

        self.assertTrue(
            _is_generated_spider_remark(
                '来源任务: 企业画像刷新\n公开数据链接: https://example.com'
            )
        )
        self.assertFalse(_is_generated_spider_remark('人工备注：下周联系采购负责人'))

    def test_tianyancha_http_restriction_is_reported_as_actionable_error(self):
        from apps.customer.views import SpiderTaskActionView
        from apps.spider.spiders.tianyancha_spider import PublicDataAccessError
        from apps.user.models import SystemConfiguration

        SystemConfiguration.objects.create(
            key='spider_tianyancha_cookie',
            value='auth=test-session',
        )

        task = SpiderTask.objects.create(
            task_name='受限采集',
            spider_keywords='信息科技',
            insured_count='不限',
            contact_phone='不限',
            create_user=self.user,
        )

        with patch(
            'apps.spider.spiders.tianyancha_spider.TianyanchaSpider.search_companies',
            side_effect=PublicDataAccessError('公开数据源返回 419，访问受限'),
        ):
            with self.assertRaisesRegex(ValueError, '访问受限'):
                SpiderTaskActionView()._run_spider_task(task, self.user)

    def test_keyword_task_without_data_source_config_fails_before_network_request(self):
        from apps.customer.views import SpiderTaskActionView

        task = SpiderTask.objects.create(
            task_name='未授权关键词采集',
            spider_keywords='科技企业',
            insured_count='不限',
            contact_phone='不限',
            create_user=self.user,
        )

        with patch(
            'apps.spider.spiders.tianyancha_spider.TianyanchaSpider.search_companies'
        ) as search_companies:
            with self.assertRaisesRegex(ValueError, '关键词搜索需要先配置'):
                SpiderTaskActionView()._run_spider_task(task, self.user)

        search_companies.assert_not_called()

    def test_public_website_url_keyword_imports_customer_and_contact(self):
        from apps.customer.views import SpiderTaskActionView

        CustomerSource.objects.create(title='公开数据')
        task = SpiderTask.objects.create(
            task_name='官网采集',
            spider_keywords='https://example.com/',
            insured_count='不限',
            contact_phone='不限',
            create_user=self.user,
        )
        collected = {
            'name': '示例星河科技有限公司',
            'source_url': 'https://example.com/contact',
            'contacts': [
                {
                    'name': '张伟',
                    'position': '销售经理',
                    'phone': '02161234567',
                    'email': 'sales@example.com',
                    'public_purpose': '公开商务合作联系',
                    'source_url': 'https://example.com/contact',
                }
            ],
            'evidence_count': 1,
        }

        with patch(
            'apps.customer.views.collect_public_website_customer',
            return_value=collected,
        ):
            result = SpiderTaskActionView()._run_spider_task(task, self.user)

        customer = Customer.objects.get(name='示例星河科技有限公司')
        contact = customer.contacts.get()
        self.assertEqual(result['fetched_count'], 1)
        self.assertEqual(result['saved_count'], 1)
        self.assertEqual(contact.contact_person, '张伟')
        self.assertEqual(contact.phone, '02161234567')
        self.assertEqual(contact.email, 'sales@example.com')
        self.assertEqual(customer.remark, '')

    def test_website_task_normalizes_domain_and_keeps_running_after_one_url_fails(self):
        from apps.customer.views import SpiderTaskActionView

        CustomerSource.objects.create(title='公开数据')
        task = SpiderTask.objects.create(
            task_name='多官网采集',
            spider_keywords='broken.example.com, usable.example.com',
            insured_count='不限',
            contact_phone='不限',
            create_user=self.user,
        )
        collected = {
            'name': '可用官网科技有限公司',
            'source_url': 'https://usable.example.com/contact',
            'contacts': [{
                'name': '张伟',
                'phone': '02161234567',
                'email': 'sales@example.com',
                'source_url': 'https://usable.example.com/contact',
            }],
            'evidence_count': 1,
        }

        with patch(
            'apps.customer.views.collect_public_website_customer',
            side_effect=[ValueError('website returned HTTP 503'), collected],
        ) as collect_website:
            result = SpiderTaskActionView()._run_spider_task(task, self.user)

        self.assertEqual(
            [call.args[0] for call in collect_website.call_args_list],
            ['https://broken.example.com/', 'https://usable.example.com/'],
        )
        self.assertEqual(result['saved_count'], 1)
        self.assertEqual(result['failed_count'], 1)
        self.assertIn('broken.example.com', result['failures'][0]['url'])

    def test_public_website_import_persists_comprehensive_enterprise_profile(self):
        from apps.customer.views import SpiderTaskActionView
        from apps.spider.models import (
            EnterpriseAnnualReport,
            EnterpriseKeyPerson,
            EnterpriseLegalRisk,
            EnterpriseNews,
            EnterpriseAppStoreListing,
            EnterpriseFiling,
            EnterpriseFilingExtraField,
            EnterprisePatent,
            EnterpriseProfile,
            EnterprisePublicChannel,
            EnterprisePublicRecord,
            EnterpriseRelationship,
            EnterpriseShareholder,
            EnterpriseSoftwareCopyright,
            EnterpriseTrademark,
            EnterpriseWebAsset,
            EnterpriseWebsiteResolution,
        )

        CustomerSource.objects.create(title='公开数据')
        task = SpiderTask.objects.create(
            task_name='企业画像采集',
            spider_keywords='https://example.com/company-profile',
            insured_count='不限',
            contact_phone='不限',
            create_user=self.user,
        )
        collected = {
            'name': '示例星河科技有限公司',
            'source_url': 'https://example.com/company-profile',
            'contacts': [{
                'name': '张伟',
                'position': '销售经理',
                'phone': '02161234567',
                'email': 'sales@example.com',
                'source_url': 'https://example.com/contact',
            }],
            'profile': {
                'name': '示例星河科技有限公司',
                'former_names': '上海星河软件有限公司',
                'unified_credit_code': '91310000MA1K3TEST9',
                'registration_number': '310115000123456',
                'organization_code': 'MA1K3TEST-9',
                'taxpayer_number': '91310000MA1K3TEST9',
                'legal_person': '刘强',
                'establishment_date': '2020-05-20',
                'approval_date': '2024-06-18',
                'registration_status': '存续',
                'enterprise_type': '有限责任公司',
                'registered_capital': '1000万人民币',
                'paid_in_capital': '600万人民币',
                'registered_address': '上海市浦东新区张江路100号',
                'registration_authority': '上海市浦东新区市场监督管理局',
                'business_term': '2020-05-20 至 2040-05-19',
                'operating_address': '上海市浦东新区科苑路88号',
                'industry_code': 'I65',
                'industry_name': '软件和信息技术服务业',
                'company_size': '100-499人',
                'insured_employee_count': 186,
                'taxpayer_qualification': '增值税一般纳税人',
                'business_scope': '软件开发、数据服务、企业管理咨询',
                'website': 'https://example.com/company-profile',
                'filing_domain': 'example.com',
                'extended_fields': {'注销日期': '未注销'},
            },
            'records': {
                'shareholders': [{
                    'name': '上海星河投资合伙企业',
                    'ownership_ratio': '60',
                    'subscribed_capital': '600万人民币',
                    'source_url': 'https://example.com/company-profile',
                }],
                'key_persons': [{
                    'name': '刘强',
                    'position': '执行董事',
                    'source_url': 'https://example.com/company-profile',
                }],
                'news': [{
                    'title': '星河科技发布企业数据平台',
                    'published_at': '2026-07-20',
                    'risk_tag': '无',
                    'source_url': 'https://example.com/company-profile',
                }],
                'public_records': [{
                    'category': 'change',
                    'title': '注册资本变更',
                    'record_date': '2024-06-18',
                    'status': '已核准',
                    'content': '注册资本由500万人民币变更为1000万人民币',
                    'extra_fields': {'变更前': '500万人民币', '变更后': '1000万人民币'},
                    'source_url': 'https://example.com/company-profile',
                }],
                'software_copyrights': [{
                    'name': '星河企业数据平台软件',
                    'short_name': '星河数据',
                    'version': 'V3.2',
                    'registration_number': '2026SR0123456',
                    'classification_number': '30200-0000',
                    'development_date': '2025-08-01',
                    'first_publication_date': '2025-09-10',
                    'approval_date': '2026-01-20',
                    'copyright_owner': '示例星河科技有限公司',
                    'status': '有效',
                    'extra_fields': {'开发方式': '原始取得'},
                    'source_url': 'https://example.com/company-profile',
                }],
                'patents': [{
                    'name': '一种企业数据处理方法',
                    'patent_type': '发明专利',
                    'application_number': 'CN202610123456.7',
                    'publication_number': 'CN118765432A',
                    'application_date': '2026-02-01',
                    'publication_date': '2026-06-01',
                    'grant_date': '2026-12-01',
                    'applicant': '示例星河科技有限公司',
                    'inventor': '刘强、李明',
                    'legal_status': '审查中',
                    'ipc_classification': 'G06F16/00',
                    'source_url': 'https://example.com/company-profile',
                }],
                'trademarks': [{
                    'name': '星河数据',
                    'application_number': '78901234',
                    'registration_number': '76543210',
                    'international_class': '42',
                    'application_date': '2025-03-01',
                    'preliminary_announcement_date': '2025-09-01',
                    'registration_announcement_date': '2025-12-01',
                    'exclusive_right_period': '2025-12-01至2035-11-30',
                    'applicant': '示例星河科技有限公司',
                    'status': '注册',
                    'image_url': 'https://example.com/trademark.png',
                    'source_url': 'https://example.com/company-profile',
                }],
                'app_store_listings': [{
                    'name': '星河数据',
                    'package_id': 'com.xinghe.data',
                    'platform': 'Android',
                    'marketplace': '华为应用市场',
                    'developer': '示例星河科技有限公司',
                    'category': '效率',
                    'version': '3.2.0',
                    'release_date': '2026-03-01',
                    'updated_date': '2026-07-01',
                    'download_count': '10万+',
                    'rating': '4.8',
                    'status': '上架',
                    'detail_url': 'https://appgallery.huawei.com/app/C123456',
                    'source_url': 'https://example.com/company-profile',
                }, {
                    'name': '星河数据',
                    'package_id': 'com.xinghe.data',
                    'platform': 'iOS',
                    'marketplace': 'Apple App Store',
                    'developer': '示例星河科技有限公司',
                    'category': '效率',
                    'version': '3.2.1',
                    'rating': '4.7',
                    'status': '上架',
                    'detail_url': 'https://apps.apple.com/app/id123456789',
                    'source_url': 'https://example.com/company-profile',
                }],
                'filings': [{
                    'website_name': '星河科技官网',
                    'domain': 'xinghe-example.com',
                    'filing_number': '沪ICP备20260001号',
                    'status': '正常',
                    'filing_subject': '示例星河科技有限公司',
                    'subject_type': '企业',
                    'responsible_person': '张伟',
                    'responsible_phone': '02161234567',
                    'first_filed_date': '2020-06-01',
                    'review_date': '2026-06-20',
                    'change_date': '2026-06-20',
                    'is_current': True,
                    'change_type': '新增备案',
                    'source_url': 'https://example.com/company-profile',
                }, {
                    'website_name': '星河科技旧官网',
                    'domain': 'old-xinghe-example.com',
                    'filing_number': '沪ICP备20190001号',
                    'status': '注销',
                    'filing_subject': '上海星河软件有限公司',
                    'responsible_person': '李明',
                    'expiry_date': '2025-12-31',
                    'is_current': False,
                    'change_type': '注销备案',
                    'source_url': 'https://example.com/company-profile',
                }],
                'website_resolutions': [{
                    'domain': 'xinghe-example.com',
                    'ip_address': '203.0.113.10',
                    'ip_version': 'IPv4',
                    'operator': '中国电信',
                    'country': '中国',
                    'province': '上海市',
                    'city': '上海市',
                    'is_current': True,
                    'resolved_at': '2026-07-23T10:00:00+08:00',
                    'source_url': 'https://example.com/company-profile',
                }, {
                    'domain': 'xinghe-example.com',
                    'ip_address': '2001:db8::10',
                    'ip_version': 'IPv6',
                    'operator': '中国电信',
                    'country': '中国',
                    'is_current': True,
                    'resolved_at': '2026-07-23T10:00:00+08:00',
                    'source_url': 'https://example.com/company-profile',
                }],
                'relationships': [{
                    'relationship_type': 'investment',
                    'name': '上海星河数据服务有限公司',
                    'unified_credit_code': '91310000MA2RELATION1',
                    'legal_person': '刘强',
                    'ownership_ratio': '80',
                    'invested_amount': '800万人民币',
                    'status': '存续',
                    'source_url': 'https://example.com/company-profile',
                }],
                'annual_reports': [{
                    'report_year': 2025,
                    'report_date': '2026-03-30',
                    'assets': '5000万人民币',
                    'liabilities': '1200万人民币',
                    'revenue': '3200万人民币',
                    'profit': '600万人民币',
                    'tax': '180万人民币',
                    'employee_count': '200人',
                    'social_security_count': '186人',
                    'websites': ['https://xinghe-example.com'],
                    'status': '已公示',
                    'source_url': 'https://example.com/company-profile',
                }],
                'legal_risks': [{
                    'risk_type': '执行风险',
                    'title': '企业执行案件',
                    'case_number': '沪0115执123号',
                    'court': '上海市浦东新区人民法院',
                    'filing_date': '2026-05-01',
                    'amount': '100000元',
                    'status': '执行中',
                    'source_url': 'https://example.com/company-profile',
                }],
                'web_assets': [{
                    'asset_type': 'ssl',
                    'name': 'xinghe-example.com SSL',
                    'domain': 'xinghe-example.com',
                    'url': 'https://xinghe-example.com',
                    'certificate_issuer': "Let's Encrypt",
                    'valid_until': '2027-07-23',
                    'technology': 'Nginx, Django',
                    'status': '有效',
                    'source_url': 'https://example.com/company-profile',
                }],
                'public_channels': [{
                    'channel_type': 'official-account',
                    'platform': '微信公众号',
                    'name': '星河数据服务',
                    'account_id': 'gh_xinghe_data',
                    'url': 'https://mp.weixin.qq.com/xinghe',
                    'followers': '10万+',
                    'verified': True,
                    'status': '运营中',
                    'source_url': 'https://example.com/company-profile',
                }],
            },
            'evidence_count': 3,
        }

        with patch(
            'apps.customer.views.collect_public_website_customer',
            return_value=collected,
        ):
            result = SpiderTaskActionView()._run_spider_task(task, self.user)

        customer = Customer.objects.get(name='示例星河科技有限公司')
        profile = EnterpriseProfile.objects.get(customer=customer)
        self.assertEqual(result['saved_count'], 1)
        self.assertEqual(customer.address, '上海市浦东新区科苑路88号')
        self.assertEqual(customer.tax_address, '上海市浦东新区张江路100号')
        self.assertEqual(customer.tax_num, '91310000MA1K3TEST9')
        self.assertEqual(customer.province, '上海市')
        self.assertEqual(customer.city, '上海市')
        self.assertEqual(customer.district, '浦东新区')
        self.assertEqual(customer.industry_id, 1)
        self.assertEqual(customer.content, '存续')
        self.assertEqual(customer.market, '软件开发、数据服务、企业管理咨询')
        self.assertEqual(customer.remark, '')
        self.assertEqual(profile.legal_person, '刘强')
        self.assertEqual(profile.registration_number, '310115000123456')
        self.assertEqual(profile.organization_code, 'MA1K3TEST-9')
        self.assertEqual(profile.taxpayer_number, '91310000MA1K3TEST9')
        self.assertEqual(profile.registration_authority, '上海市浦东新区市场监督管理局')
        self.assertEqual(profile.business_term, '2020-05-20 至 2040-05-19')
        self.assertEqual(profile.registered_capital, '1000万人民币')
        self.assertEqual(profile.establishment_date.isoformat(), '2020-05-20')
        self.assertEqual(profile.insured_employee_count, 186)
        self.assertEqual(EnterpriseShareholder.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseShareholder.objects.get(profile=profile).ownership_ratio, 60)
        self.assertEqual(EnterpriseKeyPerson.objects.get(profile=profile).position, '执行董事')
        news = EnterpriseNews.objects.get(profile=profile)
        self.assertEqual(news.published_at.date().isoformat(), '2026-07-20')
        self.assertIsNone(news.published_at.tzinfo)
        public_record = EnterprisePublicRecord.objects.get(profile=profile)
        self.assertEqual(public_record.category, 'change')
        self.assertEqual(public_record.title, '注册资本变更')
        self.assertEqual(public_record.record_date.isoformat(), '2024-06-18')
        self.assertEqual(EnterpriseSoftwareCopyright.objects.get(profile=profile).version, 'V3.2')
        self.assertEqual(EnterprisePatent.objects.get(profile=profile).application_number, 'CN202610123456.7')
        self.assertEqual(EnterpriseTrademark.objects.get(profile=profile).registration_number, '76543210')
        self.assertEqual(EnterpriseAppStoreListing.objects.filter(profile=profile).count(), 2)
        self.assertEqual(EnterpriseFiling.objects.filter(profile=profile).count(), 2)
        self.assertEqual(EnterpriseFiling.objects.get(profile=profile, is_current=True).responsible_person, '张伟')
        self.assertEqual(EnterpriseFiling.objects.get(profile=profile, is_current=False).domain, 'old-xinghe-example.com')
        self.assertEqual(EnterpriseWebsiteResolution.objects.filter(profile=profile).count(), 2)
        self.assertEqual(
            EnterpriseWebsiteResolution.objects.get(profile=profile, ip_version='IPv4').operator,
            '中国电信',
        )
        self.assertEqual(EnterpriseRelationship.objects.get(profile=profile).ownership_ratio, 80)
        self.assertEqual(EnterpriseAnnualReport.objects.get(profile=profile).social_security_count, 186)
        self.assertEqual(EnterpriseLegalRisk.objects.get(profile=profile).case_number, '沪0115执123号')
        self.assertEqual(EnterpriseWebAsset.objects.get(profile=profile).technology, 'Nginx, Django')
        self.assertTrue(EnterprisePublicChannel.objects.get(profile=profile).verified)

        with patch(
            'apps.customer.views.collect_public_website_customer',
            return_value=collected,
        ):
            result = SpiderTaskActionView()._run_spider_task(task, self.user)
        self.assertEqual(result['updated_count'], 1)
        self.assertEqual(EnterpriseSoftwareCopyright.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterprisePatent.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseTrademark.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseAppStoreListing.objects.filter(profile=profile).count(), 2)
        self.assertEqual(EnterpriseFiling.objects.filter(profile=profile).count(), 2)
        self.assertEqual(EnterpriseWebsiteResolution.objects.filter(profile=profile).count(), 2)
        self.assertEqual(EnterpriseRelationship.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseAnnualReport.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseLegalRisk.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseWebAsset.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterprisePublicChannel.objects.filter(profile=profile).count(), 1)

    def test_public_website_url_without_contact_channel_reports_actionable_error(self):
        from apps.customer.views import SpiderTaskActionView

        task = SpiderTask.objects.create(
            task_name='官网无效采集',
            spider_keywords='https://example.com/',
            insured_count='不限',
            contact_phone='不限',
            create_user=self.user,
        )
        collected = {
            'name': '无联系方式科技有限公司',
            'source_url': 'https://example.com/team',
            'contacts': [{'name': '张伟', 'position': '销售经理'}],
            'evidence_count': 1,
        }

        with patch(
            'apps.customer.views.collect_public_website_customer',
            return_value=collected,
        ):
            with self.assertRaisesRegex(ValueError, '未发现可入库的公开联系方式'):
                SpiderTaskActionView()._run_spider_task(task, self.user)

        self.assertFalse(Customer.objects.filter(name='无联系方式科技有限公司').exists())

    def test_public_website_refreshes_existing_sparse_customer_profile(self):
        from apps.customer.views import SpiderTaskActionView
        from apps.spider.models import EnterpriseProfile

        CustomerSource.objects.create(title='公开数据')
        existing = Customer.objects.create(
            name='待补全企业有限公司',
            belong_uid=0,
            admin_id=self.user.id,
            delete_time=0,
            remark=(
                '来源任务: 历史企业采集\n'
                '公开数据链接: https://example.com/old-profile\n'
                '法定代表人: 李强'
            ),
        )
        task = SpiderTask.objects.create(
            task_name='企业画像刷新',
            spider_keywords='https://example.com/company-profile',
            insured_count='不限',
            contact_phone='不限',
            create_user=self.user,
        )
        collected = {
            'name': existing.name,
            'source_url': 'https://example.com/company-profile',
            'contacts': [{
                'name': '李强',
                'position': '商务负责人',
                'phone': '02161234568',
                'email': 'business@example.com',
                'source_url': 'https://example.com/contact',
            }],
            'profile': {
                'name': existing.name,
                'unified_credit_code': '91310000MA1K3REFRESH9',
                'legal_person': '李强',
                'registration_status': '存续',
                'registered_address': '上海市浦东新区更新路10号',
                'business_scope': '企业软件与数据服务',
                'source_urls': ['https://example.com/company-profile'],
                'extended_fields': {'注销日期': '未注销'},
            },
            'evidence_count': 1,
        }

        with patch(
            'apps.customer.views.collect_public_website_customer',
            return_value=collected,
        ):
            result = SpiderTaskActionView()._run_spider_task(task, self.user)

        existing.refresh_from_db()
        self.assertEqual(result['updated_count'], 1)
        self.assertEqual(Customer.objects.filter(name=existing.name).count(), 1)
        self.assertEqual(existing.tax_num, '91310000MA1K3REFRESH9')
        self.assertEqual(existing.tax_address, '上海市浦东新区更新路10号')
        self.assertEqual(existing.market, '企业软件与数据服务')
        self.assertEqual(existing.remark, '')
        self.assertEqual(existing.contacts.get().phone, '02161234568')
        self.assertEqual(
            EnterpriseProfile.objects.get(customer=existing).legal_person,
            '李强',
        )


class SpiderTaskFormPresentationTests(TestCase):
    def test_task_form_separates_website_and_keyword_sources(self):
        from django.template.loader import get_template

        template = get_template('customer/spider_task_form.html')
        source = template.origin.loader.get_contents(template.origin)

        self.assertIn('官网 URL 采集', source)
        self.assertIn('企业关键词搜索', source)
        self.assertIn('keywordSourceConfigured', source)
        self.assertIn('去配置数据源', source)


class PublicProfileCustomerBackfillTests(TestCase):
    def test_backfills_customer_fields_and_only_clears_generated_remark(self):
        from apps.spider.models import EnterpriseProfile

        generated_customer = Customer.objects.create(
            name='历史自动采集客户',
            remark='来源任务: 历史采集\n法定代表人: 刘强',
        )
        manual_customer = Customer.objects.create(
            name='保留人工备注客户',
            remark='人工备注：客户要求周五下午联系',
        )
        for customer in (generated_customer, manual_customer):
            EnterpriseProfile.objects.create(
                customer=customer,
                name=customer.name,
                unified_credit_code=f'91310000PROFILE{customer.pk:04d}',
                registration_status='存续',
                registered_address='上海市浦东新区张江路100号',
                operating_address='上海市浦东新区科苑路88号',
                industry_name='软件和信息技术服务业',
                business_scope='软件开发、数据服务',
            )

        migration = import_module(
            'apps.spider.migrations.0007_backfill_public_profile_customers'
        )
        migration.backfill_public_profile_customers(django_apps, None)

        generated_customer.refresh_from_db()
        manual_customer.refresh_from_db()
        self.assertEqual(generated_customer.remark, '')
        self.assertEqual(manual_customer.remark, '人工备注：客户要求周五下午联系')
        for customer in (generated_customer, manual_customer):
            self.assertEqual(customer.address, '上海市浦东新区科苑路88号')
            self.assertEqual(customer.tax_address, '上海市浦东新区张江路100号')
            self.assertEqual(customer.province, '上海市')
            self.assertEqual(customer.city, '上海市')
            self.assertEqual(customer.district, '浦东新区')
            self.assertEqual(customer.industry_id, 1)
            self.assertEqual(customer.tax_num, f'91310000PROFILE{customer.pk:04d}')
            self.assertEqual(customer.content, '存续')
            self.assertEqual(customer.market, '软件开发、数据服务')


class SpecializedEnterpriseAssetMigrationTests(TestCase):
    def test_classifies_legacy_assets_idempotently_without_deleting_sources(self):
        from apps.spider.models import (
            EnterpriseDigitalProduct,
            EnterpriseIPAsset,
            EnterpriseProfile,
        )

        customer = Customer.objects.create(name='历史知识产权客户')
        profile = EnterpriseProfile.objects.create(name=customer.name, customer=customer)
        source = 'https://example.com/legacy-assets'
        EnterpriseIPAsset.objects.create(
            profile=profile,
            source_url=source,
            asset_type='软件著作权',
            name='历史数据软件',
            registration_number='2019SR000001',
            status='有效',
        )
        EnterpriseIPAsset.objects.create(
            profile=profile,
            source_url=source,
            asset_type='专利',
            name='历史数据处理专利',
            registration_number='CN201910000001.1',
            status='授权',
        )
        EnterpriseIPAsset.objects.create(
            profile=profile,
            source_url=source,
            asset_type='商标',
            name='历史星河商标',
            registration_number='10000001',
            status='注册',
        )
        unknown_asset = EnterpriseIPAsset.objects.create(
            profile=profile,
            source_url=source,
            asset_type='荣誉资质',
            name='未知公开资产',
            status='有效',
        )
        app = EnterpriseDigitalProduct.objects.create(
            profile=profile,
            source_url=source,
            product_type='App应用',
            name='历史移动应用',
            public_url='https://apps.example.com/app/1',
            status='上架',
        )
        mini_program = EnterpriseDigitalProduct.objects.create(
            profile=profile,
            source_url=source,
            product_type='小程序',
            name='历史小程序',
            status='上架',
        )

        migration = import_module(
            'apps.spider.migrations.0009_migrate_specialized_assets'
        )
        migration.migrate_specialized_assets(django_apps, None)
        migration.migrate_specialized_assets(django_apps, None)

        from apps.spider.models import (
            EnterpriseAppStoreListing,
            EnterprisePatent,
            EnterpriseSoftwareCopyright,
            EnterpriseTrademark,
        )

        self.assertEqual(EnterpriseSoftwareCopyright.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterprisePatent.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseTrademark.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseAppStoreListing.objects.filter(profile=profile).count(), 1)
        self.assertEqual(EnterpriseIPAsset.objects.get(pk=unknown_asset.pk).name, '未知公开资产')
        self.assertEqual(EnterpriseDigitalProduct.objects.get(pk=mini_program.pk).name, '历史小程序')
        self.assertTrue(EnterpriseIPAsset.objects.filter(pk__in=[unknown_asset.pk]).exists())
        self.assertTrue(EnterpriseDigitalProduct.objects.filter(pk=app.pk).exists())


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerKanbanDataViewTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-kanban-user',
            email='customer-kanban@example.com',
            password='password123',
            name='客户看板测试员',
        )
        self.client.force_login(self.user)
        self.intent = CustomerIntent.objects.create(name='重点跟进', sort=1)

        Customer.objects.create(
            name='重点客户',
            services_id=self.intent.id,
            belong_uid=self.user.id,
            admin_id=self.user.id,
        )
        Customer.objects.create(
            name='未分类客户',
            services_id=0,
            belong_uid=self.user.id,
            admin_id=self.user.id,
        )

    def test_kanban_filters_by_intent_id(self):
        response = self.client.get(
            reverse('customer:customer_list_data'),
            {
                'view_type': 'card',
                'customer_intent_id': str(self.intent.id),
            },
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['data'][0]['name'], '重点客户')
        self.assertEqual(payload['data'][0]['customer_intent_id'], self.intent.id)

    def test_kanban_exposes_uncategorized_bucket(self):
        response = self.client.get(
            reverse('customer:customer_list_data'),
            {
                'view_type': 'card',
                'customer_intent_id': '__uncategorized__',
            },
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['data'][0]['name'], '未分类客户')
        self.assertEqual(payload['data'][0]['customer_intent'], '未分类')


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerListPerformanceTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-list-performance-user',
            email='customer-list-performance@example.com',
            password='password123',
            name='客户列表性能测试员',
        )
        self.client.force_login(self.user)
        customers = Customer.objects.bulk_create([
            Customer(
                name=f'性能客户 {index}',
                belong_uid=self.user.id,
                admin_id=self.user.id,
                delete_time=0,
            )
            for index in range(20)
        ])
        Contact.objects.bulk_create([
            Contact(
                customer=customer,
                contact_person=f'联系人 {index}',
                phone=f'1380000{index:04d}',
                is_primary=True,
            )
            for index, customer in enumerate(customers)
        ])
        public_customers = Customer.objects.bulk_create([
            Customer(
                name=f'公海性能客户 {index}',
                belong_uid=0,
                admin_id=self.user.id,
                delete_time=0,
                discard_time=0,
            )
            for index in range(20)
        ])
        Contact.objects.bulk_create([
            Contact(
                customer=customer,
                contact_person=f'公海联系人 {index}',
                phone=f'1390000{index:04d}',
                is_primary=True,
            )
            for index, customer in enumerate(public_customers)
        ])

    def test_customer_list_uses_prefetched_contacts(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse('customer:customer_list_data'),
                {'page': 1, 'limit': 20},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 20)
        self.assertEqual(response.json()['data'][0]['contact_name'], '联系人 19')
        self.assertLessEqual(len(queries), 18)

    def test_public_customer_list_uses_bounded_related_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse('customer:public_customer_list_data'),
                {'page': 1, 'limit': 20},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 20)
        self.assertEqual(response.json()['data'][0]['contact_name'], '公海联系人 0')
        self.assertLessEqual(len(queries), 10)

    def test_customer_select_uses_prefetched_contacts(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.post(
                reverse('customer:customer_select'),
                {'page': 1, 'limit': 20},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 40)
        self.assertTrue(response.json()['data'][0]['contact_name'])
        self.assertLessEqual(len(queries), 12)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerListLayoutTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-list-layout-user',
            email='customer-list-layout@example.com',
            password='password123',
            name='客户列表布局测试员',
        )
        self.client.force_login(self.user)

    def test_customer_list_only_scrolls_main_table_body(self):
        response = self.client.get(reverse('customer:customer_list'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('#tableView .layui-table-body.layui-table-main {', content)
        self.assertIn('#tableView .layui-table-fixed .layui-table-body {', content)
        self.assertIn('overflow: hidden !important;', content)
        self.assertNotIn('#tableView .layui-table-main .layui-table-body {', content)
        self.assertNotIn('#tableView .layui-table-body {', content)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class SpiderTaskFormLayoutTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='spider-form-layout-user',
            email='spider-form-layout@example.com',
            password='password123',
            name='爬虫表单布局测试员',
        )
        self.client.force_login(self.user)

    def test_form_uses_compact_layout_and_tree_ids(self):
        response = self.client.get(reverse('customer:spider_task_create'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('class="form-actions"', content)
        self.assertNotIn('name="industry_limit"', content)
        self.assertNotIn('name="province"', content)
        self.assertIn('@media (max-width: 640px)', content)
        self.assertIn('.quantity-row, .preview-grid, .selector-grid { grid-template-columns: 1fr; }', content)
        list_template = get_template('customer/spider_task_list.html')
        list_source = list_template.origin.loader.get_contents(list_template.origin)
        self.assertIn("{% url 'spider:task_create' %}", list_source)

    def test_edit_form_restores_saved_filter_values(self):
        task = SpiderTask.objects.create(
            task_name='回显筛选条件',
            spider_keywords='https://example.com',
            industry_limit='I65,I651',
            province='9',
            data_region='上海',
            insured_count='50-99',
            contact_phone='有固定电话',
            create_user=self.user,
        )

        response = self.client.get(reverse('customer:spider_task_edit', args=[task.id]))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('value="I65,I651"', content)
        self.assertIn('value="9"', content)
        self.assertIn('value="上海"', content)
        self.assertIn('name="industry_limit"', content)
        self.assertNotIn('selector-tree', content)
        self.assertContains(response, '设置爬虫任务')


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerIntentFormViewTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-intent-form-user',
            email='customer-intent-form@example.com',
            password='password123',
            name='客户意向表单测试员',
        )
        self.client.force_login(self.user)

    def test_regular_post_redirects_after_saving_intent(self):
        response = self.client.post(
            reverse('customer:customer_intent_form'),
            {
                'name': '初步沟通',
                'sort': '10',
                'status': 'on',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('customer:customer_intent_list'))
        self.assertTrue(CustomerIntent.objects.filter(name='初步沟通').exists())

    def test_ajax_post_returns_json_after_saving_intent(self):
        response = self.client.post(
            reverse('customer:customer_intent_form'),
            {
                'name': '重点推进',
                'sort': '20',
                'status': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['msg'], '客户意向保存成功！')
        self.assertTrue(CustomerIntent.objects.filter(name='重点推进').exists())

    def test_intent_list_opens_create_and_edit_in_right_popup(self):
        response = self.client.get(reverse('customer:customer_intent_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('customer:customer_field_management'), response['Location'])

        response = self.client.get(
            reverse('customer:customer_intent_list'),
            {'_field_management_embedded': '1', 'embedded': '1'},
        )
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertRegex(content, r'<script>\s*function openRightPopup\(')
        self.assertIn('openRightPopup(', content)
        self.assertIn('openIntentForm(', content)
        self.assertIn("openIntentForm('新增客户意向'", content)
        self.assertIn("openIntentForm('编辑客户意向'", content)
        self.assertNotIn('window.location.href', content)

    def test_intent_form_closes_parent_popup_after_ajax_save(self):
        response = self.client.get(reverse('customer:customer_intent_form'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn("X-Requested-With", content)
        self.assertIn("parent.layer.getFrameIndex", content)
        self.assertIn("parent.layer.close", content)

    def test_intent_sort_input_is_not_competing_with_layui_cell_editor(self):
        template = get_template('customer/customer_intent_list.html')
        source = template.origin.loader.get_contents(template.origin)

        self.assertIn("class=\"layui-input sort-input\"", source)
        self.assertNotIn("title: '排序', width: 100, edit: 'text'", source)
        self.assertIn("user-select: text !important;", source)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerCustomFieldFormViewTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-custom-field-user',
            email='customer-custom-field@example.com',
            password='password123',
            name='客户自定义字段测试员',
        )
        self.user.user_permissions.set(
            Permission.objects.filter(
                codename__in=[
                    'view_customer_field', 'add_customer_field', 'change_customer_field', 'delete_customer_field',
                    'view_follow_field', 'add_follow_field', 'change_follow_field', 'delete_follow_field',
                    'view_order_field', 'add_order_field', 'change_order_field', 'delete_order_field',
                ]
            )
        )
        self.client.force_login(self.user)

    def test_customer_field_regular_post_redirects_after_saving(self):
        response = self.client.post(
            reverse('customer:customer_field_form'),
            {
                'name': '客户预算',
                'field_name': 'customer_budget',
                'field_type': 'number',
                'options': '',
                'sort': '1',
                'status': 'on',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('customer:customer_field_list'))
        self.assertTrue(CustomerField.objects.filter(field_name='customer_budget').exists())

    def test_customer_field_ajax_post_returns_json_after_saving(self):
        response = self.client.post(
            reverse('customer:customer_field_form'),
            {
                'name': '客户地区',
                'field_name': 'customer_region',
                'field_type': 'text',
                'options': '',
                'sort': '2',
                'status': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertIn('保存成功', payload['msg'])
        self.assertTrue(CustomerField.objects.filter(field_name='customer_region').exists())

    def test_customer_field_generates_identifier_from_its_name_when_blank(self):
        response = self.client.post(
            reverse('customer:customer_field_form'),
            {
                'name': '渠道',
                'field_name': '',
                'field_type': 'text',
                'options': '',
                'sort': '0',
                'status': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        payload = response.json()
        field = CustomerField.objects.get(name='渠道')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(field.field_name, 'field_u6e20_u9053')

    def test_customer_field_disambiguates_duplicate_generated_identifiers(self):
        request_data = {
            'name': '渠道',
            'field_name': '',
            'field_type': 'text',
            'options': '',
            'sort': '0',
            'status': 'on',
        }
        self.client.post(
            reverse('customer:customer_field_form'),
            request_data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        response = self.client.post(
            reverse('customer:customer_field_form'),
            request_data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(
            set(CustomerField.objects.filter(name='渠道').values_list('field_name', flat=True)),
            {'field_u6e20_u9053', 'field_u6e20_u9053_2'},
        )

    def test_customer_field_form_supports_related_field_configuration(self):
        CustomerField.objects.create(
            name='客户账号',
            field_name='customer_accounts',
            field_type='list',
            status=True,
            delete_time=0,
        )

        response = self.client.get(reverse('customer:customer_field_form'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('关联已有字段', content)
        self.assertIn('关联方式', content)
        self.assertIn('客户账号', content)

    def test_customer_field_form_wires_relation_switch_with_layui_events(self):
        response = self.client.get(reverse('customer:customer_field_form'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('lay-filter="relationEnabledSwitch"', content)
        self.assertIn("form.on('switch(relationEnabledSwitch)'", content)

    def test_customer_field_form_wires_relation_selects_with_layui_events(self):
        response = self.client.get(reverse('customer:customer_field_form'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('lay-filter="relationTypeSelect"', content)
        self.assertIn('lay-filter="calculationTypeSelect"', content)
        self.assertIn("form.on('select(relationTypeSelect)'", content)
        self.assertIn("form.on('select(calculationTypeSelect)'", content)

    def test_customer_field_can_save_related_field_configuration(self):
        related_field = CustomerField.objects.create(
            name='客户账号',
            field_name='customer_accounts',
            field_type='list',
            status=True,
            delete_time=0,
        )

        response = self.client.post(
            reverse('customer:customer_field_form'),
            {
                'name': '账号绑定邮箱',
                'field_name': 'account_bind_email',
                'field_type': 'text',
                'options': '',
                'sort': '3',
                'status': 'on',
                'relation_enabled': 'on',
                'related_field': str(related_field.id),
                'relation_type': 'bind',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()
        field = CustomerField.objects.get(field_name='account_bind_email')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertTrue(field.relation_enabled)
        self.assertEqual(field.related_field_id, related_field.id)
        self.assertEqual(field.relation_type, 'bind')

    def test_customer_field_form_supports_calculation_configuration(self):
        CustomerField.objects.create(
            name='客户账号',
            field_name='customer_accounts',
            field_type='list',
            status=True,
            delete_time=0,
        )

        response = self.client.get(reverse('customer:customer_field_form'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('计算结果', content)
        self.assertIn('计算规则', content)

    def test_customer_field_can_save_calculation_configuration(self):
        related_field = CustomerField.objects.create(
            name='客户账号',
            field_name='customer_accounts',
            field_type='list',
            status=True,
            delete_time=0,
        )

        response = self.client.post(
            reverse('customer:customer_field_form'),
            {
                'name': '账号数量',
                'field_name': 'account_count',
                'field_type': 'number',
                'options': '',
                'sort': '4',
                'status': 'on',
                'relation_enabled': 'on',
                'related_field': str(related_field.id),
                'relation_type': 'calculate',
                'calculation_type': 'count',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()
        field = CustomerField.objects.get(field_name='account_count')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertTrue(field.relation_enabled)
        self.assertEqual(field.related_field_id, related_field.id)
        self.assertEqual(field.relation_type, 'calculate')
        self.assertEqual(field.calculation_type, 'count')

    def test_customer_field_form_supports_formula_configuration(self):
        CustomerField.objects.create(
            name='单价',
            field_name='unit_price',
            field_type='number',
            status=True,
            delete_time=0,
        )
        CustomerField.objects.create(
            name='数量',
            field_name='quantity',
            field_type='number',
            status=True,
            delete_time=0,
        )

        response = self.client.get(reverse('customer:customer_field_form'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('公式计算', content)
        self.assertIn('计算公式', content)
        self.assertIn('{unit_price}', content)
        self.assertIn('{quantity}', content)
        self.assertIn('添加计算节点', content)
        self.assertIn('左侧来源', content)
        self.assertIn('右侧来源', content)
        self.assertIn('高级公式', content)

    def test_customer_field_can_save_formula_configuration(self):
        response = self.client.post(
            reverse('customer:customer_field_form'),
            {
                'name': '总价',
                'field_name': 'total_amount',
                'field_type': 'number',
                'options': '',
                'sort': '5',
                'status': 'on',
                'relation_enabled': 'on',
                'relation_type': 'calculate',
                'calculation_type': 'formula',
                'formula_expression': '{unit_price} * {quantity}',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()
        field = CustomerField.objects.get(field_name='total_amount')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(field.relation_type, 'calculate')
        self.assertEqual(field.calculation_type, 'formula')
        self.assertEqual(field.formula_expression, '{unit_price} * {quantity}')

    def test_follow_field_regular_post_redirects_after_saving(self):
        response = self.client.post(
            reverse('customer:follow_field_form'),
            {
                'name': '跟进方式',
                'field_name': 'follow_method',
                'field_type': 'text',
                'options': '',
                'sort_order': '1',
                'is_required': 'on',
                'is_active': 'on',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('customer:follow_field_list'))
        self.assertTrue(FollowField.objects.filter(field_name='follow_method').exists())

    def test_follow_field_ajax_post_returns_json_after_saving(self):
        response = self.client.post(
            reverse('customer:follow_field_form'),
            {
                'name': '跟进结果',
                'field_name': 'follow_result',
                'field_type': 'text',
                'options': '',
                'sort_order': '2',
                'is_required': 'on',
                'is_active': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertIn('保存成功', payload['msg'])
        self.assertTrue(FollowField.objects.filter(field_name='follow_result').exists())

    def test_order_field_regular_post_redirects_after_saving(self):
        response = self.client.post(
            reverse('customer:order_field_form'),
            {
                'name': '订单来源',
                'field_name': 'order_channel',
                'field_type': 'text',
                'options': '',
                'sort_order': '1',
                'is_required': 'on',
                'is_active': 'on',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('customer:order_field_list'))
        self.assertTrue(OrderField.objects.filter(field_name='order_channel').exists())

    def test_order_field_ajax_post_returns_json_after_saving(self):
        response = self.client.post(
            reverse('customer:order_field_form'),
            {
                'name': '交付方式',
                'field_name': 'delivery_method',
                'field_type': 'text',
                'options': '',
                'sort_order': '2',
                'is_required': 'on',
                'is_active': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertIn('保存成功', payload['msg'])
        self.assertTrue(OrderField.objects.filter(field_name='delivery_method').exists())

    def test_custom_field_forms_close_parent_popup_after_ajax_save(self):
        form_urls = [
            reverse('customer:customer_field_form'),
            reverse('customer:follow_field_form'),
            reverse('customer:order_field_form'),
        ]

        for url in form_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                content = response.content.decode()

                self.assertEqual(response.status_code, 200)
                self.assertIn('X-Requested-With', content)
                self.assertIn('parent.layer.getFrameIndex', content)
                self.assertIn('parent.layer.close', content)

    def test_custom_field_forms_render_responsive_popup_layout(self):
        form_urls = [
            reverse('customer:customer_field_form'),
            reverse('customer:follow_field_form'),
            reverse('customer:order_field_form'),
        ]

        for url in form_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                content = response.content.decode()

                self.assertEqual(response.status_code, 200)
                self.assertIn('/static/css/field-config-form.css', content)
                self.assertIn('field-config-form', content)
                self.assertIn('field-config-form__actions', content)
                action_start = content.index('field-config-form__actions')
                submit_start = content.index('<button class="layui-btn" type="submit">保存</button>')
                self.assertNotIn('<label', content[action_start:submit_start])

    def test_custom_field_lists_open_create_and_edit_in_right_popup(self):
        response = self.client.get(reverse('customer:customer_field_list'))
        self.assertRedirects(
            response,
            f"{reverse('customer:customer_field_management')}?tab=customer-field",
            fetch_redirect_response=False,
        )

    def test_legacy_field_list_routes_redirect_to_matching_unified_tab(self):
        route_expectations = [
            (reverse('customer:customer_field_list'), 'customer-field'),
            (reverse('customer:customer_source_list'), 'customer-source'),
            (reverse('customer:customer_grade_list'), 'customer-grade'),
            (reverse('customer:customer_intent_list'), 'customer-intent'),
            (reverse('customer:follow_field_list'), 'follow-field'),
            (reverse('customer:order_field_list'), 'order-field'),
        ]

        for url, tab_id in route_expectations:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(
                    response,
                    f"{reverse('customer:customer_field_management')}?tab={tab_id}",
                    fetch_redirect_response=False,
                )


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerListCustomFieldValueTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-list-field-user',
            email='customer-list-field@example.com',
            password='password123',
            name='客户列表字段测试员',
        )
        self.client.force_login(self.user)
        self.account_field = CustomerField.objects.create(
            name='客户账号',
            field_name='customer_accounts',
            field_type='list',
            is_list_display=True,
            status=True,
            delete_time=0,
        )
        self.account_email_field = CustomerField.objects.create(
            name='账号绑定邮箱',
            field_name='account_bind_email',
            field_type='text',
            relation_enabled=True,
            related_field=self.account_field,
            relation_type='bind',
            status=True,
            delete_time=0,
        )
        self.account_count_field = CustomerField.objects.create(
            name='账号数量',
            field_name='account_count',
            field_type='number',
            relation_enabled=True,
            related_field=self.account_field,
            relation_type='calculate',
            calculation_type='count',
            status=True,
            delete_time=0,
        )
        self.unit_price_field = CustomerField.objects.create(
            name='单价',
            field_name='unit_price',
            field_type='number',
            status=True,
            delete_time=0,
        )
        self.quantity_field = CustomerField.objects.create(
            name='数量',
            field_name='quantity',
            field_type='number',
            status=True,
            delete_time=0,
        )
        self.total_amount_field = CustomerField.objects.create(
            name='总价',
            field_name='total_amount',
            field_type='number',
            relation_enabled=True,
            relation_type='calculate',
            calculation_type='formula',
            formula_expression='{unit_price} * {quantity}',
            status=True,
            delete_time=0,
        )

    def test_customer_field_form_supports_list_field_type(self):
        response = self.client.get(reverse('customer:customer_field_form'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('value="list"', content)
        self.assertIn('列表', content)

    def test_customer_create_form_renders_list_custom_field(self):
        response = self.client.get(reverse('customer:customer_create'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('客户账号', content)
        self.assertIn('data-list-custom-field', content)
        self.assertIn(f'name="custom_field_{self.account_field.id}"', content)

    def test_customer_create_form_renders_related_inputs_for_list_custom_field(self):
        response = self.client.get(reverse('customer:customer_create'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('账号绑定邮箱', content)
        self.assertIn('data-related-child-field', content)
        self.assertIn(f'name="custom_field_{self.account_email_field.id}"', content)

    def test_customer_create_saves_multiple_list_custom_field_values(self):
        response = self.client.post(
            reverse('customer:customer_create'),
            {
                'name': '多账号客户',
                'customer_source': '',
                'grade_id': '',
                'industry_id': '0',
                'services_id': '',
                'province': '',
                'city': '',
                'district': '',
                'town': '',
                'address': '',
                'content': '',
                'market': '',
                'remark': '',
                'tax_bank': '',
                'tax_banksn': '',
                'tax_num': '',
                'tax_mobile': '',
                'tax_address': '',
                'contacts-TOTAL_FORMS': '0',
                'contacts-INITIAL_FORMS': '0',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
                f'custom_field_{self.account_field.id}': ['acct-001', 'acct-002'],
                f'custom_field_{self.account_email_field.id}': ['acct-001@example.com', 'acct-002@example.com'],
            },
            HTTP_USER_AGENT='test-client',
        )

        self.assertEqual(response.status_code, 302)
        customer = Customer.objects.get(name='多账号客户')
        custom_value = CustomerCustomFieldValue.objects.get(
            customer=customer,
            field=self.account_field,
        )
        related_custom_value = CustomerCustomFieldValue.objects.get(
            customer=customer,
            field=self.account_email_field,
        )
        self.assertEqual(custom_value.value, '["acct-001", "acct-002"]')
        self.assertEqual(
            related_custom_value.value,
            '[{"source": "acct-001", "value": "acct-001@example.com"}, {"source": "acct-002", "value": "acct-002@example.com"}]'
        )

    def test_customer_create_calculates_related_custom_field_value(self):
        response = self.client.post(
            reverse('customer:customer_create'),
            {
                'name': '账号数量客户',
                'customer_source': '',
                'grade_id': '',
                'industry_id': '0',
                'services_id': '',
                'province': '',
                'city': '',
                'district': '',
                'town': '',
                'address': '',
                'content': '',
                'market': '',
                'remark': '',
                'tax_bank': '',
                'tax_banksn': '',
                'tax_num': '',
                'tax_mobile': '',
                'tax_address': '',
                'contacts-TOTAL_FORMS': '0',
                'contacts-INITIAL_FORMS': '0',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
                f'custom_field_{self.account_field.id}': ['acct-001', 'acct-002', 'acct-003'],
            },
            HTTP_USER_AGENT='test-client',
        )

        self.assertEqual(response.status_code, 302)
        customer = Customer.objects.get(name='账号数量客户')
        calculated_value = CustomerCustomFieldValue.objects.get(
            customer=customer,
            field=self.account_count_field,
        )
        self.assertEqual(calculated_value.value, '3')

    def test_customer_create_calculates_formula_custom_field_value(self):
        response = self.client.post(
            reverse('customer:customer_create'),
            {
                'name': '公式计算客户',
                'customer_source': '',
                'grade_id': '',
                'industry_id': '0',
                'services_id': '',
                'province': '',
                'city': '',
                'district': '',
                'town': '',
                'address': '',
                'content': '',
                'market': '',
                'remark': '',
                'tax_bank': '',
                'tax_banksn': '',
                'tax_num': '',
                'tax_mobile': '',
                'tax_address': '',
                'contacts-TOTAL_FORMS': '0',
                'contacts-INITIAL_FORMS': '0',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
                f'custom_field_{self.unit_price_field.id}': '12.5',
                f'custom_field_{self.quantity_field.id}': '4',
            },
            HTTP_USER_AGENT='test-client',
        )

        self.assertEqual(response.status_code, 302)
        customer = Customer.objects.get(name='公式计算客户')
        calculated_value = CustomerCustomFieldValue.objects.get(
            customer=customer,
            field=self.total_amount_field,
        )
        self.assertEqual(calculated_value.value, '50')

    def test_customer_create_calculates_multi_node_formula_per_customer(self):
        service_fee_field = CustomerField.objects.create(
            name='服务费',
            field_name='service_fee',
            field_type='number',
            status=True,
            delete_time=0,
        )
        total_with_fee_field = CustomerField.objects.create(
            name='含服务费总价',
            field_name='total_with_fee',
            field_type='number',
            relation_enabled=True,
            relation_type='calculate',
            calculation_type='formula',
            formula_expression='({unit_price} * {quantity}) + {service_fee}',
            status=True,
            delete_time=0,
        )

        response = self.client.post(
            reverse('customer:customer_create'),
            {
                'name': '多节点公式客户',
                'customer_source': '',
                'grade_id': '',
                'industry_id': '0',
                'services_id': '',
                'province': '',
                'city': '',
                'district': '',
                'town': '',
                'address': '',
                'content': '',
                'market': '',
                'remark': '',
                'tax_bank': '',
                'tax_banksn': '',
                'tax_num': '',
                'tax_mobile': '',
                'tax_address': '',
                'contacts-TOTAL_FORMS': '0',
                'contacts-INITIAL_FORMS': '0',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
                f'custom_field_{self.unit_price_field.id}': '12.5',
                f'custom_field_{self.quantity_field.id}': '4',
                f'custom_field_{service_fee_field.id}': '3',
            },
            HTTP_USER_AGENT='test-client',
        )

        self.assertEqual(response.status_code, 302)
        customer = Customer.objects.get(name='多节点公式客户')
        calculated_value = CustomerCustomFieldValue.objects.get(
            customer=customer,
            field=total_with_fee_field,
        )
        self.assertEqual(calculated_value.value, '53')

    def test_customer_detail_displays_list_custom_field_values(self):
        customer = Customer.objects.create(
            name='详情多账号客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        CustomerCustomFieldValue.objects.create(
            customer=customer,
            field=self.account_field,
            value='["acct-A", "acct-B"]',
        )
        CustomerCustomFieldValue.objects.create(
            customer=customer,
            field=self.account_email_field,
            value='[{"source": "acct-A", "value": "acct-a@example.com"}, {"source": "acct-B", "value": "acct-b@example.com"}]',
        )

        response = self.client.get(reverse('customer:customer_detail', args=[customer.id]))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('客户账号', content)
        self.assertIn('acct-A', content)
        self.assertIn('acct-B', content)
        self.assertIn('账号绑定邮箱', content)
        self.assertIn('acct-a@example.com', content)
        self.assertIn('custom-list-linked-group', content)

    def test_customer_detail_uses_compact_custom_field_layout(self):
        template = get_template('customer/customer_detail.html')
        source = template.origin.loader.get_contents(template.origin)

        self.assertIn('custom-field-item--linked', source)
        self.assertIn('align-items: start;', source)
        self.assertIn('grid-column: 1 / -1;', source)

    def test_customer_detail_displays_public_contact_source_fields(self):
        customer = Customer.objects.create(
            name='公开来源详情客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        Contact.objects.create(
            customer=customer,
            contact_person='张伟',
            phone='021-61234567',
            email='sales@xinghe-example.com',
            position='销售经理',
            is_primary=True,
            source_url='https://xinghe-example.com/contact',
            public_purpose='公开商务合作联系',
            source_verification_status='verified',
        )

        response = self.client.get(reverse('customer:customer_detail', args=[customer.id]))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('来源URL', content)
        self.assertIn('https://xinghe-example.com/contact', content)
        self.assertIn('公开业务用途', content)
        self.assertIn('公开商务合作联系', content)
        self.assertIn('来源验证状态', content)
        self.assertIn('verified', content)

    def test_customer_detail_displays_comprehensive_enterprise_profile(self):
        from datetime import date

        from apps.spider.models import EnterpriseProfile

        customer = Customer.objects.create(
            name='企业画像详情客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        EnterpriseProfile.objects.create(
            customer=customer,
            name=customer.name,
            former_names='上海星河软件有限公司',
            unified_credit_code='91310000MA1K3TEST9',
            registration_number='310115000123456',
            organization_code='MA1K3TEST-9',
            taxpayer_number='91310000MA1K3TEST9',
            legal_person='刘强',
            establishment_date=date(2020, 5, 20),
            approval_date=date(2024, 6, 18),
            registration_status='存续',
            enterprise_type='有限责任公司',
            registered_capital='1000万人民币',
            paid_in_capital='600万人民币',
            registered_address='上海市浦东新区张江路100号',
            registration_authority='上海市浦东新区市场监督管理局',
            business_term='2020-05-20 至 2040-05-19',
            source_urls=['https://example.com/company-profile', 'https://example.com/contact'],
            extended_fields={'注销日期': '未注销'},
            operating_address='上海市浦东新区科苑路88号',
            industry_code='I65',
            industry_name='软件和信息技术服务业',
            company_size='100-499人',
            insured_employee_count=186,
            taxpayer_qualification='增值税一般纳税人',
            business_scope='软件开发、数据服务、企业管理咨询',
            website='https://example.com/company-profile',
            filing_domain='example.com',
        )

        response = self.client.get(reverse('customer:customer_detail', args=[customer.id]))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        for expected in (
            '企业全景档案', '统一社会信用代码', '91310000MA1K3TEST9',
            '注册号', '310115000123456', '组织机构代码', 'MA1K3TEST-9',
            '纳税人识别号', '核准日期', '2024年6月18日',
            '法定代表人', '刘强', '注册资本', '1000万人民币',
            '实缴资本', '600万人民币', '成立日期', '2020年5月20日',
            '登记状态', '存续', '企业类型', '有限责任公司',
            '曾用名', '上海星河软件有限公司', '注册地址',
            '上海市浦东新区张江路100号', '经营地址',
            '上海市浦东新区科苑路88号', '国标行业',
            '登记机关', '上海市浦东新区市场监督管理局', '营业期限',
            '2020-05-20 至 2040-05-19',
            '采集来源', 'https://example.com/company-profile',
            '其他公开字段', '字段名称', '字段值', '注销日期', '未注销',
            '软件和信息技术服务业', '企业规模', '100-499人',
            '参保人数', '186', '纳税人资质', '增值税一般纳税人',
            '经营范围', '软件开发、数据服务、企业管理咨询',
            '官网', 'https://example.com/company-profile', '备案主域名',
            'example.com',
        ):
            self.assertIn(expected, content)

    def test_customer_detail_displays_enterprise_public_records(self):
        from datetime import date

        from apps.spider.models import (
            EnterpriseJobPosting,
            EnterpriseKeyPerson,
            EnterpriseProfile,
            EnterprisePublicRecord,
            EnterpriseShareholder,
            EnterpriseTender,
        )

        customer = Customer.objects.create(
            name='企业公开记录详情客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        profile = EnterpriseProfile.objects.create(name=customer.name, customer=customer)
        common = {
            'profile': profile,
            'source_url': 'https://example.com/public-records',
        }
        EnterpriseShareholder.objects.create(
            **common,
            name='上海星河投资合伙企业',
            ownership_ratio=60,
            subscribed_capital='600万人民币',
        )
        EnterpriseKeyPerson.objects.create(
            **common,
            name='刘强',
            position='执行董事',
        )
        EnterpriseJobPosting.objects.create(
            **common,
            title='高级销售经理',
            salary='15-25K',
            location='上海',
        )
        EnterpriseTender.objects.create(
            **common,
            project_name='企业数据平台采购项目',
            purchaser='上海某集团',
            winning_bidder=customer.name,
            amount='1200000.00',
        )
        EnterprisePublicRecord.objects.create(
            **common,
            category='change',
            title='注册资本变更',
            record_date=date(2024, 6, 18),
            status='已核准',
            content='注册资本由500万人民币变更为1000万人民币',
            extra_fields={'变更前': '500万人民币', '变更后': '1000万人民币'},
        )

        response = self.client.get(reverse('customer:customer_detail', args=[customer.id]))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['enterprise_records']['shareholders'].count(), 1)
        self.assertEqual(response.context['enterprise_records']['key_persons'].count(), 1)
        self.assertEqual(response.context['enterprise_records']['job_postings'].count(), 1)
        self.assertEqual(response.context['enterprise_records']['tenders'].count(), 1)
        self.assertEqual(response.context['enterprise_records']['public_records'].count(), 1)
        self.assertIn('enterprise-records-scroll', content)
        for expected in (
            '股东信息', '上海星河投资合伙企业', '60%', '认缴出资',
            '主要人员', '刘强', '执行董事', '招聘信息', '高级销售经理',
            '15-25K', '上海', '招投标记录', '企业数据平台采购项目',
            '1200000.00', '更多公开记录', '工商变更', '注册资本变更',
            '2024-06-18', '已核准', '注册资本由500万人民币变更为1000万人民币',
        ):
            self.assertIn(expected, content)

    def test_customer_detail_displays_website_filing_and_resolution_tables(self):
        from datetime import date, datetime
        from django.utils.html import escape

        from apps.spider.models import (
            EnterpriseAnnualReport,
            EnterpriseAppStoreListing,
            EnterpriseFiling,
            EnterpriseFilingExtraField,
            EnterpriseLegalRisk,
            EnterprisePatent,
            EnterpriseProfile,
            EnterprisePublicChannel,
            EnterpriseRelationship,
            EnterpriseSoftwareCopyright,
            EnterpriseTrademark,
            EnterpriseWebAsset,
            EnterpriseWebsiteResolution,
        )

        customer = Customer.objects.create(
            name='网站资产详情客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        profile = EnterpriseProfile.objects.create(name=customer.name, customer=customer)
        common = {
            'profile': profile,
            'source_url': 'https://example.com/company-profile',
        }
        current_filing = EnterpriseFiling.objects.create(
            **common,
            website_name='星河科技官网',
            domain='xinghe-example.com',
            filing_number='沪ICP备20260001号',
            filing_subject=customer.name,
            subject_type='企业',
            responsible_person='张伟',
            responsible_phone='02161234567',
            responsible_email='sales@example.com',
            first_filed_date=date(2020, 6, 1),
            review_date=date(2026, 6, 20),
            is_current=True,
            change_type='新增备案',
            status='正常',
        )
        EnterpriseFilingExtraField.objects.create(
            filing=current_filing,
            name='接入服务商',
            value='阿里云',
        )
        EnterpriseFiling.objects.create(
            **common,
            website_name='星河科技旧官网',
            domain='old-xinghe-example.com',
            filing_number='沪ICP备20190001号',
            filing_subject='上海星河软件有限公司',
            responsible_person='李明',
            expiry_date=date(2025, 12, 31),
            is_current=False,
            change_type='注销备案',
            status='注销',
        )
        EnterpriseWebsiteResolution.objects.create(
            **common,
            domain='xinghe-example.com',
            ip_address='203.0.113.10',
            ip_version='IPv4',
            operator='中国电信',
            country='中国',
            province='上海市',
            city='上海市',
            is_current=True,
            resolved_at=datetime(2026, 7, 23, 10, 0),
        )
        EnterpriseWebsiteResolution.objects.create(
            **common,
            domain='xinghe-example.com',
            ip_address='2001:db8::10',
            ip_version='IPv6',
            operator='中国电信',
            country='中国',
            is_current=True,
            resolved_at=datetime(2026, 7, 23, 10, 0),
        )
        EnterpriseSoftwareCopyright.objects.create(
            **common,
            name='星河企业数据平台软件',
            version='V3.2',
            registration_number='2026SR0123456',
            status='有效',
        )
        EnterprisePatent.objects.create(
            **common,
            name='一种企业数据处理方法',
            application_number='CN202610123456.7',
            legal_status='审查中',
        )
        EnterpriseTrademark.objects.create(
            **common,
            name='星河数据',
            registration_number='76543210',
            status='注册',
        )
        EnterpriseAppStoreListing.objects.create(
            **common,
            name='星河数据',
            package_id='com.xinghe.data',
            platform='Android',
            marketplace='华为应用市场',
            status='上架',
        )
        EnterpriseRelationship.objects.create(
            **common,
            relationship_type='investment',
            name='上海星河数据服务有限公司',
            unified_credit_code='91310000MA2RELATION1',
            ownership_ratio=80,
            invested_amount='800万人民币',
            status='存续',
        )
        EnterpriseAnnualReport.objects.create(
            **common,
            report_year=2025,
            assets='5000万人民币',
            revenue='3200万人民币',
            profit='600万人民币',
            social_security_count=186,
            status='已公示',
        )
        EnterpriseLegalRisk.objects.create(
            **common,
            risk_type='执行风险',
            title='企业执行案件',
            case_number='沪0115执123号',
            court='上海市浦东新区人民法院',
            amount='100000元',
            status='执行中',
        )
        EnterpriseWebAsset.objects.create(
            **common,
            asset_type='ssl',
            name='xinghe-example.com SSL',
            domain='xinghe-example.com',
            certificate_issuer="Let's Encrypt",
            technology='Nginx, Django',
            status='有效',
        )
        EnterprisePublicChannel.objects.create(
            **common,
            channel_type='official-account',
            platform='微信公众号',
            name='星河数据服务',
            account_id='gh_xinghe_data',
            followers='10万+',
            verified=True,
            status='运营中',
        )

        response = self.client.get(reverse('customer:customer_detail', args=[customer.id]))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        records = response.context['enterprise_records']
        self.assertEqual(records['current_filings'].count(), 1)
        self.assertEqual(records['historical_filings'].count(), 1)
        self.assertEqual(records['website_resolutions'].count(), 2)
        self.assertEqual(records['relationships'].count(), 1)
        self.assertEqual(records['annual_reports'].count(), 1)
        self.assertEqual(records['legal_risks'].count(), 1)
        self.assertEqual(records['web_assets'].count(), 1)
        self.assertEqual(records['public_channels'].count(), 1)
        for expected in (
            '当前网站备案', '沪ICP备20260001号', '张伟', '02161234567',
            'sales@example.com', '接入服务商', '阿里云', '历史备案网站',
            'old-xinghe-example.com',
            '网站解析 IP', '203.0.113.10', '2001:db8::10', '中国电信',
            '软件著作权', '2026SR0123456', '专利', 'CN202610123456.7',
            '商标', '76543210', 'App 应用市场', 'com.xinghe.data',
            '华为应用市场', '企业关系与股权穿透', '上海星河数据服务有限公司',
            '企业年报与财税公开信息', '3200万人民币', '司法与信用风险',
            '沪0115执123号', '网站技术资产', "Let's Encrypt", 'Nginx, Django',
            '企业公开渠道', '微信公众号', 'gh_xinghe_data', '10万+',
        ):
            self.assertIn(escape(expected), content)

    def test_customer_detail_loads_finance_invoice_and_income_records(self):
        import time

        from django.utils import timezone
        from apps.customer.models import CustomerInvoice
        from apps.finance.models import Income, Invoice as FinanceInvoice

        customer = Customer.objects.create(
            name='财务详情客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        CustomerInvoice.objects.create(
            customer=customer,
            invoice_number='CUST-INV-DETAIL-001',
            amount=100,
            tax_amount=13,
            invoice_date=timezone.now().date(),
            create_user=self.user,
            delete_time=0,
        )
        finance_invoice = FinanceInvoice.objects.create(
            id=9001,
            code='FIN-INV-DETAIL-001',
            customer_id=customer.id,
            amount=200,
            create_time=int(time.time()),
            open_status=1,
        )
        Income.objects.create(
            invoice_id=finance_invoice.id,
            amount=80,
            income_date=timezone.now(),
            create_time=int(time.time()),
        )

        with patch('apps.customer.views.logger.error') as mock_logger_error:
            response = self.client.get(reverse('customer:customer_detail', args=[customer.id]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['invoices'])
        self.assertTrue(response.context['financial_records'])
        self.assertFalse(
            any('获取发票记录失败' in str(call.args[0]) for call in mock_logger_error.call_args_list)
        )
        invoice_codes = {
            getattr(invoice, 'invoice_number', None) or getattr(invoice, 'code', None)
            for invoice in response.context['invoices']
        }
        self.assertIn('CUST-INV-DETAIL-001', invoice_codes)
        self.assertIn('FIN-INV-DETAIL-001', invoice_codes)
        self.assertTrue(
            any(record['type'] == 'income' for record in response.context['financial_records'])
        )

    def test_customer_list_exposes_list_custom_field_values(self):
        customer = Customer.objects.create(
            name='列表多账号客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        CustomerCustomFieldValue.objects.create(
            customer=customer,
            field=self.account_field,
            value='["acct-X", "acct-Y"]',
        )

        page_response = self.client.get(reverse('customer:customer_list'))
        list_response = self.client.get(reverse('customer:customer_list_data'))
        page_content = page_response.content.decode()
        payload = list_response.json()

        self.assertEqual(page_response.status_code, 200)
        self.assertIn("title: '客户账号'", page_content)
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['data'][0][f'custom_{self.account_field.id}'], 'acct-X、acct-Y')

    def test_legacy_column_preference_includes_custom_list_display_field(self):
        from apps.user.models import SystemConfiguration

        SystemConfiguration.objects.create(
            key=f'customer_list_columns_user_{self.user.id}',
            value=json.dumps(['id', 'name', 'contact_name']),
            is_active=True,
        )

        response = self.client.get(reverse('customer:customer_list'))
        settings_data = response.context['customer_column_settings']

        self.assertEqual(response.status_code, 200)
        self.assertIn(f'custom_{self.account_field.id}', settings_data['visible_keys'])
        self.assertIn(
            f'custom_{self.account_field.id}',
            response.context['customer_visible_column_keys_json'],
        )

    def test_saved_column_preference_keeps_explicitly_hidden_custom_field_hidden(self):
        response = self.client.post(
            reverse('customer:customer_list_column_settings_save'),
            {'visible_columns': json.dumps(['id', 'name', 'contact_name'])},
        )
        self.assertEqual(response.json()['code'], 0)

        new_field = CustomerField.objects.create(
            name='渠道',
            field_name='channel',
            field_type='text',
            is_list_display=True,
            status=True,
            delete_time=0,
        )

        response = self.client.get(reverse('customer:customer_list'))
        visible_keys = response.context['customer_column_settings']['visible_keys']

        self.assertNotIn(f'custom_{self.account_field.id}', visible_keys)
        self.assertIn(f'custom_{new_field.id}', visible_keys)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerIndustryFieldTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-industry-user',
            email='customer-industry@example.com',
            password='password123',
            name='客户行业字段测试员',
        )
        self.client.force_login(self.user)

    def test_customer_create_form_renders_industry_select_choices(self):
        response = self.client.get(reverse('customer:customer_create'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('name="industry_id"', content)
        self.assertIn('<select', content)
        self.assertIn('请选择所属行业', content)
        self.assertIn(CUSTOMER_INDUSTRY_CHOICES[1], content)

    def test_customer_create_saves_selected_industry_choice(self):
        response = self.client.post(
            reverse('customer:customer_create'),
            {
                'name': '行业客户',
                'customer_source': '',
                'grade_id': '',
                'industry_id': '3',
                'services_id': '',
                'province': '',
                'city': '',
                'district': '',
                'town': '',
                'address': '',
                'content': '',
                'market': '',
                'remark': '',
                'tax_bank': '',
                'tax_banksn': '',
                'tax_num': '',
                'tax_mobile': '',
                'tax_address': '',
                'contacts-TOTAL_FORMS': '0',
                'contacts-INITIAL_FORMS': '0',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
            },
            HTTP_USER_AGENT='test-client',
        )

        self.assertEqual(response.status_code, 302)
        customer = Customer.objects.get(name='行业客户')
        self.assertEqual(customer.industry_id, 3)

    def test_customer_detail_displays_industry_label_instead_of_id(self):
        customer = Customer.objects.create(
            name='行业展示客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
            industry_id=4,
        )

        response = self.client.get(reverse('customer:customer_detail', args=[customer.id]))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn(CUSTOMER_INDUSTRY_CHOICES[4], content)
        self.assertNotIn('<td>4</td>', content)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerStatusDisplayTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-status-user',
            email='customer-status@example.com',
            password='password123',
            name='客户状态测试员',
        )
        self.client.force_login(self.user)

    def test_customer_create_form_does_not_render_empty_customer_status_field(self):
        response = self.client.get(reverse('customer:customer_create'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('客户状态', content)

    def test_customer_detail_displays_meaningful_customer_status(self):
        customer = Customer.objects.create(
            name='状态展示客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )

        response = self.client.get(reverse('customer:customer_detail', args=[customer.id]))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('个人客户', content)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerSipCallTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-sip-user',
            email='customer-sip@example.com',
            password='password123',
            name='客户拨号测试员',
            sip_account='1001',
            sip_password='secret',
        )
        self.client.force_login(self.user)

    def test_sip_call_ignores_environment_proxy_settings(self):
        class SipResponse:
            text = '100'

        def fake_request(session, method, url, **kwargs):
            self.assertFalse(session.trust_env)
            self.assertEqual(method, 'GET')
            self.assertEqual(url, 'http://192.168.1.200:9078')
            self.assertEqual(kwargs['params']['Exten'], '1001')
            self.assertEqual(kwargs['params']['phone'], '14737363737')
            return SipResponse()

        proxy_env = {
            'HTTP_PROXY': 'http://127.0.0.1:1080',
            'HTTPS_PROXY': 'http://127.0.0.1:1080',
            'ALL_PROXY': 'http://127.0.0.1:1080',
        }

        with patch.dict(os.environ, proxy_env), patch(
            'requests.sessions.Session.request',
            autospec=True,
            side_effect=fake_request,
        ):
            response = self.client.post(
                reverse('customer:sip_call'),
                {'phone': '14737363737', 'customer_name': '测试客户'},
            )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['msg'], '呼叫成功')
        call_record = CallRecord.objects.get()
        self.assertEqual(call_record.phone, '14737363737')
        self.assertEqual(call_record.status, 3)

    def test_call_status_update_ignores_environment_proxy_settings(self):
        CallRecord.objects.create(
            create_user=self.user,
            phone='14737363737',
            customer_name='测试客户',
            status=1,
            flow_id='flow-1',
        )

        class SipResponse:
            text = '[]'

        def fake_request(session, method, url, **kwargs):
            self.assertFalse(session.trust_env)
            self.assertEqual(method, 'GET')
            self.assertEqual(url, 'http://192.168.1.200:9078')
            self.assertEqual(kwargs['params']['op'], 'outlist')
            self.assertEqual(kwargs['params']['WorkerID'], '1001')
            return SipResponse()

        proxy_env = {
            'HTTP_PROXY': 'http://127.0.0.1:1080',
            'HTTPS_PROXY': 'http://127.0.0.1:1080',
            'ALL_PROXY': 'http://127.0.0.1:1080',
        }

        with patch.dict(os.environ, proxy_env), patch(
            'requests.sessions.Session.request',
            autospec=True,
            side_effect=fake_request,
        ):
            response = self.client.get(reverse('customer:update_call_status'))

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['updated_count'], 0)

    def test_sip_call_returns_actionable_message_when_server_refuses_connection(self):
        def fake_request(session, method, url, **kwargs):
            raise ConnectionError('[WinError 10061] 由于目标计算机积极拒绝，无法连接。')

        with patch(
            'requests.sessions.Session.request',
            autospec=True,
            side_effect=fake_request,
        ):
            response = self.client.post(
                reverse('customer:sip_call'),
                {'phone': '14737363737', 'customer_name': '测试客户'},
            )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 1)
        self.assertIn('SIP服务器连接失败', payload['msg'])
        self.assertIn('http://192.168.1.200:9078', payload['msg'])
        self.assertIn('LYCC/SIP服务已启动', payload['msg'])
        call_record = CallRecord.objects.get()
        self.assertEqual(call_record.status, 2)

    def test_call_status_update_uses_configured_sip_server_url(self):
        CallRecord.objects.create(
            create_user=self.user,
            phone='14737363737',
            customer_name='测试客户',
            status=1,
            flow_id='flow-1',
        )

        class SipResponse:
            text = '[]'

        def fake_request(session, method, url, **kwargs):
            self.assertEqual(url, 'http://10.0.0.8:9999')
            return SipResponse()

        with patch('apps.customer.views.config_service.get_config', return_value='http://10.0.0.8:9999/'), patch(
            'requests.sessions.Session.request',
            autospec=True,
            side_effect=fake_request,
        ):
            response = self.client.get(reverse('customer:update_call_status'))

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)

    def test_call_status_update_returns_actionable_message_when_server_refuses_connection(self):
        CallRecord.objects.create(
            create_user=self.user,
            phone='14737363737',
            customer_name='测试客户',
            status=1,
            flow_id='flow-1',
        )

        def fake_request(session, method, url, **kwargs):
            raise ConnectionError('[WinError 10061] 由于目标计算机积极拒绝，无法连接。')

        with patch(
            'requests.sessions.Session.request',
            autospec=True,
            side_effect=fake_request,
        ):
            response = self.client.get(reverse('customer:update_call_status'))

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 1)
        self.assertIn('SIP服务器连接失败', payload['msg'])
        self.assertIn('http://192.168.1.200:9078', payload['msg'])


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerOrderUpdateTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-order-update-user',
            email='customer-order-update@example.com',
            password='password123',
            name='订单编辑测试员',
        )
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(
            name='订单编辑客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.order = CustomerOrder.objects.create(
            customer=self.customer,
            order_number='ORD-UPDATE-001',
            product_name='原始产品',
            amount='1200.00',
            order_date='2026-07-02',
            status='pending',
            create_user=self.user,
            delete_time=0,
        )

    def test_ajax_order_update_preserves_customer_and_returns_success_json(self):
        response = self.client.post(
            reverse('customer:customer_order_edit', args=[self.order.id]),
            {
                'order_number': self.order.order_number,
                'product_name': '更新后的产品',
                'amount': '1288.50',
                'order_date': '2026-07-03',
                'status': 'delivered',
                'description': '更新说明',
                'remark': '更新备注',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'].split(';', 1)[0], 'application/json')
        self.assertEqual(response.json()['status'], 'success')
        self.order.refresh_from_db()
        self.assertEqual(self.order.customer_id, self.customer.id)
        self.assertEqual(self.order.product_name, '更新后的产品')
        self.assertEqual(str(self.order.amount), '1288.50')
        self.assertEqual(self.order.status, 'delivered')


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerOrderExpiryReminderTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='order-expiry-owner',
            email='owner@example.com',
            password='password123',
            name='订单归属员工',
        )
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(
            name='订单到期客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.contact = Contact.objects.create(
            customer=self.customer,
            contact_person='客户联系人',
            phone='13800138000',
            email='customer@example.com',
            is_primary=True,
        )

    def create_order(self, *, number, expiry_date, channels=None):
        return CustomerOrder.objects.create(
            customer=self.customer,
            order_number=number,
            product_name='续费服务',
            amount='1200.00',
            order_date=expiry_date - timedelta(days=30),
            expiry_date=expiry_date,
            remind_before_days=7,
            reminder_channels=channels or [],
            status='processing',
            create_user=self.user,
            delete_time=0,
        )

    def test_due_reminder_notifies_owner_once(self):
        from apps.customer.crm.customer_success import process_order_expiry_reminders

        today = date(2026, 10, 9)
        order = self.create_order(number='EXPIRY-001', expiry_date=today + timedelta(days=7))

        first = process_order_expiry_reminders(as_of=today)
        second = process_order_expiry_reminders(as_of=today)

        self.assertEqual(first['accepted'], 1)
        self.assertEqual(second['attempted'], 0)
        reminder = CustomerOrderReminder.objects.get(order=order, channel='employee')
        self.assertEqual(reminder.status, 'accepted')
        self.assertTrue(reminder.provider_message_id.startswith('message:'))

    def test_expired_order_notifies_owner_and_customer_opt_out_is_suppressed(self):
        from apps.crm.models import ContactChannelPreference
        from apps.customer.crm.customer_success import process_order_expiry_reminders

        today = date(2026, 10, 9)
        upcoming = self.create_order(
            number='EXPIRY-EMAIL',
            expiry_date=today + timedelta(days=7),
            channels=['email'],
        )
        expired = self.create_order(number='EXPIRY-OLD', expiry_date=today - timedelta(days=1))
        ContactChannelPreference.objects.create(
            contact=self.contact,
            channel='email',
            status='opted_out',
            reason='客户退订',
            changed_by=self.user,
        )

        result = process_order_expiry_reminders(as_of=today)

        self.assertEqual(result['accepted'], 2)
        self.assertEqual(result['suppressed'], 1)
        self.assertEqual(
            CustomerOrderReminder.objects.get(order=upcoming, channel='email').status,
            'suppressed',
        )
        self.assertEqual(
            CustomerOrderReminder.objects.get(order=expired, trigger='expired').status,
            'accepted',
        )

    def test_list_filters_upcoming_and_recently_expired_orders(self):
        now = timezone.now()
        today = timezone.localdate(now) if timezone.is_aware(now) else now.date()
        upcoming = self.create_order(number='EXPIRY-SOON', expiry_date=today + timedelta(days=5))
        self.create_order(number='EXPIRY-LATER', expiry_date=today + timedelta(days=40))

        response = self.client.get(
            reverse('customer:customer_order_list_data'),
            {'expiry_scope': 'expiring_7'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 1)
        self.assertEqual(response.json()['data'][0]['id'], upcoming.id)
        self.assertEqual(response.json()['data'][0]['days_remaining'], 5)

    def test_order_create_saves_expiry_settings_and_rejects_invalid_date(self):
        valid = self.client.post(
            reverse('customer:customer_order_create'),
            {
                'customer_id': self.customer.id,
                'order_number': 'EXPIRY-CREATE',
                'product_name': '服务',
                'amount': '100.00',
                'order_date': '2026-10-01',
                'expiry_date': '2026-12-31',
                'remind_before_days': '15',
                'reminder_channels': ['email', 'sms'],
                'status': 'confirmed',
                'order_type': 'sales',
            },
        )
        invalid = self.client.post(
            reverse('customer:customer_order_create'),
            {
                'customer_id': self.customer.id,
                'order_number': 'EXPIRY-INVALID',
                'product_name': '服务',
                'amount': '100.00',
                'order_date': '2026-10-01',
                'expiry_date': '2026-09-30',
                'remind_before_days': '7',
                'status': 'confirmed',
                'order_type': 'sales',
            },
        )

        self.assertEqual(valid.json()['status'], 'success')
        order = CustomerOrder.objects.get(order_number='EXPIRY-CREATE')
        self.assertEqual(order.expiry_date, date(2026, 12, 31))
        self.assertEqual(order.remind_before_days, 15)
        self.assertEqual(order.reminder_channels, ['email', 'sms'])
        self.assertEqual(invalid.json()['status'], 'error')
        self.assertFalse(CustomerOrder.objects.filter(order_number='EXPIRY-INVALID').exists())

    def test_legacy_order_update_preserves_reminder_settings(self):
        order = self.create_order(
            number='EXPIRY-LEGACY-EDIT',
            expiry_date=date(2026, 12, 31),
            channels=['email'],
        )
        order.remind_before_days = 30
        order.save(update_fields=['remind_before_days'])

        response = self.client.post(
            reverse('customer:customer_order_edit', args=[order.id]),
            {
                'order_number': order.order_number,
                'product_name': order.product_name,
                'amount': str(order.amount),
                'order_date': order.order_date.isoformat(),
                'status': order.status,
                'order_type': order.order_type,
                'description': '',
                'remark': '',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.expiry_date, date(2026, 12, 31))
        self.assertEqual(order.remind_before_days, 30)
        self.assertEqual(order.reminder_channels, ['email'])

    @patch('apps.finance.services.FinanceLinkageService.ensure_customer_order_account')
    def test_order_csv_import_uses_visible_customer_and_reports_row_errors(self, ensure_account):
        csv_content = (
            'order_number,customer_name,product_name,amount,order_date,order_type,status\n'
            'IMPORT-001,订单到期客户,续费服务,1200.00,2026-11-06,sales,confirmed\n'
            'IMPORT-002,不存在客户,续费服务,1200.00,2026-11-06,sales,confirmed\n'
        )
        response = self.client.post(
            reverse('customer:customer_order_batch_import'),
            {'file': SimpleUploadedFile('orders.csv', csv_content.encode('utf-8'), content_type='text/csv')},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['imported'], 1)
        self.assertEqual(response.json()['failed'], 1)
        self.assertEqual(response.json()['errors'][0]['row'], 3)
        order = CustomerOrder.objects.get(order_number='IMPORT-001')
        self.assertEqual(order.customer_id, self.customer.id)
        self.assertEqual(order.status, 'confirmed')
        ensure_account.assert_called_once_with(order)

    def test_order_csv_import_rejects_missing_required_columns(self):
        response = self.client.post(
            reverse('customer:customer_order_batch_import'),
            {'file': SimpleUploadedFile('orders.csv', b'customer_name,product_name\n', content_type='text/csv')},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('order_number', response.json()['message'])


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerOrderFinanceLinkageTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-order-finance-user',
            email='customer-order-finance@example.com',
            password='password123',
            name='订单财务联动测试员',
        )
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(
            name='订单财务客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.supplier = Supplier.objects.create(
            name='订单财务供应商',
            code='SUP-ORDER-FINANCE',
            contact_person='采购联系人',
            contact_phone='13800000000',
            is_active=True,
        )

    def post_order(self, **overrides):
        data = {
            'customer_id': str(self.customer.id),
            'order_number': 'ORD-FINANCE-001',
            'product_name': '订单联动产品',
            'amount': '1888.00',
            'order_date': '2026-09-01',
            'status': 'confirmed',
            'order_type': 'sales',
            'description': '',
            'remark': '',
        }
        data.update(overrides)
        return self.client.post(
            reverse('customer:customer_order_create'),
            data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

    def test_sales_order_creates_and_updates_one_receivable(self):
        response = self.post_order()

        self.assertEqual(response.status_code, 200)
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-001')
        receivable = AccountsReceivable.objects.get(order_id=order.id)
        self.assertEqual(order.order_type, 'sales')
        self.assertEqual(receivable.customer_id, self.customer.id)
        self.assertEqual(receivable.amount, Decimal('1888.00'))
        self.assertEqual(receivable.due_date, date(2026, 10, 1))

        response = self.client.post(
            reverse('customer:customer_order_edit', args=[order.id]),
            {
                'order_number': order.order_number,
                'product_name': order.product_name,
                'amount': '2000.00',
                'order_date': '2026-09-02',
                'status': 'confirmed',
                'order_type': 'sales',
                'description': '',
                'remark': '',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(AccountsReceivable.objects.filter(order_id=order.id).count(), 1)
        receivable.refresh_from_db()
        self.assertEqual(receivable.amount, Decimal('2000.00'))
        self.assertEqual(receivable.due_date, date(2026, 10, 2))

    def test_purchase_order_creates_payable_for_selected_supplier(self):
        response = self.post_order(
            order_number='ORD-FINANCE-PURCHASE-001',
            order_type='purchase',
            supplier_id=str(self.supplier.id),
        )

        self.assertEqual(response.status_code, 200)
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-PURCHASE-001')
        payable = AccountsPayable.objects.get(order_id=order.id)
        self.assertEqual(order.order_type, 'purchase')
        self.assertEqual(payable.supplier_id, self.supplier.id)
        self.assertEqual(payable.amount, Decimal('1888.00'))
        self.assertEqual(payable.due_date, date(2026, 10, 1))

    def test_purchase_order_requires_supplier(self):
        response = self.post_order(
            order_number='ORD-FINANCE-MISSING-SUPPLIER',
            order_type='purchase',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'error')
        self.assertFalse(CustomerOrder.objects.filter(
            order_number='ORD-FINANCE-MISSING-SUPPLIER'
        ).exists())

    def test_sales_order_income_updates_receivable_and_delete_recalculates(self):
        self.post_order()
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-001')

        income = IncomeService.create_income({
            'order_id': order.id,
            'amount': '600.00',
            'income_date': '2026-09-02',
            'remark': '订单回款',
        })

        receivable = AccountsReceivable.objects.get(order_id=order.id)
        self.assertEqual(receivable.received_amount, Decimal('600.00'))
        self.assertEqual(receivable.status, 'partial')

        IncomeService.delete_income(income)
        receivable.refresh_from_db()
        self.assertEqual(receivable.received_amount, Decimal('0.00'))
        self.assertEqual(receivable.status, 'pending')

    def test_purchase_order_payment_updates_payable_and_delete_recalculates(self):
        self.post_order(
            order_number='ORD-FINANCE-PURCHASE-002',
            order_type='purchase',
            supplier_id=str(self.supplier.id),
        )
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-PURCHASE-002')

        payment = PaymentService.create_payment({
            'order_id': order.id,
            'amount': '700.00',
            'payment_date': '2026-09-02',
            'remark': '订单付款',
        }, self.user)

        payable = AccountsPayable.objects.get(order_id=order.id)
        self.assertEqual(payable.paid_amount, Decimal('700.00'))
        self.assertEqual(payable.status, 'partial')

        payment.delete()
        from apps.finance.services import FinanceLinkageService

        FinanceLinkageService.apply_payment_to_order(Payment(order_id=order.id))
        payable.refresh_from_db()
        self.assertEqual(payable.paid_amount, Decimal('0.00'))
        self.assertEqual(payable.status, 'pending')

    def test_sales_order_creation_can_record_partial_initial_income(self):
        response = self.post_order(
            order_number='ORD-FINANCE-INITIAL-PARTIAL',
            settlement_status='partial',
            settlement_amount='600.00',
            settlement_date='2026-09-03',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'success')
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-INITIAL-PARTIAL')
        self.assertEqual(Income.objects.filter(order_id=order.id).count(), 1)
        self.assertEqual(
            Income.objects.get(order_id=order.id).amount,
            Decimal('600.00'),
        )
        self.assertEqual(
            AccountsReceivable.objects.get(order_id=order.id).status,
            'partial',
        )

    def test_order_creation_rejects_invalid_initial_settlement_amount(self):
        response = self.post_order(
            order_number='ORD-FINANCE-INITIAL-INVALID',
            settlement_status='partial',
            settlement_amount='1888.00',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'error')
        self.assertFalse(
            CustomerOrder.objects.filter(order_number='ORD-FINANCE-INITIAL-INVALID').exists()
        )

    def test_purchase_order_creation_can_record_full_initial_payment(self):
        response = self.post_order(
            order_number='ORD-FINANCE-INITIAL-FULL-PAYMENT',
            order_type='purchase',
            supplier_id=str(self.supplier.id),
            settlement_status='settled',
            settlement_date='2026-09-04',
        )

        self.assertEqual(response.status_code, 200)
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-INITIAL-FULL-PAYMENT')
        self.assertEqual(Payment.objects.filter(order_id=order.id).count(), 1)
        self.assertEqual(
            Payment.objects.get(order_id=order.id).amount,
            Decimal('1888.00'),
        )
        self.assertEqual(
            AccountsPayable.objects.get(order_id=order.id).status,
            'settled',
        )

    def test_order_payment_endpoint_writes_the_correct_finance_record(self):
        self.post_order()
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-001')

        response = self.client.post(
            reverse('customer:customer_order_payment', args=[order.id]),
            {
                'amount': '300.00',
                'payment_method': 'bank',
                'payment_date': '2026-09-03',
                'remark': '页面收款',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'success')
        self.assertEqual(Income.objects.filter(order_id=order.id).count(), 1)
        self.assertEqual(
            AccountsReceivable.objects.get(order_id=order.id).received_amount,
            Decimal('300.00'),
        )

    def test_pending_settlement_does_not_create_money_records(self):
        response = self.post_order(settlement_status='pending')
        self.assertEqual(response.json()['status'], 'success')
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-001')
        self.assertFalse(Income.objects.filter(order_id=order.id).exists())
        self.assertFalse(Payment.objects.filter(order_id=order.id).exists())

    def test_initial_settlement_uses_finance_balance_and_prevents_duplicate_receipt(self):
        response = self.post_order(settlement_status='settled', settlement_date='2026-09-04')
        self.assertEqual(response.json()['status'], 'success')
        order = CustomerOrder.objects.get(order_number='ORD-FINANCE-001')
        income = Income.objects.get(order_id=order.id)
        self.assertEqual(income.income_date.date(), date(2026, 9, 4))
        self.assertEqual(AccountsReceivable.objects.get(order_id=order.id).received_amount, order.amount)
        with self.assertRaisesMessage(ValueError, '剩余应收'):
            IncomeService.create_income({'order_id': order.id, 'amount': '1'})
        self.assertEqual(Income.objects.filter(order_id=order.id).count(), 1)

    def test_invalid_settlement_inputs_leave_no_order_or_account(self):
        for payload in (
            {'amount': 'NaN'}, {'amount': 'Infinity'}, {'amount': '1.001'},
            {'settlement_status': 'partial', 'settlement_amount': '-1'},
            {'settlement_status': 'partial', 'settlement_amount': '0'},
            {'settlement_status': 'partial', 'settlement_amount': 'NaN'},
            {'settlement_status': 'pending', 'settlement_amount': '5'},
            {'settlement_status': 'invalid'}, {'settlement_date': 'not-a-date'},
            {'settlement_status': 'settled', 'status': 'cancelled'},
            {'status': 'invalid'},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.post_order(**payload).json()['status'], 'error')
                self.assertFalse(CustomerOrder.objects.exists())
                self.assertFalse(AccountsReceivable.objects.exists())

    def test_settlement_failure_rolls_back_order_account_and_income(self):
        from apps.finance.services import BankTransactionService

        with patch.object(BankTransactionService, 'create_for_income', side_effect=ValueError('入账失败')):
            response = self.post_order(settlement_status='settled')
        self.assertEqual(response.json()['status'], 'error')
        self.assertFalse(CustomerOrder.objects.exists())
        self.assertFalse(AccountsReceivable.objects.exists())
        self.assertFalse(Income.objects.exists())

    def test_create_entry_loads_scoped_customers_and_available_products(self):
        from apps.contract.models import Product, ProductCategory

        category = ProductCategory.objects.create(name='可用分类', code='ORDER-CREATE')
        product = Product.objects.create(name='可用产品', price=100, category=category)
        Product.objects.create(name='已删除产品', price=100, category=category, delete_time=timezone.now())
        outsider = Admin.objects.create_user(username='other-order-owner', password='password123')
        hidden = Customer.objects.create(name='其他员工客户', belong_uid=outsider.id, admin_id=outsider.id)
        response = self.client.get(reverse('customer:customer_order_create'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.customer, response.context['customers'])
        self.assertNotIn(hidden, response.context['customers'])
        self.assertContains(response, product.name)
        self.assertNotContains(response, '已删除产品')
        self.assertTrue(response.context['default_order_number'])


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerPopupSubmissionTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-popup-user',
            email='customer-popup@example.com',
            password='password123',
            name='客户弹窗测试员',
        )
        self.client.force_login(self.user)

    def customer_form_data(self, name):
        return {
            'name': name,
            'customer_source': '',
            'grade_id': '',
            'industry_id': '0',
            'services_id': '',
            'province': '',
            'city': '',
            'district': '',
            'town': '',
            'address': '',
            'content': '',
            'market': '',
            'remark': '',
            'tax_bank': '',
            'tax_banksn': '',
            'tax_num': '',
            'tax_mobile': '',
            'tax_address': '',
            'contacts-TOTAL_FORMS': '0',
            'contacts-INITIAL_FORMS': '0',
            'contacts-MIN_NUM_FORMS': '0',
            'contacts-MAX_NUM_FORMS': '1000',
        }

    def test_customer_create_returns_json_for_popup_submission(self):
        response = self.client.post(
            reverse('customer:customer_create'),
            self.customer_form_data('弹窗新建客户'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_USER_AGENT='test-client',
        )
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['data']['customer_id'], Customer.objects.get(name='弹窗新建客户').id)

    def test_customer_update_returns_json_for_popup_submission(self):
        customer = Customer.objects.create(
            name='弹窗编辑前客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        response = self.client.post(
            reverse('customer:customer_edit', args=[customer.id]),
            self.customer_form_data('弹窗编辑后客户'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_USER_AGENT='test-client',
        )
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        customer.refresh_from_db()
        self.assertEqual(customer.name, '弹窗编辑后客户')

    def test_follow_record_create_accepts_detail_popup_submission(self):
        customer = Customer.objects.create(
            name='跟进弹窗客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        response = self.client.post(
            reverse('customer:follow_record_create'),
            {
                'customer_id': str(customer.id),
                'follow_type': 'other',
                'content': '确认报价范围和下次沟通安排',
            },
        )
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['status'], 'success')
        self.assertTrue(
            FollowRecord.objects.filter(
                customer=customer,
                content='确认报价范围和下次沟通安排',
                follow_user=self.user,
            ).exists()
        )

    def test_follow_record_form_loads_a_jquery_instance_for_submission(self):
        template = get_template('customer/follow_record_form.html')
        content = template.origin.loader.get_contents(template.origin)

        self.assertIn("'jquery'", content)
        self.assertIn('var $ = layui.$ || layui.jquery;', content)

    def test_follow_record_edit_form_loads_custom_fields(self):
        customer = Customer.objects.create(
            name='跟进编辑客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        record = FollowRecord.objects.create(
            customer=customer,
            follow_type='other',
            content='待编辑跟进内容',
            follow_user=self.user,
        )
        field = FollowField.objects.create(
            name='预算范围',
            field_name='budget_range',
            field_type='text',
            is_required=False,
            is_active=True,
        )

        response = self.client.get(reverse('customer:follow_record_edit', args=[record.id]))

        self.assertEqual(response.status_code, 200)
        self.assertIn(field, response.context['follow_fields'])
        self.assertIn('预算范围', response.content.decode())


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerDuplicatePreventionTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-duplicate-user',
            email='customer-duplicate@example.com',
            password='password123',
            name='客户去重测试员',
        )
        self.client.force_login(self.user)

    def customer_form_data(self, name):
        return {
            'name': name,
            'customer_source': '',
            'grade_id': '',
            'industry_id': '0',
            'services_id': '',
            'province': '',
            'city': '',
            'district': '',
            'town': '',
            'address': '',
            'content': '',
            'market': '',
            'remark': '',
            'tax_bank': '',
            'tax_banksn': '',
            'tax_num': '',
            'tax_mobile': '',
            'tax_address': '',
            'contacts-TOTAL_FORMS': '0',
            'contacts-INITIAL_FORMS': '0',
            'contacts-MIN_NUM_FORMS': '0',
            'contacts-MAX_NUM_FORMS': '1000',
        }

    def test_regular_customer_form_rejects_an_existing_name(self):
        Customer.objects.create(name='不可重复客户')

        response = self.client.post(
            reverse('customer:customer_create'),
            self.customer_form_data('不可重复客户'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            '客户名称已存在',
            response.context['form'].errors['name'],
        )
        self.assertEqual(Customer.objects.filter(name='不可重复客户').count(), 1)

    def test_popup_customer_form_rejects_an_existing_name(self):
        Customer.objects.create(name='弹窗不可重复客户')

        response = self.client.post(
            reverse('customer:customer_create'),
            self.customer_form_data('弹窗不可重复客户'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 1)
        self.assertEqual(Customer.objects.filter(name='弹窗不可重复客户').count(), 1)

    def test_database_rejects_duplicate_names_even_when_validation_is_bypassed(self):
        Customer.objects.create(name='数据库唯一客户')

        with self.assertRaises(IntegrityError):
            Customer.objects.create(name='数据库唯一客户')

    def test_customer_name_is_trimmed_before_database_uniqueness_is_checked(self):
        customer = Customer.objects.create(name='  首尾空格客户  ')

        self.assertEqual(customer.name, '首尾空格客户')
        with self.assertRaises(IntegrityError):
            Customer.objects.create(name='首尾空格客户')

    def test_permanent_delete_requires_discarded_customer_and_name_confirmation(self):
        self.user.is_superuser = True
        self.user.save(update_fields=['is_superuser'])
        customer = Customer.objects.create(
            name='待彻底删除客户',
            discard_time=1700000000,
        )

        mismatch = self.client.post(
            reverse('customer:permanently_delete_customer', args=[customer.id]),
            {'confirm_name': '错误名称'},
        )
        self.assertEqual(mismatch.status_code, 400)
        self.assertTrue(Customer.objects.filter(pk=customer.id).exists())

        response = self.client.post(
            reverse('customer:permanently_delete_customer', args=[customer.id]),
            {'confirm_name': customer.name},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'success')
        self.assertFalse(Customer.objects.filter(pk=customer.id).exists())

    def test_permanent_delete_rejects_an_active_customer(self):
        self.user.is_superuser = True
        self.user.save(update_fields=['is_superuser'])
        customer = Customer.objects.create(name='仍在使用客户')

        response = self.client.post(
            reverse('customer:permanently_delete_customer', args=[customer.id]),
            {'confirm_name': customer.name},
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Customer.objects.filter(pk=customer.id).exists())


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CustomerAutoCreateOptionTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='customer-auto-create-user',
            email='customer-auto-create@example.com',
            password='password123',
            name='客户自动创建测试员',
        )
        self.client.force_login(self.user)

    def test_customer_create_form_renders_auto_create_options(self):
        response = self.client.get(reverse('customer:customer_create'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('自动创建关联信息', content)
        self.assertIn('auto_create_contract', content)
        self.assertIn('auto_create_order', content)
        self.assertIn('auto_create_project', content)

    def test_customer_create_does_not_auto_create_related_records_by_default(self):
        response = self.client.post(
            reverse('customer:customer_create'),
            {
                'name': '默认不联动客户',
                'customer_source': '',
                'grade_id': '',
                'industry_id': '',
                'services_id': '',
                'province': '',
                'city': '',
                'district': '',
                'town': '',
                'address': '',
                'content': '',
                'market': '',
                'remark': '',
                'tax_bank': '',
                'tax_banksn': '',
                'tax_num': '',
                'tax_mobile': '',
                'tax_address': '',
                'contacts-TOTAL_FORMS': '0',
                'contacts-INITIAL_FORMS': '0',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
            },
            HTTP_USER_AGENT='test-client',
        )

        self.assertEqual(response.status_code, 302)
        customer = Customer.objects.get(name='默认不联动客户')
        self.assertEqual(CustomerContract.objects.filter(customer=customer, auto_generated=True).count(), 0)
        self.assertEqual(Contract.objects.filter(customer_id=customer.id, auto_generated=True).count(), 0)
        self.assertEqual(CustomerOrder.objects.filter(customer=customer, auto_generated=True).count(), 0)
        self.assertEqual(Project.objects.filter(customer=customer, auto_generated=True).count(), 0)

    def test_customer_create_only_generates_checked_related_records(self):
        response = self.client.post(
            reverse('customer:customer_create'),
            {
                'name': '按需联动客户',
                'customer_source': '',
                'grade_id': '',
                'industry_id': '',
                'services_id': '',
                'province': '',
                'city': '',
                'district': '',
                'town': '',
                'address': '',
                'content': '',
                'market': '',
                'remark': '',
                'tax_bank': '',
                'tax_banksn': '',
                'tax_num': '',
                'tax_mobile': '',
                'tax_address': '',
                'contacts-TOTAL_FORMS': '0',
                'contacts-INITIAL_FORMS': '0',
                'contacts-MIN_NUM_FORMS': '0',
                'contacts-MAX_NUM_FORMS': '1000',
                'auto_create_contract': 'on',
                'auto_create_project': 'on',
            },
            HTTP_USER_AGENT='test-client',
        )

        self.assertEqual(response.status_code, 302)
        customer = Customer.objects.get(name='按需联动客户')
        self.assertEqual(CustomerContract.objects.filter(customer=customer, auto_generated=True).count(), 1)
        self.assertEqual(Contract.objects.filter(customer_id=customer.id, auto_generated=True).count(), 1)
        self.assertEqual(CustomerOrder.objects.filter(customer=customer, auto_generated=True).count(), 0)
        self.assertEqual(Project.objects.filter(customer=customer, auto_generated=True).count(), 1)

    def test_customer_order_form_renders_auto_create_options(self):
        customer = Customer.objects.create(
            name='订单联动客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )

        response = self.client.get(
            reverse('customer:customer_order_create'),
            {'customer_id': customer.id},
        )
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('自动创建关联信息', content)
        self.assertIn('auto_create_contract', content)
        self.assertIn('auto_create_project', content)

    @override_settings(DEBUG=True)
    def test_customer_order_create_get_renders_in_debug_mode(self):
        customer = Customer.objects.create(
            name='订单创建调试客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )

        response = self.client.get(
            reverse('customer:customer_order_create'),
            {'customer_id': customer.id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '订单创建调试客户')

    @override_settings(DEBUG=True)
    def test_customer_detail_get_renders_without_enterprise_profile(self):
        customer = Customer.objects.create(
            name='空画像详情客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )

        response = self.client.get(
            reverse('customer:customer_detail', args=[customer.id]),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '空画像详情客户')

    def test_customer_order_create_does_not_auto_create_related_records_by_default(self):
        customer = Customer.objects.create(
            name='订单默认不联动客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )

        response = self.client.post(
            reverse('customer:customer_order_create'),
            {
                'customer_id': str(customer.id),
                'order_number': 'ORD-DEFAULT-001',
                'product_name': '测试产品A',
                'amount': '199.00',
                'order_date': '2026-07-02',
                'status': 'pending',
                'description': '',
                'remark': '',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['status'], 'success')
        order = CustomerOrder.objects.get(order_number='ORD-DEFAULT-001')
        self.assertEqual(CustomerContract.objects.filter(customer=customer, auto_generated=True).count(), 0)
        self.assertEqual(Project.objects.filter(customer=customer, auto_generated=True).count(), 0)
        self.assertFalse(order.auto_generated)

    def test_customer_order_create_only_generates_checked_related_records(self):
        customer = Customer.objects.create(
            name='订单按需联动客户',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )

        response = self.client.post(
            reverse('customer:customer_order_create'),
            {
                'customer_id': str(customer.id),
                'order_number': 'ORD-SELECT-001',
                'product_name': '测试产品B',
                'amount': '299.00',
                'order_date': '2026-07-02',
                'status': 'confirmed',
                'description': '',
                'remark': '',
                'auto_create_contract': 'on',
                'auto_create_project': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['status'], 'success')
        self.assertEqual(CustomerContract.objects.filter(customer=customer, auto_generated=True).count(), 1)
        self.assertEqual(Project.objects.filter(customer=customer, auto_generated=True).count(), 1)


@override_settings(
    MIDDLEWARE=TEST_MIDDLEWARE,
    STORAGES={
        'default': {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
        },
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    },
)
class CustomerFieldManagementViewTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='field-management-user',
            email='field-management@example.com',
            password='password123',
            name='字段管理测试员',
        )
        self.user.is_superuser = True
        self.user.save(update_fields=['is_superuser'])
        self.client.force_login(self.user)

    def test_unified_page_renders_all_tabs_and_activates_requested_tab(self):
        response = self.client.get(
            reverse('customer:customer_field_management'),
            {'tab': 'order-field'},
        )
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        for tab_id, title, url_name in (
                ('customer-field', '客户字段', 'customer:customer_field_list'),
                ('customer-source', '客户来源', 'customer:customer_source_list'),
                ('customer-grade', '客户等级', 'customer:customer_grade_list'),
                ('customer-intent', '客户意向', 'customer:customer_intent_list'),
                ('follow-field', '跟进字段', 'customer:follow_field_list'),
                ('order-field', '订单字段', 'customer:order_field_list')):
            self.assertIn(f'data-tab-id="{tab_id}"', content)
            self.assertIn(title, content)
            self.assertIn(
                f'data-url="{reverse(url_name)}?_field_management_embedded=1&amp;embedded=1"',
                content,
            )
        self.assertIn('data-tab-id="order-field"', content)
        self.assertIn(
            'src="/customer/order/field/list/?_field_management_embedded=1&amp;embedded=1"',
            content,
        )

    def test_embedded_field_pages_remain_available(self):
        for url_name in (
                'customer:customer_field_list',
                'customer:customer_source_list',
                'customer:customer_grade_list',
                'customer:customer_intent_list',
                'customer:follow_field_list',
                'customer:order_field_list'):
            with self.subTest(url_name=url_name):
                self.assertEqual(
                    self.client.get(
                        reverse(url_name),
                        {'_field_management_embedded': '1'},
                    ).status_code,
                    200,
                )

    def test_field_list_popups_use_viewport_sized_layout(self):
        list_templates = (
            ('customer:customer_field_list', 'customer/customer_field_list.html'),
            ('customer:follow_field_list', 'customer/follow_field_list.html'),
            ('customer:order_field_list', 'customer/order_field_list.html'),
        )

        for url_name, template_name in list_templates:
            with self.subTest(url_name=url_name):
                response = self.client.get(
                    reverse(url_name),
                    {'_field_management_embedded': '1'},
                )

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, template_name)

        customer_list_template = get_template('customer/customer_field_list.html')
        customer_list_source = customer_list_template.origin.loader.get_contents(
            customer_list_template.origin,
        )
        customer_base_template = get_template('customer/_base_list.html')
        customer_base_source = customer_base_template.origin.loader.get_contents(
            customer_base_template.origin,
        )
        common_base_template = get_template('common/_base_list.html')
        common_base_source = common_base_template.origin.loader.get_contents(
            common_base_template.origin,
        )

        self.assertIn("width: 'calc(100vw - 24px)'", customer_list_source)
        self.assertIn("height: 'calc(100vh - 24px)'", customer_list_source)
        self.assertIn("options.width = 'calc(100vw - 24px)'", customer_base_source)
        self.assertIn("options.height = 'calc(100vh - 24px)'", customer_base_source)
        self.assertIn('getRightPopupOptions(refreshTable)', common_base_source)

    def test_grade_and_source_lists_load_layui_jquery_for_actions(self):
        for template_name in (
                'customer/customer_grade_list.html',
                'customer/customer_source_list.html'):
            with self.subTest(template_name=template_name):
                template = get_template(template_name)
                source = template.origin.loader.get_contents(template.origin)

                self.assertIn("layui.use(['table', 'form', 'layer', 'jquery']", source)
                self.assertIn('var $ = layui.jquery;', source)
