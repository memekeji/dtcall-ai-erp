import hashlib
from datetime import date, datetime, timedelta, timezone as datetime_timezone
from unittest.mock import patch

from django.test import TestCase

from apps.spider.connectors.base import FetchedDocument, FieldCandidate
from apps.spider.models import EnterpriseProfile, FieldEvidence, SourceDocument
from apps.spider.services.entity_resolution import (
    ResolutionStatus,
    normalize_company_name,
    normalize_date,
    normalize_domain,
    normalize_phone,
    resolve_enterprise,
)
from apps.spider.services.evidence import ingest_evidence


class EvidencePipelineTests(TestCase):
    observed_at = datetime(2026, 7, 17, 8, 0, tzinfo=datetime_timezone.utc)

    def _document(
        self,
        *,
        source_key="website",
        source_url="https://example.com/about",
        content=b"enterprise evidence",
        observed_at=None,
    ):
        return FetchedDocument(
            source_key=source_key,
            source_url=source_url,
            observed_at=observed_at or self.observed_at,
            content=content,
            content_type="text/html",
            content_hash=hashlib.sha256(content).hexdigest(),
        )

    def _candidate(self, document, field_name, value, *, confidence=0.9):
        return FieldCandidate(
            source_key=document.source_key,
            source_url=document.source_url,
            observed_at=document.observed_at,
            field_name=field_name,
            value=value,
            evidence_snippet=f"{field_name}: {value}",
            confidence=confidence,
        )

    def test_identity_fields_are_normalized_deterministically(self):
        self.assertEqual(
            normalize_company_name("上海星河科技（有限公司）"),
            "上海星河科技有限公司",
        )
        self.assertEqual(
            normalize_domain("HTTPS://WWW.Example.COM/company"),
            "example.com",
        )
        self.assertEqual(normalize_phone("+86 138-0013-8000"), "13800138000")
        self.assertEqual(normalize_date("2026年7月17日"), date(2026, 7, 17))

    def test_credit_code_match_has_priority(self):
        credit_match = EnterpriseProfile.objects.create(
            name="北京星河科技有限公司",
            normalized_name="北京星河科技有限公司",
            unified_credit_code="91110101MA01ABC123",
            legal_person="李四",
            registered_address="北京市海淀区知春路 1 号",
        )
        EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
            legal_person="张三",
            registered_address="上海市浦东新区世纪大道 1 号",
        )

        result = resolve_enterprise(
            {
                "enterprise_name": "上海星河科技有限公司",
                "unified_credit_code": " 91110101ma01abc123 ",
                "legal_person": "张三",
                "registered_address": "上海市浦东新区世纪大道1号",
            }
        )

        self.assertEqual(result.status, ResolutionStatus.MATCHED)
        self.assertEqual(result.profile, credit_match)
        self.assertEqual(result.reason, "credit_code_exact")

    def test_name_address_legal_person_score_requires_threshold(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            legal_person="张三",
            registered_address="上海市浦东新区世纪大道 1 号",
        )

        matched = resolve_enterprise(
            {
                "enterprise_name": "上海星河科技（有限公司）",
                "registered_address": "上海市浦东新区世纪大道1号",
                "legal_person": " 张三 ",
            }
        )
        below_threshold = resolve_enterprise(
            {
                "enterprise_name": "上海星河科技有限公司",
                "registered_address": "上海市浦东新区世纪大道1号",
                "legal_person": "李四",
            }
        )

        self.assertEqual(matched.status, ResolutionStatus.MATCHED)
        self.assertEqual(matched.profile, profile)
        self.assertEqual(matched.score, 1.0)
        self.assertEqual(below_threshold.status, ResolutionStatus.REVIEW)
        self.assertEqual(below_threshold.score, 0.8)

    def test_low_score_creates_review_candidate_instead_of_merge(self):
        existing = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            legal_person="张三",
            registered_address="上海市浦东新区世纪大道 1 号",
        )
        document = self._document(content=b"similar company")
        candidates = (
            self._candidate(
                document,
                "enterprise_name",
                "上海星河科技有限公司",
            ),
            self._candidate(
                document,
                "registered_address",
                "上海市徐汇区漕溪北路8号",
            ),
            self._candidate(document, "legal_person", "李四"),
        )

        result = ingest_evidence(
            document,
            candidates,
            source_record_key="record-1",
        )

        self.assertEqual(result.resolution.status, ResolutionStatus.REVIEW)
        self.assertIsNone(result.profile)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)
        existing.refresh_from_db()
        self.assertEqual(existing.legal_person, "张三")
        stored = SourceDocument.objects.get()
        self.assertEqual(stored.status, SourceDocument.Status.REJECTED)
        self.assertEqual(
            stored.metadata["resolution"]["reason"], "score_below_threshold"
        )
        self.assertEqual(stored.metadata["resolution"]["status"], "review")
        self.assertEqual(len(stored.metadata["field_candidates"]), 3)

    def test_conflicting_values_keep_both_evidences(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
        )
        first = self._document(content=b"old address")
        second = self._document(
            source_key="registry-public",
            source_url="https://www.gsxt.gov.cn/company/1",
            content=b"new address",
            observed_at=self.observed_at + timedelta(days=1),
        )

        ingest_evidence(
            first,
            (
                self._candidate(
                    first, "unified_credit_code", profile.unified_credit_code
                ),
                self._candidate(
                    first, "registered_address", "上海市浦东新区世纪大道1号"
                ),
            ),
            source_record_key="company-1",
        )
        ingest_evidence(
            second,
            (
                self._candidate(
                    second, "unified_credit_code", profile.unified_credit_code
                ),
                self._candidate(
                    second, "registered_address", "上海市徐汇区漕溪北路8号"
                ),
            ),
            source_record_key="company-1",
        )

        evidences = FieldEvidence.objects.filter(
            profile=profile,
            field_name="registered_address",
        ).order_by("observed_at")
        self.assertEqual(evidences.count(), 2)
        self.assertTrue(all(item.is_conflicting for item in evidences))
        self.assertEqual(
            {item.document.source_url for item in evidences},
            {first.source_url, second.source_url},
        )

    def test_one_document_keeps_multiple_values_for_same_canonical_field(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
        )
        document = self._document(content=b"two registered addresses")

        ingest_evidence(
            document,
            (
                self._candidate(
                    document,
                    "unified_credit_code",
                    profile.unified_credit_code,
                ),
                self._candidate(
                    document,
                    "registered_address",
                    "上海市浦东新区世纪大道1号",
                ),
                self._candidate(
                    document,
                    "address",
                    "上海市徐汇区漕溪北路8号",
                ),
                self._candidate(
                    document,
                    "registered_address",
                    "上海市浦东新区世纪大道1号",
                ),
            ),
            source_record_key="company-two-addresses",
        )

        evidences = FieldEvidence.objects.filter(
            profile=profile,
            field_name="registered_address",
        )
        self.assertEqual(evidences.count(), 2)
        self.assertEqual(
            {item.field_value for item in evidences},
            {
                "上海市浦东新区世纪大道1号",
                "上海市徐汇区漕溪北路8号",
            },
        )
        self.assertTrue(all(item.is_conflicting for item in evidences))

    def test_equal_rank_conflict_winner_is_independent_of_ingest_order(self):
        def current_value(order):
            profile = EnterpriseProfile.objects.create(
                name="上海星河科技有限公司",
                normalized_name="上海星河科技有限公司",
                unified_credit_code="91310101MA02XYZ789",
            )
            observations = {
                "a": (b"address-a", "上海市浦东新区世纪大道1号"),
                "b": (b"address-b", "上海市徐汇区漕溪北路8号"),
            }
            for key in order:
                content, address = observations[key]
                document = self._document(content=content)
                ingest_evidence(
                    document,
                    (
                        self._candidate(
                            document,
                            "unified_credit_code",
                            profile.unified_credit_code,
                        ),
                        self._candidate(
                            document,
                            "registered_address",
                            address,
                        ),
                    ),
                    source_record_key=f"equal-rank-{key}",
                )
            winner = FieldEvidence.objects.get(
                profile=profile,
                field_name="registered_address",
                is_current=True,
            ).field_value
            profile.delete()
            SourceDocument.objects.all().delete()
            return winner

        self.assertEqual(current_value("ab"), current_value("ba"))

    def test_newer_authoritative_value_becomes_current(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
        )
        website = self._document(content=b"website representative")
        registry = self._document(
            source_key="registry-public",
            source_url="https://www.gsxt.gov.cn/company/1",
            content=b"registry representative",
            observed_at=self.observed_at + timedelta(days=30),
        )

        ingest_evidence(
            website,
            (
                self._candidate(
                    website, "unified_credit_code", profile.unified_credit_code
                ),
                self._candidate(
                    website,
                    "legal_person",
                    "李四",
                    confidence=0.95,
                ),
            ),
            source_record_key="company-1",
        )
        ingest_evidence(
            registry,
            (
                self._candidate(
                    registry,
                    "unified_credit_code",
                    profile.unified_credit_code,
                ),
                self._candidate(
                    registry,
                    "legal_person",
                    "张三",
                    confidence=0.9,
                ),
            ),
            source_record_key="company-1",
        )

        profile.refresh_from_db()
        current = FieldEvidence.objects.get(
            profile=profile,
            field_name="legal_person",
            is_current=True,
        )
        self.assertEqual(profile.legal_person, "张三")
        self.assertEqual(current.field_value, "张三")
        self.assertEqual(current.document.source_key, "registry-public")

    def test_same_document_hash_is_idempotent(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
        )
        document = self._document(content=b"stable registry record")
        candidates = (
            self._candidate(
                document, "unified_credit_code", profile.unified_credit_code
            ),
            self._candidate(document, "legal_person", "张三"),
        )

        first = ingest_evidence(
            document,
            candidates,
            source_record_key="company-1",
        )
        second = ingest_evidence(
            document,
            candidates,
            source_record_key="company-1",
        )

        self.assertFalse(first.idempotent)
        self.assertTrue(second.idempotent)
        self.assertEqual(first.document.pk, second.document.pk)
        self.assertEqual(SourceDocument.objects.count(), 1)
        evidences = FieldEvidence.objects.filter(profile=profile)
        self.assertEqual(evidences.count(), 2)
        self.assertEqual(first.document.content_hash, document.content_hash)
        self.assertEqual(first.document.source_record_key, "company-1")

    def test_concurrent_identity_winner_is_reused(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
        )
        document = self._document(content=b"concurrent registry record")
        source_record_key = "concurrent-company-1"
        existing = SourceDocument.objects.create(
            source_key=document.source_key,
            source_url=document.source_url,
            observed_at=document.observed_at.replace(tzinfo=None),
            content_hash=document.content_hash,
            source_record_key=source_record_key,
            status=SourceDocument.Status.EXTRACTED,
            metadata={
                "resolution": {
                    "status": "matched",
                    "reason": "credit_code_exact",
                    "score": 1.0,
                    "hard_conflict": False,
                    "profile_id": profile.pk,
                }
            },
        )

        with patch.object(
            SourceDocument.objects,
            "get_or_create",
            return_value=(existing, False),
        ) as raced_get_or_create:
            result = ingest_evidence(
                document,
                (),
                source_record_key=source_record_key,
            )

        raced_get_or_create.assert_called_once()
        self.assertTrue(result.idempotent)
        self.assertEqual(result.document, existing)
        self.assertEqual(SourceDocument.objects.count(), 1)
