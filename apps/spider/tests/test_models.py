from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.test import TestCase
from django.utils import timezone

from apps.spider.models import (
    AcquisitionRun,
    AcquisitionStep,
    AcquisitionTask,
    EnterpriseCertificate,
    EnterpriseContact,
    EnterpriseDigitalProduct,
    EnterpriseFiling,
    EnterpriseFinancing,
    EnterpriseIPAsset,
    EnterpriseJobPosting,
    EnterpriseKeyPerson,
    EnterpriseNews,
    EnterpriseProfile,
    EnterpriseShareholder,
    EnterpriseTender,
    FieldEvidence,
    SourceDocument,
)


class AcquisitionModelTests(TestCase):
    def create_task(self):
        return AcquisitionTask.objects.create(
            name="上海自动化设备企业",
            target_description="采集上海自动化设备企业",
            target_count=20,
        )

    def create_profile(self, **overrides):
        values = {"name": "上海示例自动化有限公司"}
        values.update(overrides)
        return EnterpriseProfile.objects.create(**values)

    def create_document(self):
        observed_at = timezone.now() - timedelta(hours=1)
        document = SourceDocument.objects.create(
            source_key="company_website",
            source_url="https://example.com/about",
            source_record_key="about-page",
            observed_at=observed_at,
            content_hash="sha256:document-v1",
            content_text="统一社会信用代码：91310000TEST000001",
        )
        return document, observed_at

    def test_run_has_lease_fields_and_cancellable_state(self):
        task = self.create_task()
        now = timezone.now()
        run = AcquisitionRun.objects.create(
            task=task,
            status=AcquisitionRun.Status.RUNNING,
            lease_owner="worker-01",
            lease_expires_at=now + timedelta(minutes=5),
            heartbeat_at=now,
            cancel_requested_at=now,
            cursor={"company_website": "page-2"},
            progress={"completed": 4, "total": 20},
            stats={"documents": 8},
            error="",
        )

        run.refresh_from_db()
        self.assertEqual(run.lease_owner, "worker-01")
        self.assertEqual(run.cursor["company_website"], "page-2")
        self.assertIsNotNone(run.cancel_requested_at)
        self.assertIn(
            AcquisitionRun.Status.CANCELLED,
            AcquisitionRun.Status.values,
        )

    def test_credit_code_is_unique_only_when_non_empty(self):
        self.create_profile(unified_credit_code="")
        self.create_profile(name="上海空代码企业二", unified_credit_code="")
        self.create_profile(unified_credit_code="91310000TEST000001")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_profile(
                    name="上海重复代码企业",
                    unified_credit_code="91310000TEST000001",
                )

    def test_source_document_has_idempotent_identity(self):
        document, _ = self.create_document()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SourceDocument.objects.create(
                    source_key=document.source_key,
                    source_url=document.source_url,
                    source_record_key=document.source_record_key,
                    observed_at=timezone.now(),
                    content_hash=document.content_hash,
                    content_text=document.content_text,
                )

    def test_field_evidence_keeps_source_url_and_observed_time(self):
        profile = self.create_profile()
        document, observed_at = self.create_document()
        evidence = FieldEvidence.objects.create(
            profile=profile,
            document=document,
            field_name="unified_credit_code",
            field_value="91310000TEST000001",
            evidence_snippet="统一社会信用代码：91310000TEST000001",
            confidence="0.98",
            observed_at=observed_at,
            is_current=True,
            is_conflicting=False,
        )

        evidence.refresh_from_db()
        self.assertEqual(evidence.document.source_url, document.source_url)
        self.assertEqual(evidence.observed_at, observed_at)

    def test_contact_requires_public_source_url(self):
        contact = EnterpriseContact(
            profile=self.create_profile(),
            name="张经理",
            email="sales@example.com",
            type=EnterpriseContact.Type.BUSINESS,
            public_purpose="公开销售咨询",
            source_url="",
        )

        with self.assertRaisesMessage(ValidationError, "公开来源 URL"):
            contact.full_clean()

    def test_contact_requires_public_business_purpose(self):
        contact = EnterpriseContact(
            profile=self.create_profile(),
            name="张经理",
            phone="021-55550000",
            type=EnterpriseContact.Type.BUSINESS,
            public_purpose="",
            source_url="https://example.com/contact",
        )

        with self.assertRaisesMessage(ValidationError, "公开业务用途"):
            contact.full_clean()

    def test_contact_rejects_none_public_source_url_with_validation_error(self):
        contact = EnterpriseContact(
            profile=self.create_profile(),
            name="张经理",
            email="sales@example.com",
            type=EnterpriseContact.Type.BUSINESS,
            public_purpose="公开销售咨询",
            source_url=None,
        )

        with self.assertRaisesMessage(ValidationError, "公开来源 URL"):
            contact.full_clean()

    def test_contact_rejects_none_public_purpose_with_validation_error(self):
        contact = EnterpriseContact(
            profile=self.create_profile(),
            name="张经理",
            phone="021-55550000",
            type=EnterpriseContact.Type.BUSINESS,
            public_purpose=None,
            source_url="https://example.com/contact",
        )

        with self.assertRaisesMessage(ValidationError, "公开业务用途"):
            contact.full_clean()

    def test_task_allows_only_explicit_transitions(self):
        task = self.create_task()

        task.transition_to(AcquisitionTask.Status.QUEUED)
        task.refresh_from_db()
        self.assertEqual(task.status, AcquisitionTask.Status.QUEUED)

        with self.assertRaises(ValidationError):
            task.transition_to(AcquisitionTask.Status.COMPLETED)

        task.refresh_from_db()
        self.assertEqual(task.status, AcquisitionTask.Status.QUEUED)
        self.assertTrue(issubclass(AcquisitionTask.Status, models.TextChoices))

    def test_all_relational_business_models_are_available(self):
        repeated_models = (
            EnterpriseContact,
            EnterpriseShareholder,
            EnterpriseKeyPerson,
            EnterpriseTender,
            EnterpriseJobPosting,
            EnterpriseNews,
            EnterpriseIPAsset,
            EnterpriseFiling,
            EnterpriseFinancing,
            EnterpriseCertificate,
            EnterpriseDigitalProduct,
        )

        for model in repeated_models:
            with self.subTest(model=model.__name__):
                profile_field = model._meta.get_field("profile")
                self.assertIs(profile_field.related_model, EnterpriseProfile)
                self.assertFalse(
                    any(
                        isinstance(field, models.JSONField)
                        for field in model._meta.local_fields
                    )
                )

        self.assertIs(
            AcquisitionStep._meta.get_field("run").related_model,
            AcquisitionRun,
        )
