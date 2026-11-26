from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.customer.models import Contact, Customer
from apps.spider.connectors.base import (
    ComplianceDeclaration,
    Connector,
    ConnectorCapabilities,
    ConnectorHealth,
    DiscoveredCandidate,
    FetchedDocument,
    FieldCandidate,
    SourceAccessRestricted,
)
from apps.spider.connectors.registry import ConnectorRegistry
from apps.spider.models import (
    AcquisitionRun,
    AcquisitionStep,
    AcquisitionTask,
    EnterpriseContact,
    EnterpriseProfile,
    FieldEvidence,
    SourceDocument,
)
from apps.spider.services.leases import claim_next_run
from apps.spider.services.orchestrator import AcquisitionOrchestrator
from apps.spider.services.public_pool import import_qualified_profile
from apps.spider.services.readiness import build_readiness_report
from apps.spider.views import _serialize_task


class StubConnector(Connector):
    compliance = ComplianceDeclaration(
        allows_automated_access=True,
        terms_url="https://example.com/terms",
    )

    def __init__(self, key, *, candidates=(), available=True, restricted=False):
        self.key = key
        self.enabled = True
        self._candidates = tuple(candidates)
        self._available = available
        self._restricted = restricted

    def discover(self, spec, cursor=None):
        if self._restricted:
            raise SourceAccessRestricted("来源拒绝自动访问")
        return self._candidates, None

    def fetch(self, candidate):
        return FetchedDocument(
            source_key=self.key,
            source_url=candidate.source_url,
            observed_at=candidate.observed_at,
            content=b"Acme public company profile",
            content_type="text/plain",
        )

    def extract(self, document):
        return (
            FieldCandidate(
                source_key=self.key,
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="name",
                value="示例科技有限公司",
                evidence_snippet="示例科技有限公司",
                confidence=0.95,
            ),
        )

    def health_check(self):
        return ConnectorHealth(
            available=self._available,
            detail="可访问" if self._available else "健康检查失败",
            checked_at=timezone.now(),
        )

    def capabilities(self):
        return ConnectorCapabilities(fields=("name",))


class AcquisitionOutcomeTests(TestCase):
    def _run(self, connectors):
        task = AcquisitionTask.objects.create(
            name="华东制造企业",
            target_description="华东制造企业",
            target_count=10,
            target_spec={"keywords": ["制造"]},
            source_config={"sources": [item.key for item in connectors]},
            status=AcquisitionTask.Status.QUEUED,
            next_run_at=timezone.now(),
        )
        run = claim_next_run("test-worker")
        orchestrator = AcquisitionOrchestrator(
            registry=ConnectorRegistry(connectors),
            max_retries=1,
        )
        orchestrator.process_run(run.pk, "test-worker", run.attempt)
        run.refresh_from_db()
        task.refresh_from_db()
        return task, run

    def test_all_empty_sources_fail_truthfully_and_keep_readiness_snapshot(self):
        task, run = self._run((StubConnector("empty-source"),))

        step = run.steps.get()
        self.assertEqual(task.status, AcquisitionTask.Status.FAILED)
        self.assertEqual(run.status, AcquisitionRun.Status.FAILED)
        self.assertEqual(step.stats["outcome"], "empty")
        self.assertEqual(run.stats["outcomes"], {"empty": 1})
        self.assertEqual(
            run.stats["readiness_snapshot"]["components"]["sources"]
            ["empty-source"]["status"],
            "degraded",
        )
        self.assertTrue(run.stats["fallback_suggestions"])
        self.assertIn("未采集到", run.error)

    def test_documents_plus_unavailable_source_finish_partial(self):
        candidate = DiscoveredCandidate(
            source_key="working-source",
            source_url="https://example.com/company/1",
            source_record_key="company-1",
            observed_at=timezone.now(),
        )
        task, run = self._run(
            (
                StubConnector("working-source", candidates=(candidate,)),
                StubConnector("blocked-source", restricted=True),
            )
        )

        outcomes = {
            step.source_key: step.stats["outcome"] for step in run.steps.all()
        }
        self.assertEqual(task.status, AcquisitionTask.Status.PARTIAL)
        self.assertEqual(run.status, AcquisitionRun.Status.PARTIAL)
        self.assertEqual(outcomes["working-source"], "success")
        self.assertEqual(outcomes["blocked-source"], "unavailable")
        self.assertEqual(run.stats["documents"], 1)
        self.assertTrue(
            any("blocked-source" in item for item in run.stats["fallback_suggestions"])
        )

    def test_source_outcome_classification_is_explicit(self):
        classify = AcquisitionOrchestrator._step_outcome
        cases = (
            (AcquisitionStep.Status.COMPLETED, {"processed": 2}, "success"),
            (AcquisitionStep.Status.COMPLETED, {"processed": 0}, "empty"),
            (
                AcquisitionStep.Status.FAILED,
                {"failure_reason": "source_unavailable"},
                "unavailable",
            ),
            (
                AcquisitionStep.Status.FAILED,
                {"failure_reason": "rate_limited"},
                "rate_limited",
            ),
            (
                AcquisitionStep.Status.FAILED,
                {"failure_reason": "invalid_data"},
                "invalid_data",
            ),
            (
                AcquisitionStep.Status.FAILED,
                {"failure_reason": "unexpected_error"},
                "failed",
            ),
        )
        for status, stats, expected in cases:
            with self.subTest(expected=expected):
                step = AcquisitionStep(status=status, stats=stats)
                self.assertEqual(classify(step), expected)


