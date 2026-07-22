from datetime import date, datetime

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.customer.models import Contact, Customer
from apps.spider.models import (
    EnterpriseContact,
    EnterpriseFiling,
    EnterpriseIPAsset,
    EnterpriseJobPosting,
    EnterpriseKeyPerson,
    EnterpriseProfile,
    EnterpriseShareholder,
    EnterpriseTender,
    FieldEvidence,
    SourceDocument,
)
from apps.user.models import Admin


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        "apps.system.middleware.permission_middleware.PermissionMiddleware",
        "apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware",
    }
]
PRODUCTION_PERMISSION_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware != (
        "apps.system.middleware.database_setup_middleware."
        "DatabaseSetupMiddleware"
    )
]


def grant_permission(user, codename):
    permission = Permission.objects.filter(codename=codename).first()
    if permission is None:
        raise AssertionError(f"Permission {codename} is not initialized")
    user.user_permissions.add(permission)
    cache.delete_many([
        f"user_perms_{user.id}",
        f"user_group_perms_{user.id}",
        f"user_all_perms_{user.id}",
    ])


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class EnterpriseDossierApiTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="dossier-user",
            email="dossier-user@example.com",
            password="password123",
            name="档案测试员",
        )
        self.other_user = Admin.objects.create_user(
            username="dossier-other-user",
            email="dossier-other@example.com",
            password="password123",
            name="其他测试员",
        )
        grant_permission(self.user, "view_public_customer_detail")
        grant_permission(self.other_user, "view_public_customer_detail")
        self.public_customer = Customer.objects.create(
            name="公海示例科技有限公司",
            belong_uid=0,
            discard_time=0,
            delete_time=0,
        )
        self.private_customer = Customer.objects.create(
            name="私有示例科技有限公司",
            belong_uid=self.user.id,
            discard_time=0,
            delete_time=0,
        )
        self.profile = EnterpriseProfile.objects.create(
            customer=self.public_customer,
            name="公海示例科技有限公司",
            unified_credit_code="91310000TEST000001",
            legal_person="张三",
            establishment_date=date(2018, 5, 20),
            enterprise_type="有限责任公司",
            registered_capital="1000万元",
            registered_address="上海市浦东新区示例路 1 号",
            industry_code="I65",
            industry_name="软件和信息技术服务业",
            company_size="100-499人",
            insured_employee_count=168,
            taxpayer_qualification="一般纳税人",
            business_scope="软件开发；技术服务。",
            website="https://example.com/",
            filing_domain="example.com",
            completeness="0.82",
            confidence="0.91",
            marketing_eligible=True,
            last_refreshed_at=datetime(2026, 7, 20, 9, 30),
        )
        self.document = SourceDocument.objects.create(
            source_key="official_registry",
            source_url="https://example.com/registry/company/1",
            observed_at=datetime(2026, 7, 20, 9, 0),
            content_hash="registry-content-1",
            content_text="不得在 API 返回的正文",
            metadata={"api_key": "不得返回的配置"},
        )
        FieldEvidence.objects.create(
            profile=self.profile,
            document=self.document,
            field_name="legal_person",
            field_value="张三",
            evidence_snippet="法定代表人：张三",
            confidence="0.95",
            observed_at=self.document.observed_at,
            is_current=True,
            is_conflicting=True,
        )
        EnterpriseContact.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="contact-1",
            source_url="https://example.com/contact",
            observed_at=self.document.observed_at,
            name="李四",
            position="采购负责人",
            phone="021-12345678",
            email="procurement@example.com",
            type=EnterpriseContact.Type.PROCUREMENT,
            public_purpose="官网公开采购联系",
            verification_status=EnterpriseContact.VerificationStatus.VERIFIED,
            confidence="0.88",
        )
        EnterpriseShareholder.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="shareholder-1",
            name="示例控股集团",
            ownership_ratio="65.5",
        )
        EnterpriseKeyPerson.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="person-1",
            name="张三",
            position="执行董事",
        )
        EnterpriseTender.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="tender-1",
            project_name="企业数字化升级项目",
            tender_date=date(2026, 7, 1),
            purchaser="示例采购单位",
            winning_bidder="公海示例科技有限公司",
            amount="1200000.00",
        )
        EnterpriseTender.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="tender-2",
            project_name="第二个项目",
        )
        EnterpriseJobPosting.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="job-1",
            title="高级销售经理",
            salary="15-25K",
            education="本科",
            experience="3-5年",
            location="上海",
        )
        EnterpriseIPAsset.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="ip-1",
            asset_type="trademark",
            name="示例云",
            registration_number="TM123",
            status="有效",
        )
        EnterpriseFiling.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="filing-1",
            website_name="示例官网",
            domain="example.com",
            filing_number="沪ICP备00000001号",
            status="正常",
        )

    def test_anonymous_user_is_redirected_from_dossier_api(self):
        response = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.public_customer.id])
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/user/login/", response.url)

    def test_public_dossier_returns_stable_groups_and_safe_provenance(self):
        self.client.force_login(self.other_user)

        response = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.public_customer.id])
        )
        payload = response.json()
        data = payload["data"]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["code"], 0)
        self.assertEqual(
            set(data),
            {
                "identity",
                "contacts",
                "people",
                "shareholders",
                "tenders",
                "jobs",
                "news",
                "ip_assets",
                "filings",
                "financing",
                "certificates",
                "digital_products",
                "evidence",
            },
        )
        self.assertEqual(data["identity"]["unified_credit_code"], "91310000TEST000001")
        self.assertEqual(data["identity"]["insured_employee_count"], 168)
        contact = data["contacts"]["items"][0]
        self.assertEqual(contact["name"], "李四")
        self.assertEqual(contact["verification_status"], "verified")
        self.assertEqual(contact["source_url"], "https://example.com/contact")
        self.assertEqual(contact["source_key"], "official_registry")
        self.assertNotIn("content_text", payload)
        self.assertNotIn("content_text", contact)
        self.assertNotIn("不得在 API 返回的正文", str(payload))
        self.assertNotIn("api_key", str(payload))

        evidence = data["evidence"]["items"][0]
        self.assertTrue(evidence["is_conflicting"])
        self.assertEqual(evidence["source_url"], self.document.source_url)

    def test_dossier_sections_support_page_and_limit(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.public_customer.id]),
            {"section": "tenders", "page": 2, "limit": 1},
        )
        payload = response.json()
        tenders = payload["data"]["tenders"]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(payload["data"]), {"identity", "tenders"})
        self.assertEqual(tenders["page"], 2)
        self.assertEqual(tenders["limit"], 1)
        self.assertEqual(tenders["count"], 2)
        self.assertEqual(tenders["items"][0]["project_name"], "第二个项目")

    def test_user_cannot_read_private_customer_dossier_without_access(self):
        self.client.force_login(self.other_user)

        response = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.private_customer.id])
        )

        self.assertEqual(response.status_code, 404)

    def test_superuser_can_read_private_customer_dossier(self):
        EnterpriseProfile.objects.create(
            customer=self.private_customer,
            name=self.private_customer.name,
        )
        admin = Admin.objects.create_user(
            username="dossier-superuser",
            email="dossier-superuser@example.com",
            password="password123",
            name="超级管理员",
        )
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        self.client.force_login(admin)

        response = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.private_customer.id])
        )

        self.assertEqual(response.status_code, 200)

    def test_money_values_remain_exact_decimal_strings(self):
        tender = self.profile.enterprisetenders.get(source_record_key="tender-1")
        tender.amount = "1200000.25"
        tender.save(update_fields=["amount"])
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.public_customer.id]),
            {"section": "tenders"},
        )

        self.assertEqual(
            response.json()["data"]["tenders"]["items"][0]["amount"],
            "1200000.25",
        )

    def test_unsafe_source_urls_are_removed_from_api(self):
        SourceDocument.objects.filter(pk=self.document.pk).update(
            source_url="javascript:alert(1)"
        )
        contact = self.profile.enterprisecontacts.get()
        EnterpriseContact.objects.filter(pk=contact.pk).update(
            source_url="javascript:alert(2)"
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.public_customer.id])
        )
        rendered = str(response.json())

        self.assertNotIn("javascript:", rendered)

    def test_source_urls_remove_credentials_and_sensitive_query_values(self):
        SourceDocument.objects.filter(pk=self.document.pk).update(
            source_url=(
                "https://reader:password@example.com/company/1"
                "?id=visible&api_key=secret-value&signature=signed"
            )
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.public_customer.id]),
            {"section": "evidence"},
        )
        source_url = response.json()["data"]["evidence"]["items"][0][
            "source_url"
        ]

        self.assertEqual(
            source_url,
            "https://example.com/company/1?id=visible",
        )

    def test_models_reject_unsafe_source_urls_on_save(self):
        self.document.source_url = "javascript:alert(1)"

        with self.assertRaises(ValidationError):
            self.document.save(update_fields=["source_url"])


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class PublicCustomerDossierDisplayTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="public-dossier-user",
            email="public-dossier-user@example.com",
            password="password123",
            name="公海展示测试员",
        )
        self.client.force_login(self.user)
        grant_permission(self.user, "view_public_customer_detail")
        self.customer = Customer.objects.create(
            name="公海展示企业",
            belong_uid=0,
            discard_time=0,
            delete_time=0,
        )
        EnterpriseProfile.objects.create(
            customer=self.customer,
            name=self.customer.name,
            completeness="0.75",
            confidence="0.8",
            marketing_eligible=True,
        )

    def test_public_list_exposes_dossier_metrics_and_detail_url(self):
        response = self.client.get(reverse("customer:public_customer_list_data"))
        row = response.json()["data"][0]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(row["dossier_completeness"], 0.75)
        self.assertEqual(row["dossier_confidence"], 0.8)
        self.assertEqual(row["verified_contact_count"], 0)
        self.assertEqual(row["business_signal_count"], 0)
        self.assertIn("enterprise_dossier_url", row)

    def test_public_customer_detail_is_readable_and_renders_dossier(self):
        response = self.client.get(
            reverse("customer:customer_detail", args=[self.customer.id])
        )

        content = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn("企业全景档案", content)
        self.assertIn("企业完整度", content)
        self.assertIn("企业档案来源证据", content)

    def test_public_list_deduplicates_contacts_and_business_signals(self):
        profile = self.customer.enterprise_profile
        document = SourceDocument.objects.create(
            source_key="website",
            source_url="https://example.com/company",
            observed_at=datetime(2026, 7, 21, 9, 0),
            content_hash="public-display-document",
        )
        phones = ("021-12345678", "021 1234 5678")
        for index in range(2):
            EnterpriseContact.objects.create(
                profile=profile,
                source_document=document,
                source_record_key=f"contact-{index}",
                source_url=document.source_url,
                name="同一联系人",
                phone=phones[index],
                email="same@example.com",
                public_purpose="公开商务合作",
                verification_status=EnterpriseContact.VerificationStatus.VERIFIED,
            )
            EnterpriseTender.objects.create(
                profile=profile,
                source_document=document,
                source_record_key=f"tender-{index}",
                project_name="同一招标项目",
                tender_date=date(2026, 7, 1),
                purchaser="同一采购单位",
                amount="100000.00",
            )
        EnterpriseTender.objects.create(
            profile=profile,
            source_document=document,
            source_record_key="tender-distinct-winner",
            project_name="同一招标项目",
            tender_date=date(2026, 7, 1),
            purchaser="同一采购单位",
            winning_bidder="另一中标单位",
            amount="100000.00",
        )

        response = self.client.get(reverse("customer:public_customer_list_data"))
        row = response.json()["data"][0]

        self.assertEqual(row["verified_contact_count"], 1)
        self.assertEqual(row["business_signal_count"], 2)

    def test_public_list_uses_first_primary_contact_deterministically(self):
        Contact.objects.create(
            customer=self.customer,
            contact_person="第一联系人",
            phone="021-10000001",
            is_primary=True,
        )
        Contact.objects.create(
            customer=self.customer,
            contact_person="第二联系人",
            phone="021-10000002",
            is_primary=True,
        )

        response = self.client.get(reverse("customer:public_customer_list_data"))
        row = response.json()["data"][0]

        self.assertEqual(row["contact_name"], "第一联系人")
        self.assertEqual(row["contact_phone"], "021-10000001")

    def test_public_list_query_count_does_not_scale_per_customer(self):
        # Warm request-level module and permission caches before comparing sizes.
        self.client.get(reverse("customer:public_customer_list_data"), {"limit": 1})
        with CaptureQueriesContext(connection) as small_context:
            self.client.get(
                reverse("customer:public_customer_list_data"),
                {"limit": 20},
            )

        Customer.objects.bulk_create([
            Customer(
                name=f"批量公海企业 {index}",
                belong_uid=0,
                discard_time=0,
                delete_time=0,
            )
            for index in range(25)
        ])

        with CaptureQueriesContext(connection) as large_context:
            response = self.client.get(
                reverse("customer:public_customer_list_data"),
                {"limit": 20},
            )

        self.assertEqual(len(large_context), len(small_context))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["data"]), 20)


