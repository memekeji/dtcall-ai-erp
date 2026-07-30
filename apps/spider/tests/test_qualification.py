from datetime import date
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import FieldDoesNotExist, ValidationError
from django.db import (
    IntegrityError,
    OperationalError,
    close_old_connections,
    connection,
    transaction,
)
from django.db.migrations.executor import MigrationExecutor
from django.template.loader import get_template
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from apps.customer.forms import ContactForm
from apps.customer.models import Contact, Customer
from apps.spider.models import (
    EnterpriseContact,
    EnterpriseProfile,
    FieldEvidence,
    SourceDocument,
)
from apps.spider.services import public_pool as public_pool_service
from apps.spider.services import qualification as qualification_service
from apps.spider.services.public_pool import import_qualified_profile
from apps.spider.services.qualification import (
    evaluate_qualification,
    materialize_public_contacts,
)


class QualificationFixtureMixin:
    core_values = {
        "name": "上海星河自动化有限公司",
        "unified_credit_code": "91310101MA01TEST77",
        "legal_person": "张三",
        "establishment_date": date(2020, 1, 2),
        "registered_capital": "1000万元人民币",
        "registered_address": "上海市浦东新区测试路1号",
        "business_scope": "工业自动化设备研发、销售与技术服务",
    }

    def create_profile(self, **overrides):
        values = dict(self.core_values)
        values.update(overrides)
        return EnterpriseProfile.objects.create(**values)

    def create_document(
        self,
        profile,
        source_key,
        *,
        status=SourceDocument.Status.EXTRACTED,
        candidates=None,
        source_url=None,
        confidence=0.9,
        is_conflicting=False,
        is_current=True,
    ):
        source_url = source_url or f"https://example.com/{uuid4().hex}"
        observed_at = timezone.now()
        document = SourceDocument.objects.create(
            source_key=source_key,
            source_url=source_url,
            source_record_key=uuid4().hex,
            observed_at=observed_at,
            content_hash=uuid4().hex,
            status=status,
            metadata={"field_candidates": candidates or []},
        )
        FieldEvidence.objects.create(
            profile=profile,
            document=document,
            field_name="name",
            field_value=profile.name,
            confidence=confidence,
            observed_at=observed_at,
            is_conflicting=is_conflicting,
            is_current=is_current,
        )
        return document

    def create_enterprise_contact(
        self,
        profile,
        source_key="website",
        **overrides,
    ):
        document = overrides.pop("source_document", None)
        if document is None:
            document = self.create_document(profile, source_key)
        values = {
            "profile": profile,
            "source_document": document,
            "source_record_key": uuid4().hex,
            "source_url": document.source_url,
            "observed_at": document.observed_at,
            "name": "李经理",
            "position": "销售经理",
            "phone": "021-61234567",
            "email": "",
            "type": EnterpriseContact.Type.SALES,
            "public_purpose": "官网公开销售咨询",
            "verification_status": (EnterpriseContact.VerificationStatus.VERIFIED),
        }
        values.update(overrides)
        return EnterpriseContact.objects.create(**values)

    def make_qualified(self, profile):
        self.create_document(profile, "registry-public")
        self.create_enterprise_contact(profile, "website")
        return evaluate_qualification(profile)


