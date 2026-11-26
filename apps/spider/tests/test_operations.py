import json
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.spider.models import EnterpriseProfile, FieldEvidence, SourceDocument


class AcquisitionOperationsTests(TestCase):
    def test_readiness_json_reports_sources_and_required_failures(self):
        output = StringIO()

        call_command("check_acquisition_readiness", "--json", stdout=output)

        report = json.loads(output.getvalue())
        self.assertIn(
            report["status"],
            {"ready", "degraded", "disabled", "blocked"},
        )
        self.assertIn("worker", report["components"])
        self.assertIn("sources", report["components"])
        with self.assertRaises(CommandError):
            call_command(
                "check_acquisition_readiness",
                "--require",
                "worker",
                stdout=StringIO(),
            )

    def test_purge_source_documents_preserves_identity_and_evidence(self):
        observed_at = timezone.now() - timedelta(days=100)
        document = SourceDocument.objects.create(
            source_key="website",
            source_url="https://example.com/about",
            observed_at=observed_at,
            content_hash="content-hash",
            status=SourceDocument.Status.EXTRACTED,
            content_text="公开联系人原文",
            metadata={"response_headers": {"server": "example"}},
        )
        SourceDocument.objects.filter(pk=document.pk).update(
            created_at=observed_at,
        )
        profile = EnterpriseProfile.objects.create(name="测试企业")
        evidence = FieldEvidence.objects.create(
            profile=profile,
            document=document,
            field_name="legal_person",
            field_value="张三",
            evidence_snippet="法定代表人：张三",
            confidence="0.9000",
            observed_at=observed_at,
        )

        call_command("purge_source_documents", "--days", "90")

        document.refresh_from_db()
        evidence.refresh_from_db()
        self.assertEqual(document.content_text, "")
        self.assertEqual(document.metadata, {})
        self.assertEqual(document.content_hash, "content-hash")
        self.assertEqual(document.status, SourceDocument.Status.EXTRACTED)
        self.assertEqual(evidence.document_id, document.pk)
        self.assertEqual(
            evidence.field_value_hash,
            evidence.build_field_value_hash("张三"),
        )