class AcquisitionReadinessTests(TestCase):
    def test_report_combines_worker_and_source_state(self):
        task = AcquisitionTask.objects.create(
            name="待处理任务",
            target_description="待处理任务",
            status=AcquisitionTask.Status.QUEUED,
        )
        AcquisitionRun.objects.create(task=task)
        registry = ConnectorRegistry((StubConnector("healthy-source"),))

        report = build_readiness_report(
            registry,
            now=timezone.now(),
            worker_freshness=timedelta(minutes=5),
            source_freshness=timedelta(days=7),
        )

        self.assertEqual(report["components"]["worker"]["status"], "blocked")
        self.assertEqual(
            report["components"]["sources"]["healthy-source"]["status"],
            "degraded",
        )
        self.assertEqual(report["status"], "blocked")

    def test_task_payload_exposes_outcomes_readiness_and_recovery_guidance(self):
        task = AcquisitionTask.objects.create(
            name="来源状态展示",
            target_description="来源状态展示",
            status=AcquisitionTask.Status.FAILED,
        )
        run = AcquisitionRun.objects.create(
            task=task,
            status=AcquisitionRun.Status.FAILED,
            stats={
                "outcomes": {"empty": 1},
                "fallback_suggestions": ["补充地区关键词后重试"],
                "readiness_snapshot": {
                    "status": "degraded",
                    "components": {"worker": {}, "sources": {}},
                },
            },
        )
        AcquisitionStep.objects.create(
            run=run,
            source_key="registry-public",
            status=AcquisitionStep.Status.COMPLETED,
            stats={
                "processed": 0,
                "outcome": "empty",
                "suggestion": "放宽企业关键词",
            },
        )

        payload = _serialize_task(task, include_steps=True)

        self.assertEqual(payload["outcome_counts"], {"empty": 1})
        self.assertEqual(payload["readiness_snapshot"]["status"], "degraded")
        self.assertEqual(payload["fallback_suggestions"], ["补充地区关键词后重试"])
        self.assertEqual(payload["steps"][0]["outcome_display"], "空结果")
        self.assertEqual(payload["steps"][0]["suggestion"], "放宽企业关键词")


class PublicPoolIdempotencyTests(TestCase):
    def test_qualified_profile_imports_customer_and_contact_once(self):
        now = timezone.now()
        profile = EnterpriseProfile.objects.create(
            name="幂等科技有限公司",
            unified_credit_code="91310000MA1234567X",
            legal_person="张三",
            establishment_date=now.date(),
            registered_capital="1000万元",
            registered_address="上海市浦东新区测试路1号",
            business_scope="软件开发与技术服务",
            filing_domain="idempotent.example.com",
        )
        documents = []
        for source_key in ("registry-public", "website"):
            document = SourceDocument.objects.create(
                source_key=source_key,
                source_url=f"https://{source_key}.example.com/company/1",
                source_record_key=f"{source_key}-1",
                observed_at=now,
                content_hash=("a" if source_key == "registry-public" else "b") * 64,
                status=SourceDocument.Status.EXTRACTED,
            )
            FieldEvidence.objects.create(
                profile=profile,
                document=document,
                field_name="name",
                field_value=profile.name,
                evidence_snippet=profile.name,
                confidence="0.95",
                observed_at=now,
            )
            documents.append(document)
        EnterpriseContact.objects.create(
            profile=profile,
            source_document=documents[1],
            source_record_key="contact-1",
            source_url=documents[1].source_url,
            observed_at=now,
            name="李经理",
            position="销售经理",
            phone="13800138000",
            email="sales@idempotent.example.com",
            type=EnterpriseContact.Type.SALES,
            public_purpose="官网公开业务咨询",
            verification_status=EnterpriseContact.VerificationStatus.VERIFIED,
            confidence="0.95",
        )

        first = import_qualified_profile(profile)
        second = import_qualified_profile(profile.pk)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Customer.objects.filter(pk=first.pk).count(), 1)
        self.assertEqual(Contact.objects.filter(customer=first).count(), 1)
        self.assertEqual(
            Contact.objects.get(customer=first).source_enterprise_contact_id,
            profile.enterprisecontacts.get().pk,
        )