class ContactFormCompatibilityTests(TestCase):
    def test_email_only_contact_form_is_valid_without_name_or_phone(self):
        form = ContactForm(
            data={
                "contact_person": "",
                "phone": "",
                "email": "sales@example.com",
                "position": "",
                "is_primary": "false",
            },
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_contact_form_requires_phone_or_email(self):
        form = ContactForm(
            data={
                "contact_person": "李经理",
                "phone": "",
                "email": "",
                "position": "销售经理",
                "is_primary": "false",
            },
        )

        self.assertFalse(form.is_valid())

    def test_dynamic_contact_template_does_not_require_name_or_phone(self):
        source = get_template("customer/customer_form.html").template.source
        dynamic_template = source.split("var newContactHtml =", 1)[1].split(
            "// 创建临时元素",
            1,
        )[0]

        self.assertNotIn(
            '<label class="layui-form-label required-field">联系人</label>',
            dynamic_template,
        )
        self.assertNotIn(
            '<label class="layui-form-label required-field">联系电话</label>',
            dynamic_template,
        )
        self.assertNotIn(
            'name="contacts-' + "' + newIndex + '" + '-contact_person" '
            'class="layui-input" required',
            dynamic_template,
        )
        self.assertNotIn(
            'name="contacts-' + "' + newIndex + '" + '-phone" '
            'class="layui-input" required',
            dynamic_template,
        )

    def test_existing_contact_template_does_not_mark_name_or_phone_required(self):
        source = get_template("customer/customer_form.html").template.source
        existing_template = source.split("var newContactHtml =", 1)[0]

        self.assertNotIn(
            '<label class="layui-form-label required-field">联系人</label>',
            existing_template,
        )
        self.assertNotIn(
            '<label class="layui-form-label required-field">联系电话</label>',
            existing_template,
        )


class QualificationDecisionTests(QualificationFixtureMixin, TestCase):
    def test_only_current_quality_evidence_counts_as_an_independent_source(self):
        profile = self.create_profile()
        self.create_document(
            profile,
            "registry-public",
            is_current=False,
        )
        self.create_document(profile, "icp-public")
        self.create_enterprise_contact(profile, "website")

        decision = evaluate_qualification(profile)

        self.assertEqual(decision.independent_source_count, 2)
        self.assertTrue(decision.qualified)

    def test_sources_require_quality_evidence_or_validated_public_contact(self):
        profile = self.create_profile()
        self.create_document(
            profile,
            "registry-public",
            confidence=0.8,
            is_current=False,
        )
        self.create_document(profile, "registry-public", confidence=0.7)
        self.create_document(profile, "icp-public", confidence=0.49)
        self.create_document(
            profile,
            "tender-public",
            confidence=0.9,
            is_conflicting=True,
        )
        self.create_document(
            profile,
            "recruitment-public",
            status=SourceDocument.Status.REJECTED,
            confidence=0.9,
        )
        contact_document = self.create_document(
            profile,
            "website",
            confidence=0.1,
        )
        self.create_enterprise_contact(
            profile,
            source_document=contact_document,
        )

        decision = evaluate_qualification(profile)

        self.assertEqual(decision.independent_source_count, 2)
        self.assertTrue(decision.qualified)

    def test_core_threshold_requires_all_seven_non_blank_fields(self):
        profile = self.create_profile(business_scope="   ")
        self.create_document(profile, "registry-public")
        self.create_enterprise_contact(profile, "website")

        decision = evaluate_qualification(profile)

        self.assertFalse(decision.qualified)
        self.assertEqual(decision.core_completeness, 6 / 7)
        self.assertIn("business_scope", decision.missing_groups)
        profile.refresh_from_db()
        self.assertEqual(float(profile.completeness), 0.86)
        self.assertFalse(profile.marketing_eligible)

    def test_qualification_returns_required_metrics_and_named_contact_metric(
        self,
    ):
        profile = self.create_profile()
        self.create_document(profile, "registry-public")
        self.create_enterprise_contact(profile, "website")
        self.create_enterprise_contact(
            profile,
            "tender-public",
            name="",
            position="",
            phone="13800138000",
            type=EnterpriseContact.Type.PROCUREMENT,
            public_purpose="公开采购联系",
        )

        decision = evaluate_qualification(profile)

        self.assertTrue(decision.qualified)
        self.assertEqual(decision.core_completeness, 1.0)
        self.assertEqual(decision.independent_source_count, 3)
        self.assertEqual(decision.verified_contact_count, 2)
        self.assertEqual(decision.named_contact_count, 1)
        self.assertEqual(decision.named_contact_coverage, 0.5)
        self.assertEqual(decision.missing_groups, ())
        self.assertEqual(decision.next_connectors, ())
        self.assertIn("qualified", decision.reason_codes)

    def test_sources_deduplicate_extracted_keys_and_ignore_rejected(
        self,
    ):
        profile = self.create_profile()
        self.create_document(profile, "registry-public")
        self.create_document(profile, "registry-public")
        self.create_document(
            profile,
            "icp-public",
            status=SourceDocument.Status.REJECTED,
        )
        self.create_enterprise_contact(
            profile,
            source_document=self.create_document(profile, "website"),
        )

        decision = evaluate_qualification(profile)

        self.assertEqual(decision.independent_source_count, 2)
        self.assertTrue(decision.qualified)

    def test_only_verified_public_business_contact_types_are_marketable(self):
        excluded = (
            {
                "verification_status": (
                    EnterpriseContact.VerificationStatus.UNVERIFIED
                ),
            },
            {"type": EnterpriseContact.Type.RECRUITMENT},
            {"type": EnterpriseContact.Type.OTHER},
            {"phone": "", "email": ""},
        )
        for index, overrides in enumerate(excluded):
            with self.subTest(index=index):
                profile = self.create_profile(
                    name=f"排除联系人企业{index}",
                    unified_credit_code=f"91310101MA01NEG{index:02d}",
                )
                self.create_document(profile, "registry-public")
                self.create_enterprise_contact(profile, "website", **overrides)

                decision = evaluate_qualification(profile)

                self.assertEqual(decision.verified_contact_count, 0)
                self.assertFalse(decision.qualified)

    def test_verified_status_does_not_admit_an_invalid_phone(self):
        profile = self.create_profile()
        self.create_document(profile, "registry-public")
        self.create_enterprise_contact(
            profile,
            "website",
            phone="未公开",
            email="",
        )

        decision = evaluate_qualification(profile)

        self.assertEqual(decision.verified_contact_count, 0)
        self.assertFalse(decision.qualified)
        with self.assertRaises(ValueError):
            import_qualified_profile(profile)
        self.assertFalse(Contact.objects.exists())

    def test_contact_from_rejected_document_does_not_count(self):
        profile = self.create_profile()
        self.create_document(profile, "registry-public")
        rejected = self.create_document(
            profile,
            "website",
            status=SourceDocument.Status.REJECTED,
        )
        self.create_enterprise_contact(profile, source_document=rejected)

        decision = evaluate_qualification(profile)

        self.assertEqual(decision.verified_contact_count, 0)
        self.assertFalse(decision.qualified)

    def test_private_purpose_contact_does_not_count(self):
        profile = self.create_profile()
        self.create_document(profile, "registry-public")
        self.create_enterprise_contact(
            profile,
            "website",
            public_purpose="私人联系",
        )

        decision = evaluate_qualification(profile)

        self.assertEqual(decision.verified_contact_count, 0)
        self.assertFalse(decision.qualified)

    def test_verified_contact_with_unpublished_phone_does_not_qualify(self):
        profile = self.create_profile()
        self.create_document(profile, "registry-public")
        self.create_enterprise_contact(
            profile,
            "website",
            phone="未公开",
            email="",
        )

        decision = evaluate_qualification(profile)

        self.assertEqual(decision.verified_contact_count, 0)
        self.assertFalse(decision.qualified)
        with self.assertRaises(ValueError):
            import_qualified_profile(profile)
        self.assertFalse(Contact.objects.exists())

    def test_missing_groups_and_connectors_are_ordered_and_deduplicated(self):
        profile = self.create_profile(
            unified_credit_code="",
            legal_person="",
            registered_address="",
            business_scope="",
        )
        self.create_document(profile, "registry-public")

        decision = evaluate_qualification(profile)

        self.assertEqual(
            decision.missing_groups,
            (
                "identity",
                "registration",
                "location",
                "business_scope",
                "public_business_contact",
                "independent_source",
            ),
        )
        self.assertEqual(
            decision.next_connectors,
            (
                "registry-public",
                "website",
                "tender-public",
                "icp-public",
                "recruitment-public",
            ),
        )


class ContactAdmissionTests(QualificationFixtureMixin, TestCase):
    def website_candidate(self, **overrides):
        value = {
            "name": "王经理",
            "position": "商务经理",
            "phone": "021-61234567",
            "email": "",
            "type": "business",
            "public_purpose": "官网公开商务咨询",
            "verification_status": "verified",
        }
        value.update(overrides)
        return {
            "field_name": "contact",
            "value": value,
            "source_url": "https://example.com/contact",
            "observed_at": timezone.now().isoformat(),
        }

    def test_website_structured_metadata_is_materialized_idempotently(self):
        profile = self.create_profile(website="https://example.com")
        candidate = self.website_candidate()
        document = self.create_document(
            profile,
            "website",
            candidates=[candidate],
            source_url=candidate["source_url"],
        )

        first = materialize_public_contacts(profile)
        second = materialize_public_contacts(profile)

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].pk, second[0].pk)
        contact = EnterpriseContact.objects.get(source_document=document)
        self.assertEqual(contact.type, EnterpriseContact.Type.BUSINESS)
        self.assertEqual(contact.verification_status, "verified")
        self.assertEqual(contact.phone, "02161234567")

    def test_invalid_metadata_phone_keeps_verified_email_and_qualifies(self):
        profile = self.create_profile(website="https://example.com")
        self.create_document(profile, "registry-public")
        candidate = self.website_candidate(
            phone="未公开",
            email="Sales@Example.com",
        )
        document = self.create_document(
            profile,
            "website",
            candidates=[candidate],
            source_url=candidate["source_url"],
        )

        contacts = materialize_public_contacts(profile)

        self.assertEqual(len(contacts), 1)
        contact = EnterpriseContact.objects.get(source_document=document)
        self.assertEqual(contact.phone, "")
        self.assertEqual(contact.email, "sales@example.com")
        self.assertEqual(
            contact.verification_status,
            EnterpriseContact.VerificationStatus.VERIFIED,
        )
        decision = evaluate_qualification(profile)
        self.assertTrue(decision.qualified)
        self.assertEqual(decision.verified_contact_count, 1)

    def test_invalid_metadata_email_keeps_verified_phone(self):
        profile = self.create_profile(website="https://example.com")
        candidate = self.website_candidate(
            phone="021-61234567",
            email="invalid-email",
        )
        document = self.create_document(
            profile,
            "website",
            candidates=[candidate],
            source_url=candidate["source_url"],
        )

        contacts = materialize_public_contacts(profile)

        self.assertEqual(len(contacts), 1)
        contact = EnterpriseContact.objects.get(source_document=document)
        self.assertEqual(contact.phone, "02161234567")
        self.assertEqual(contact.email, "")

    def test_public_connector_contacts_get_types_and_purposes(
        self,
    ):
        profile = self.create_profile()
        for source_key, phone in (
            ("tender-public", "021-61234567"),
            ("recruitment-public", "13800138000"),
        ):
            candidate = {
                "field_name": "public_contact",
                "value": {"name": "公开联系人", "phone": phone, "email": ""},
                "source_url": f"https://example.com/{source_key}",
                "observed_at": timezone.now().isoformat(),
            }
            self.create_document(
                profile,
                source_key,
                candidates=[candidate],
                source_url=candidate["source_url"],
            )

        contacts = materialize_public_contacts(profile)

        by_type = {contact.type: contact for contact in contacts}
        self.assertIn(EnterpriseContact.Type.PROCUREMENT, by_type)
        self.assertIn(
            "采购", by_type[EnterpriseContact.Type.PROCUREMENT].public_purpose
        )
        self.assertIn(EnterpriseContact.Type.RECRUITMENT, by_type)
        decision = evaluate_qualification(profile)
        self.assertEqual(decision.verified_contact_count, 1)

    def test_tender_email_only_requires_matching_profile_domain(self):
        candidate = {
            "field_name": "public_contact",
            "value": {"name": "采购", "phone": "", "email": "bid@vendor.cn"},
            "source_url": "https://tender.example.com/notices/1",
            "observed_at": timezone.now().isoformat(),
        }
        no_domain = self.create_profile()
        self.create_document(
            no_domain,
            "tender-public",
            candidates=[candidate],
            source_url=candidate["source_url"],
        )

        contact = materialize_public_contacts(no_domain)[0]

        self.assertEqual(
            contact.verification_status,
            EnterpriseContact.VerificationStatus.UNVERIFIED,
        )
        self.assertEqual(evaluate_qualification(no_domain).verified_contact_count, 0)

        matching_domain = self.create_profile(
            name="域名匹配企业",
            unified_credit_code="91310101MA01DOMAIN1",
            filing_domain="vendor.cn",
        )
        matching_document = self.create_document(
            matching_domain,
            "tender-public",
            candidates=[candidate],
            source_url=candidate["source_url"],
        )
        matching_contact = materialize_public_contacts(matching_domain)[0]
        self.assertEqual(matching_contact.source_document, matching_document)
        self.assertEqual(
            matching_contact.verification_status,
            EnterpriseContact.VerificationStatus.VERIFIED,
        )

    def test_contact_admission_rejects_all_invalid_candidates(
        self,
    ):
        profile = self.create_profile(website="https://example.com")
        candidates = [
            self.website_candidate(public_purpose="私人联系"),
            self.website_candidate(public_purpose="用途不明"),
            self.website_candidate(public_purpose=""),
            self.website_candidate(verification_status="invalid"),
            self.website_candidate(verification_status="conflicting"),
            self.website_candidate(phone="未公开", email=""),
            self.website_candidate(phone="", email=""),
        ]
        self.create_document(
            profile,
            "website",
            candidates=candidates,
            source_url="https://example.com/contact",
        )

        contacts = materialize_public_contacts(profile)

        self.assertEqual(contacts, ())
        self.assertFalse(EnterpriseContact.objects.exists())

    def test_metadata_python_repr_is_not_parsed(self):
        profile = self.create_profile()
        self.create_document(
            profile,
            "website",
            candidates=[
                {
                    "field_name": "contact",
                    "value": (
                        "{'phone': '13800138000', " "'public_purpose': '商务联系'}"
                    ),
                    "source_url": "https://example.com/contact",
                }
            ],
        )

        self.assertEqual(materialize_public_contacts(profile), ())