@override_settings(MIDDLEWARE=PRODUCTION_PERMISSION_MIDDLEWARE)
class EnterpriseDossierProductionPermissionTests(TestCase):
    def setUp(self):
        self.public_user = Admin.objects.create_user(
            username="permission-public-user",
            email="permission-public@example.com",
            password="password123",
            name="公海权限用户",
        )
        self.private_user = Admin.objects.create_user(
            username="permission-private-user",
            email="permission-private@example.com",
            password="password123",
            name="私有权限用户",
        )
        grant_permission(self.public_user, "view_public_customer_detail")
        grant_permission(self.private_user, "view_customer_detail")
        self.public_customer = Customer.objects.create(
            name="权限测试公海企业",
            belong_uid=0,
            discard_time=0,
            delete_time=0,
        )
        self.private_customer = Customer.objects.create(
            name="权限测试私有企业",
            belong_uid=self.private_user.id,
            discard_time=0,
            delete_time=0,
        )
        for customer in (self.public_customer, self.private_customer):
            EnterpriseProfile.objects.create(customer=customer, name=customer.name)

    def test_public_permission_reads_only_public_dossier_and_detail(self):
        self.client.force_login(self.public_user)

        public_detail = self.client.get(
            reverse("customer:customer_detail", args=[self.public_customer.id])
        )
        public_api = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.public_customer.id])
        )
        private_api = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.private_customer.id])
        )

        self.assertEqual(public_detail.status_code, 200)
        self.assertEqual(public_api.status_code, 200)
        self.assertEqual(private_api.status_code, 404)

    def test_private_detail_permission_does_not_expose_public_dossier(self):
        from apps.customer.access import visible_customer_queryset

        self.assertTrue(
            self.private_user.has_perm("user.view_customer_detail")
        )
        self.assertTrue(
            visible_customer_queryset(
                self.private_user,
                Customer.objects.filter(delete_time=0),
                require_detail_permission=True,
            ).filter(pk=self.private_customer.pk).exists()
        )
        self.client.force_login(self.private_user)

        private_detail = self.client.get(
            reverse("customer:customer_detail", args=[self.private_customer.id])
        )
        private_api = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.private_customer.id])
        )
        public_api = self.client.get(
            reverse("spider:enterprise_dossier", args=[self.public_customer.id])
        )

        self.assertEqual(private_detail.status_code, 200)
        self.assertEqual(private_api.status_code, 200)
        self.assertEqual(public_api.status_code, 404)
