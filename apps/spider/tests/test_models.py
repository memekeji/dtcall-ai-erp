import hashlib
from datetime import timedelta
from decimal import Decimal

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, models, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from apps.spider.models import (
    AcquisitionRun,
    AcquisitionStep,
    AcquisitionTask,
    EnterpriseCertificate,
    EnterpriseContact,
    EnterpriseDigitalProduct,
    EnterpriseFiling,
    EnterpriseFilingExtraField,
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
        empty_profile = self.create_profile(unified_credit_code="")
        self.create_profile(name="上海空代码企业二", unified_credit_code="")
        whitespace_profile = self.create_profile(
            name="上海空白代码企业",
            unified_credit_code="   ",
        )
        self.create_profile(unified_credit_code="91310000TEST000001")

        empty_profile.refresh_from_db()
        whitespace_profile.refresh_from_db()
        self.assertIsNone(empty_profile.unified_credit_code)
        self.assertIsNone(whitespace_profile.unified_credit_code)
        credit_field = EnterpriseProfile._meta.get_field("unified_credit_code")
        self.assertTrue(credit_field.null)
        self.assertTrue(credit_field.unique)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_profile(
                    name="上海重复代码企业",
                    unified_credit_code="91310000TEST000001",
                )

    def test_profile_save_maintains_stable_normalized_identity_fields(self):
        profile = self.create_profile(
            name="上海星河科技（有限公司）",
            normalized_name="stale",
            unified_credit_code="9131-0101-ma02-xyz789",
            filing_domain="https://www.Example.com/company/about",
        )

        profile.refresh_from_db()
        self.assertEqual(profile.normalized_name, "上海星河科技有限公司")
        self.assertEqual(
            profile.normalized_credit_code,
            "91310101MA02XYZ789",
        )
        self.assertEqual(profile.filing_domain, "example.com")

        profile.name = "北京远山科技有限公司"
        profile.unified_credit_code = "9111 0101 MA01 ABC123"
        profile.filing_domain = "HTTPS://WWW.Alpha.Example.com/path"
        profile.save(
            update_fields={
                "name",
                "unified_credit_code",
                "filing_domain",
            },
        )
        profile.refresh_from_db()

        self.assertEqual(profile.normalized_name, "北京远山科技有限公司")
        self.assertEqual(
            profile.normalized_credit_code,
            "91110101MA01ABC123",
        )
        self.assertEqual(profile.filing_domain, "alpha.example.com")

    def test_source_document_has_idempotent_identity(self):
        document, _ = self.create_document()

        self.assertEqual(len(document.identity_hash), 64)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SourceDocument.objects.create(
                    source_key=" COMPANY_WEBSITE ",
                    source_url="HTTPS://EXAMPLE.COM/about#company",
                    source_record_key=" about-page ",
                    observed_at=timezone.now(),
                    content_hash=" SHA256:DOCUMENT-V1 ",
                    content_text=document.content_text,
                )

        identity_field = SourceDocument._meta.get_field("identity_hash")
        self.assertTrue(identity_field.unique)
        for constraint in SourceDocument._meta.constraints:
            self.assertNotIn("source_url", constraint.fields)

    def test_field_evidence_identity_uses_sha256_instead_of_text_field(self):
        profile = self.create_profile()
        document, observed_at = self.create_document()
        first = FieldEvidence.objects.create(
            profile=profile,
            document=document,
            field_name="registration_status",
            field_value="存续",
            observed_at=observed_at,
        )
        FieldEvidence.objects.create(
            profile=profile,
            document=document,
            field_name="registration_status",
            field_value="在营",
            observed_at=observed_at,
        )
        zero_value = FieldEvidence.objects.create(
            profile=profile,
            document=document,
            field_name="insured_employee_count",
            field_value=0,
            observed_at=observed_at,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FieldEvidence.objects.create(
                    profile=profile,
                    document=document,
                    field_name="registration_status",
                    field_value="存续",
                    observed_at=observed_at,
                )

        self.assertEqual(FieldEvidence.objects.count(), 3)
        first.refresh_from_db()
        self.assertEqual(
            first.field_value_hash,
            hashlib.sha256("存续".encode("utf-8")).hexdigest(),
        )
        zero_value.refresh_from_db()
        self.assertEqual(
            zero_value.field_value_hash,
            hashlib.sha256("0".encode("utf-8")).hexdigest(),
        )
        hash_field = FieldEvidence._meta.get_field("field_value_hash")
        self.assertIsInstance(hash_field, models.CharField)
        self.assertEqual(hash_field.max_length, 64)
        self.assertFalse(hash_field.editable)

        evidence_constraint = next(
            constraint
            for constraint in FieldEvidence._meta.constraints
            if constraint.name == "spider_evidence_value_uniq"
        )
        self.assertEqual(
            evidence_constraint.fields,
            (
                "profile",
                "document",
                "field_name",
                "field_value_hash",
            ),
        )
        for field_name in evidence_constraint.fields:
            self.assertNotIsInstance(
                FieldEvidence._meta.get_field(field_name),
                models.TextField,
            )

    def test_enterprise_identity_lock_model_exists(self):
        spider_models = apps.get_app_config("spider").get_models()
        model_names = {model.__name__ for model in spider_models}

        self.assertIn("EnterpriseIdentityLock", model_names)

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

    def test_contact_rejects_none_public_source_url(self):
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

    def test_contact_requires_at_least_one_public_identity(self):
        contact = EnterpriseContact(
            profile=self.create_profile(),
            name="",
            phone="",
            email="",
            public_purpose="公开业务咨询",
            source_url="https://example.com/contact",
        )

        with self.assertRaisesMessage(ValidationError, "姓名、电话或邮箱"):
            contact.full_clean()

    def test_contact_database_constraints_reject_missing_public_fields(self):
        profile = self.create_profile()
        invalid_contacts = (
            {
                "name": "张经理",
                "source_url": "",
                "public_purpose": "公开销售咨询",
            },
            {
                "name": "张经理",
                "source_url": "https://example.com/contact",
                "public_purpose": "",
            },
            {
                "name": "",
                "phone": "",
                "email": "",
                "source_url": "https://example.com/contact",
                "public_purpose": "公开销售咨询",
            },
        )

        for values in invalid_contacts:
            with self.subTest(values=values):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        EnterpriseContact.objects.create(
                            profile=profile,
                            **values,
                        )

    def test_contact_database_rejects_whitespace_only_source_url(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EnterpriseContact.objects.create(
                    profile=self.create_profile(),
                    name="张经理",
                    source_url="   ",
                    public_purpose="公开销售咨询",
                )

    def test_contact_database_rejects_whitespace_only_public_purpose(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EnterpriseContact.objects.create(
                    profile=self.create_profile(),
                    name="张经理",
                    source_url="https://example.com/contact",
                    public_purpose="   ",
                )

    def test_contact_database_rejects_whitespace_only_public_identity(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EnterpriseContact.objects.create(
                    profile=self.create_profile(),
                    name="   ",
                    phone=" ",
                    email="  ",
                    source_url="https://example.com/contact",
                    public_purpose="公开销售咨询",
                )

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

    def test_task_transition_rejects_stale_instance(self):
        task = self.create_task()
        stale_task = AcquisitionTask.objects.get(pk=task.pk)
        task.transition_to(AcquisitionTask.Status.QUEUED)

        with self.assertRaisesMessage(ValidationError, "状态已发生变化"):
            stale_task.transition_to(AcquisitionTask.Status.CANCELLED)

        stale_task.refresh_from_db()
        self.assertEqual(stale_task.status, AcquisitionTask.Status.QUEUED)

    def test_repeated_record_retry_identity_prevents_duplicates(self):
        profile = self.create_profile()
        document, _ = self.create_document()
        values = {
            "profile": profile,
            "source_document": document,
            "source_record_key": "contact-sales-01",
            "name": "张经理",
            "email": "sales@example.com",
            "public_purpose": "公开销售咨询",
            "source_url": "https://example.com/contact",
        }
        EnterpriseContact.objects.create(**values)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EnterpriseContact.objects.create(**values)

        legacy_values = {
            key: value
            for key, value in values.items()
            if key not in {"source_document", "source_record_key"}
        }
        EnterpriseContact.objects.create(**legacy_values)
        EnterpriseContact.objects.create(**legacy_values)

    def test_retry_identity_rejects_key_without_source_document(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EnterpriseContact.objects.create(
                    profile=self.create_profile(),
                    source_record_key="contact-sales-01",
                    name="张经理",
                    source_url="https://example.com/contact",
                    public_purpose="公开销售咨询",
                )

    def test_retry_identity_rejects_source_document_without_key(self):
        document, _ = self.create_document()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EnterpriseContact.objects.create(
                    profile=self.create_profile(),
                    source_document=document,
                    name="张经理",
                    source_url="https://example.com/contact",
                    public_purpose="公开销售咨询",
                )

    def test_quality_ranges_are_validated_by_models(self):
        profile = self.create_profile()
        document, observed_at = self.create_document()
        invalid_instances = (
            (
                EnterpriseProfile(
                    name="完整度越界企业",
                    completeness=Decimal("1.0001"),
                ),
                "completeness",
            ),
            (
                EnterpriseProfile(
                    name="可信度越界企业",
                    confidence=Decimal("-0.0001"),
                ),
                "confidence",
            ),
            (
                FieldEvidence(
                    profile=profile,
                    document=document,
                    field_name="name",
                    field_value=profile.name,
                    observed_at=observed_at,
                    confidence=Decimal("1.0001"),
                ),
                "confidence",
            ),
            (
                EnterpriseContact(
                    profile=profile,
                    name="张经理",
                    source_url="https://example.com/contact",
                    public_purpose="公开销售咨询",
                    confidence=Decimal("-0.0001"),
                ),
                "confidence",
            ),
            (
                EnterpriseShareholder(
                    profile=profile,
                    name="示例股东",
                    ownership_ratio=Decimal("100.0001"),
                ),
                "ownership_ratio",
            ),
        )

        for instance, field_name in invalid_instances:
            with self.subTest(model=type(instance).__name__, field=field_name):
                with self.assertRaises(ValidationError) as context:
                    instance.full_clean()
                self.assertIn(field_name, context.exception.message_dict)

    def test_quality_ranges_are_enforced_by_database(self):
        invalid_profiles = (
            {
                "name": "完整度数据库越界企业",
                "completeness": Decimal("1.0001"),
            },
            {
                "name": "可信度数据库越界企业",
                "confidence": Decimal("-0.0001"),
            },
        )
        for values in invalid_profiles:
            with self.subTest(values=values):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        EnterpriseProfile.objects.create(**values)

        profile = self.create_profile()
        document, observed_at = self.create_document()
        invalid_records = (
            (
                FieldEvidence.objects,
                {
                    "profile": profile,
                    "document": document,
                    "field_name": "name",
                    "field_value": profile.name,
                    "observed_at": observed_at,
                    "confidence": Decimal("1.0001"),
                },
            ),
            (
                EnterpriseContact.objects,
                {
                    "profile": profile,
                    "name": "张经理",
                    "source_url": "https://example.com/contact",
                    "public_purpose": "公开销售咨询",
                    "confidence": Decimal("-0.0001"),
                },
            ),
            (
                EnterpriseShareholder.objects,
                {
                    "profile": profile,
                    "name": "示例股东",
                    "ownership_ratio": Decimal("100.0001"),
                },
            ),
        )
        for manager, values in invalid_records:
            with self.subTest(model=manager.model.__name__):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        manager.create(**values)

    def test_tender_crud_cascade_and_source_provenance(self):
        profile = self.create_profile()
        document, _ = self.create_document()
        tender = EnterpriseTender.objects.create(
            profile=profile,
            source_document=document,
            source_record_key="tender-2026-001",
            source_url=document.source_url,
            project_name="自动化生产线采购项目",
            amount=Decimal("100000.00"),
        )

        tender.amount = Decimal("120000.00")
        tender.save(update_fields=["amount", "updated_at"])
        tender.refresh_from_db()
        self.assertEqual(tender.amount, Decimal("120000.00"))
        self.assertEqual(
            tender.source_document.source_url,
            document.source_url,
        )

        profile.delete()
        self.assertFalse(
            EnterpriseTender.objects.filter(pk=tender.pk).exists(),
        )
        self.assertTrue(SourceDocument.objects.filter(pk=document.pk).exists())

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

    def test_filing_extra_fields_are_normalized_rows(self):
        profile = self.create_profile()
        filing = EnterpriseFiling.objects.create(
            profile=profile,
            source_url="https://example.com/filing",
            domain="example.com",
        )
        EnterpriseFilingExtraField.objects.create(
            filing=filing,
            name="接入服务商",
            value="阿里云",
        )

        self.assertEqual(filing.extra_fields, {"接入服务商": "阿里云"})
        self.assertEqual(filing.extra_field_rows.count(), 1)


class FieldEvidenceReverseMigrationTests(TransactionTestCase):
    migrate_from = ("spider", "0002_acquisition_platform")
    migrate_to = (
        "spider",
        "0004_enterpriseprofile_normalized_credit_code",
    )

    def _migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([target])
        return executor.loader.project_state([target]).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes("spider")
        executor.migrate(latest)
        super().tearDown()

    def test_reverse_migration_deduplicates_values_before_old_constraint(self):
        old_apps = self._migrate(self.migrate_from)
        profile_model = old_apps.get_model("spider", "EnterpriseProfile")
        document_model = old_apps.get_model("spider", "SourceDocument")
        evidence_model = old_apps.get_model("spider", "FieldEvidence")
        profile = profile_model.objects.create(
            name="迁移审计（企业）",
            normalized_name="",
            unified_credit_code="9131-0101-ma02-xyz789",
            filing_domain="https://www.Example.com/company/about",
        )
        document = document_model.objects.create(
            source_key="registry-public",
            source_url="https://example.com/company/migration",
            observed_at=timezone.now(),
            content_hash="migration-document",
        )
        evidence_model.objects.create(
            profile=profile,
            document=document,
            field_name="registration_status",
            field_value="旧审计值",
            confidence=Decimal("0.99"),
            observed_at=timezone.now(),
            is_current=False,
        )

        new_apps = self._migrate(self.migrate_to)
        new_profile_model = new_apps.get_model("spider", "EnterpriseProfile")
        new_evidence_model = new_apps.get_model("spider", "FieldEvidence")
        migrated_profile = new_profile_model.objects.get(pk=profile.pk)
        self.assertEqual(migrated_profile.normalized_name, "迁移审计企业")
        self.assertEqual(
            migrated_profile.normalized_credit_code,
            "91310101MA02XYZ789",
        )
        self.assertEqual(migrated_profile.filing_domain, "example.com")
        current_value = "当前审计值"
        current_value_bytes = current_value.encode("utf-8")
        current_value_hash = hashlib.sha256(current_value_bytes).hexdigest()
        new_evidence_model.objects.create(
            profile_id=profile.pk,
            document_id=document.pk,
            field_name="registration_status",
            field_value=current_value,
            field_value_hash=current_value_hash,
            confidence=Decimal("0.10"),
            observed_at=timezone.now() - timedelta(days=1),
            is_current=True,
        )

        try:
            reverted_apps = self._migrate(self.migrate_from)
        except IntegrityError as exc:
            self.fail(
                "reverse migration must deduplicate evidence before restoring "
                f"the old unique constraint: {exc}"
            )
        reverted_evidence_model = reverted_apps.get_model(
            "spider",
            "FieldEvidence",
        )
        remaining = reverted_evidence_model.objects.get(
            profile_id=profile.pk,
            document_id=document.pk,
            field_name="registration_status",
        )
        self.assertEqual(remaining.field_value, "当前审计值")
        self.assertTrue(remaining.is_current)