class PublicPoolImportTests(QualificationFixtureMixin, TestCase):
    def test_import_reuses_contacts_verified_by_qualification(self):
        profile = self.create_profile()
        self.create_document(profile, "registry-public")
        source = self.create_enterprise_contact(profile, "website")
        original = qualification_service._verified_public_contacts

        with patch.object(
            qualification_service,
            "_verified_public_contacts",
            wraps=original,
        ) as verification:
            customer = import_qualified_profile(profile)

        self.assertEqual(verification.call_count, 1)
        self.assertEqual(
            customer.contacts.get().source_enterprise_contact,
            source,
        )

    def test_tax_number_customer_owned_by_other_profile_is_not_claimed(self):
        occupied = Customer.objects.create(
            name="已占用客户",
            tax_num=self.core_values["unified_credit_code"],
        )
        self.create_profile(
            name="其他企业",
            unified_credit_code="91310101MA01OTHER1",
            customer=occupied,
        )
        profile = self.create_profile()
        self.make_qualified(profile)

        imported = import_qualified_profile(profile)

        self.assertNotEqual(imported.pk, occupied.pk)
        profile.refresh_from_db()
        self.assertEqual(profile.customer_id, imported.pk)

    def test_source_contact_owned_by_other_customer_rolls_back_import(self):
        profile = self.create_profile()
        source = self.create_enterprise_contact(profile, "website")
        self.create_document(profile, "registry-public")
        other_customer = Customer.objects.create(name="其他客户")
        Contact.objects.create(
            customer=other_customer,
            contact_person="已导入联系人",
            phone=source.phone,
            source_enterprise_contact=source,
        )

        with self.assertRaisesRegex(ValueError, "其他客户"):
            import_qualified_profile(profile)

        profile.refresh_from_db()
        self.assertIsNone(profile.customer_id)
        self.assertEqual(Customer.objects.count(), 1)

    def test_stale_cas_loser_reuses_winner_without_orphan_customer(self):
        stale_profile = self.create_profile()
        winner = Customer.objects.create(name="并发赢家")
        EnterpriseProfile.objects.filter(pk=stale_profile.pk).update(
            customer=winner,
        )

        customer = public_pool_service._customer_for_profile(stale_profile)

        self.assertEqual(customer.pk, winner.pk)
        self.assertEqual(Customer.objects.count(), 1)
        self.assertFalse(hasattr(public_pool_service, "_PROFILE_LOCKS"))

    def test_sqlite_lock_is_retried_a_finite_number_of_times(self):
        profile = self.create_profile()
        winner = Customer.objects.create(name="重试成功客户")
        with patch.object(
            public_pool_service,
            "_import_qualified_profile",
            side_effect=[OperationalError("database is locked"), winner],
        ) as operation:
            customer = import_qualified_profile(profile.pk)

        self.assertEqual(customer.pk, winner.pk)
        self.assertEqual(operation.call_count, 2)

    def test_legacy_spider_email_only_contact_keeps_phone_empty(self):
        from apps.customer.views import SpiderTaskActionView

        customer = Customer.objects.create(name="旧爬虫邮箱联系人")

        SpiderTaskActionView()._save_customer_contact(
            customer,
            {"legal_person": "", "phone": "", "email": "sales@example.com"},
        )

        contact = customer.contacts.get()
        self.assertEqual(contact.phone, "")
        self.assertEqual(contact.email, "sales@example.com")
        self.assertNotEqual(contact.phone, "未公开")

    def test_unqualified_profile_never_creates_public_pool_customer(self):
        profile = self.create_profile()

        with self.assertRaises(ValueError):
            import_qualified_profile(profile)

        self.assertFalse(Customer.objects.filter(belong_uid=0).exists())
        profile.refresh_from_db()
        self.assertIsNone(profile.customer_id)

    def test_valid_email_import_discards_invalid_phone(self):
        for index, invalid_phone in enumerate(("未公开", "12345")):
            with self.subTest(phone=invalid_phone):
                profile = self.create_profile(
                    name=f"有效邮箱企业{index}",
                    unified_credit_code=f"91310101MA01MAIL{index:02d}",
                    website="https://example.com",
                )
                self.create_document(profile, "registry-public")
                source = self.create_enterprise_contact(
                    profile,
                    "website",
                    phone=invalid_phone,
                    email="SALES@EXAMPLE.COM",
                )

                customer = import_qualified_profile(profile)

                imported = customer.contacts.get()
                self.assertEqual(imported.source_enterprise_contact, source)
                self.assertEqual(imported.phone, "")
                self.assertEqual(imported.email, "sales@example.com")

    def test_repeated_import_is_customer_and_contact_idempotent(self):
        profile = self.create_profile()
        source_contact = self.create_enterprise_contact(profile, "website")
        self.create_document(profile, "registry-public")

        first = import_qualified_profile(profile)
        second = import_qualified_profile(profile.pk)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Customer.objects.count(), 1)
        self.assertEqual(Contact.objects.count(), 1)
        imported = Contact.objects.get()
        self.assertEqual(imported.source_enterprise_contact, source_contact)
        self.assertEqual(imported.source_verification_status, "verified")
        self.assertEqual(imported.source_url, source_contact.source_url)
        self.assertEqual(imported.public_purpose, source_contact.public_purpose)

    def test_existing_personal_customer_is_reused_without_becoming_public(
        self,
    ):
        existing = Customer.objects.create(
            name="已有个人客户",
            belong_uid=42,
            discard_time=0,
            delete_time=0,
        )
        profile = self.create_profile(customer=existing)
        self.make_qualified(profile)

        customer = import_qualified_profile(profile)

        customer.refresh_from_db()
        self.assertEqual(customer.pk, existing.pk)
        self.assertEqual(customer.belong_uid, 42)
        self.assertIsNone(customer.principal)

    def test_only_unique_active_exact_tax_number_customer_is_claimed(self):
        exact = Customer.objects.create(
            name="旧名称",
            tax_num=self.core_values["unified_credit_code"],
            belong_uid=8,
        )
        Customer.objects.create(
            name=self.core_values["name"],
            tax_num="OTHER-CODE",
        )
        profile = self.create_profile()
        self.make_qualified(profile)

        customer = import_qualified_profile(profile)

        self.assertEqual(customer.pk, exact.pk)
        customer.refresh_from_db()
        self.assertEqual(customer.belong_uid, 8)

    def test_email_only_and_phone_only_contacts_import_without_fake_values(
        self,
    ):
        profile = self.create_profile(website="https://example.com")
        self.create_document(profile, "registry-public")
        self.create_enterprise_contact(
            profile,
            "website",
            name="",
            position="",
            phone="",
            email="sales@example.com",
        )
        self.create_enterprise_contact(
            profile,
            "tender-public",
            name="",
            position="",
            phone="13800138000",
            email="",
            type=EnterpriseContact.Type.PROCUREMENT,
            public_purpose="公开采购联系",
        )

        customer = import_qualified_profile(profile)

        contacts = list(customer.contacts.order_by("id"))
        self.assertEqual(len(contacts), 2)
        self.assertEqual(contacts[0].contact_person, "")
        self.assertEqual(contacts[0].phone, "")
        self.assertEqual(contacts[0].email, "sales@example.com")
        self.assertNotIn("未公开", {contact.phone for contact in contacts})

    def test_unpublished_phone_falls_back_to_verified_email_on_import(self):
        profile = self.create_profile(website="https://example.com")
        self.create_document(profile, "registry-public")
        self.create_enterprise_contact(
            profile,
            "website",
            phone="未公开",
            email="Sales@Example.com",
        )

        customer = import_qualified_profile(profile)

        imported = customer.contacts.get()
        self.assertEqual(imported.phone, "")
        self.assertEqual(imported.email, "sales@example.com")

    def test_private_purpose_contact_is_not_imported(self):
        profile = self.create_profile()
        admitted = self.create_enterprise_contact(profile, "website")
        self.create_enterprise_contact(
            profile,
            "tender-public",
            phone="13800138000",
            type=EnterpriseContact.Type.PROCUREMENT,
            public_purpose="私人联系",
        )
        self.create_document(profile, "registry-public")

        customer = import_qualified_profile(profile)

        imported = customer.contacts.get()
        self.assertEqual(imported.source_enterprise_contact, admitted)

    def test_manual_primary_contact_is_not_overwritten(
        self,
    ):
        profile = self.create_profile()
        source = self.create_enterprise_contact(profile, "website")
        self.create_document(profile, "registry-public")
        customer = Customer.objects.create(
            name="待认领客户",
            tax_num=profile.unified_credit_code,
        )
        manual = Contact.objects.create(
            customer=customer,
            contact_person="原主要联系人",
            phone=source.phone,
            is_primary=True,
        )

        imported_customer = import_qualified_profile(profile)

        manual.refresh_from_db()
        self.assertEqual(imported_customer.pk, customer.pk)
        self.assertTrue(manual.is_primary)
        self.assertEqual(manual.contact_person, "原主要联系人")
        self.assertEqual(manual.source_enterprise_contact, source)

    def test_failure_importing_contact_rolls_back_customer_and_profile_link(
        self,
    ):
        profile = self.create_profile()
        self.make_qualified(profile)

        with patch.object(Contact.objects, "create", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                import_qualified_profile(profile)

        self.assertFalse(Customer.objects.exists())
        profile.refresh_from_db()
        self.assertIsNone(profile.customer_id)

    def test_profile_is_selected_for_update(self):
        profile = self.create_profile()
        self.make_qualified(profile)

        original = EnterpriseProfile.objects.select_for_update
        with patch.object(
            EnterpriseProfile.objects,
            "select_for_update",
            wraps=original,
        ) as lock:
            import_qualified_profile(profile)

        lock.assert_called_once_with()

    def test_contact_database_requires_non_whitespace_phone_or_email(self):
        customer = Customer.objects.create(name="联系人约束测试")

        for phone, email in (("", None), ("   ", None), ("", "   ")):
            with self.subTest(phone=phone, email=email):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        Contact.objects.create(
                            customer=customer,
                            contact_person="只有姓名",
                            phone=phone,
                            email=email,
                            legacy_missing_channel=False,
                        )

        self.assertTrue(Contact._meta.get_field("contact_person").blank)
        self.assertTrue(Contact._meta.get_field("phone").blank)
        self.assertGreaterEqual(Contact._meta.get_field("phone").max_length, 100)

    def test_contact_save_rejects_forged_legacy_missing_channel(self):
        customer = Customer.objects.create(name="历史标记防伪测试")

        with self.assertRaises(ValidationError):
            Contact.objects.create(
                customer=customer,
                phone="13800138000",
                legacy_missing_channel=True,
            )

        contact = Contact.objects.create(
            customer=customer,
            phone="13800138000",
        )
        contact.legacy_missing_channel = True
        with self.assertRaises(ValidationError):
            contact.save()

        contact.refresh_from_db()
        self.assertFalse(contact.legacy_missing_channel)


@skipUnless(connection.vendor == 'postgresql', '需要 PostgreSQL 行锁与并发连接语义')
class PublicPoolConcurrencyTests(QualificationFixtureMixin, TransactionTestCase):
    reset_sequences = True

    def test_concurrent_imports_create_one_customer(self):
        profile = self.create_profile()
        self.make_qualified(profile)
        barrier = Barrier(2)

        def import_in_connection():
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return import_qualified_profile(profile.pk).pk
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            customer_ids = list(
                executor.map(lambda _: import_in_connection(), range(2))
            )

        self.assertEqual(len(set(customer_ids)), 1)
        self.assertEqual(Customer.objects.count(), 1)
        profile.refresh_from_db()
        self.assertEqual(profile.customer_id, customer_ids[0])


class CustomerContactMigrationTests(TransactionTestCase):
    migrate_from = ("customer", "0008_alter_customerfield_relation_type")
    migrate_to = ("customer", "0009_contact_public_purpose_and_more")

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([target])
        return executor.loader.project_state([target]).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_contact_migration_preserves_manual_channels_and_is_reversible(
        self,
    ):
        old_apps = self.migrate(self.migrate_from)
        customer_model = old_apps.get_model("customer", "Customer")
        contact_model = old_apps.get_model("customer", "Contact")
        customer = customer_model.objects.create(name="迁移手工客户")
        phone_contact = contact_model.objects.create(
            customer=customer,
            contact_person="电话联系人",
            phone="13800138000",
        )
        email_contact = contact_model.objects.create(
            customer=customer,
            contact_person="邮箱联系人",
            phone="",
            email="manual@example.com",
        )
        legacy_missing = contact_model.objects.create(
            customer=customer,
            contact_person="历史双空联系人",
            phone="",
            email=None,
        )

        new_apps = self.migrate(self.migrate_to)
        migrated_contact_model = new_apps.get_model("customer", "Contact")
        self.assertEqual(
            migrated_contact_model.objects.get(pk=phone_contact.pk).phone,
            "13800138000",
        )
        self.assertEqual(
            migrated_contact_model.objects.get(pk=email_contact.pk).email,
            "manual@example.com",
        )
        self.assertIsNotNone(
            migrated_contact_model._meta.get_field("source_enterprise_contact"),
        )
        migrated_legacy = migrated_contact_model.objects.get(pk=legacy_missing.pk)
        self.assertEqual(migrated_legacy.phone, "")
        self.assertIsNone(migrated_legacy.email)
        self.assertTrue(migrated_legacy.legacy_missing_channel)
        self.assertFalse(
            migrated_contact_model._meta.get_field(
                "legacy_missing_channel",
            ).editable,
        )
        long_phone = migrated_contact_model.objects.create(
            customer_id=customer.pk,
            contact_person="超长电话联系人",
            phone="12345678901234567890EXTRA",
        )

        reverted_apps = self.migrate(self.migrate_from)
        reverted_contact_model = reverted_apps.get_model("customer", "Contact")
        self.assertEqual(reverted_contact_model.objects.count(), 4)
        self.assertEqual(
            reverted_contact_model.objects.get(pk=long_phone.pk).phone,
            "12345678901234567890",
        )
        with self.assertRaises(FieldDoesNotExist):
            reverted_contact_model._meta.get_field("source_enterprise_contact")
