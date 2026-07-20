import hashlib
import queue
import threading
from datetime import date, datetime, timedelta, timezone as datetime_timezone
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from apps.spider.connectors.base import (
    FetchedDocument,
    FieldCandidate,
    InvalidSourceData,
)
from apps.spider.models import (
    EnterpriseIdentityLock,
    EnterpriseProfile,
    FieldEvidence,
    SourceDocument,
)
from apps.spider.services.entity_resolution import (
    ResolutionStatus,
    normalize_company_name,
    normalize_date,
    normalize_domain,
    normalize_phone,
    resolve_enterprise,
)
from apps.spider.services import evidence as evidence_service
from apps.spider.services.evidence import ingest_evidence
from apps.spider.services.field_fusion import _confidence, _stored_confidence


class EvidencePipelineTests(TestCase):
    observed_at = datetime(2026, 7, 17, 8, 0, tzinfo=datetime_timezone.utc)

    def _document(
        self,
        *,
        source_key="website",
        source_url="https://example.com/about",
        content=b"enterprise evidence",
        observed_at=None,
        content_hash=None,
        metadata=None,
    ):
        if content_hash is None:
            content_hash = hashlib.sha256(content).hexdigest()
        return FetchedDocument(
            source_key=source_key,
            source_url=source_url,
            observed_at=observed_at or self.observed_at,
            content=content,
            content_type="text/html",
            content_hash=content_hash,
            metadata=metadata or {},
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

    def _multi_identity_candidates(
        self,
        document,
        *,
        include_credit_code=True,
    ):
        candidates = [
            self._candidate(
                document,
                "name",
                "上海星河科技有限公司",
                confidence=0.1,
            ),
            self._candidate(
                document,
                "company_name",
                "北京远山科技有限公司",
                confidence=0.9,
            ),
            self._candidate(
                document,
                "filing_domain",
                "example.com",
                confidence=0.1,
            ),
            self._candidate(
                document,
                "website_domain",
                "alpha.example.com",
                confidence=0.9,
            ),
            self._candidate(
                document,
                "registered_address",
                "北京市海淀区知春路1号",
                confidence=0.9,
            ),
            self._candidate(
                document,
                "legal_person",
                "张三",
                confidence=0.9,
            ),
        ]
        if include_credit_code:
            candidates.extend(
                (
                    self._candidate(
                        document,
                        "unified_credit_code",
                        "91310101MA02XYZ789",
                        confidence=0.1,
                    ),
                    self._candidate(
                        document,
                        "unified_credit_code",
                        "91110101MA01ABC123",
                        confidence=0.9,
                    ),
                )
            )
        return tuple(candidates)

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

    def test_content_hash_is_always_computed_and_verified(self):
        content = b"verified source body"
        expected_hash = hashlib.sha256(content).hexdigest()
        document = self._document(
            content=content,
            content_hash=expected_hash.upper(),
        )

        result = ingest_evidence(document, ())

        self.assertEqual(result.document.content_hash, expected_hash)
        self.assertEqual(
            result.document.metadata["content_hash"],
            expected_hash,
        )

    def test_invalid_provided_content_hash_rejects_before_persistence(self):
        invalid_hashes = (
            "sha256:" + "a" * 64,
            "not-a-sha256-digest",
            "0" * 64,
            123,
            0,
        )

        for index, provided_hash in enumerate(invalid_hashes):
            with self.subTest(content_hash=provided_hash):
                document = self._document(
                    content=f"body-{index}".encode(),
                    content_hash=provided_hash,
                )
                with self.assertRaises(InvalidSourceData):
                    ingest_evidence(document, ())

        self.assertFalse(SourceDocument.objects.exists())

    def test_candidate_lineage_must_match_document_before_persistence(self):
        document = self._document()
        mismatched_candidates = (
            FieldCandidate(
                source_key="registry-public",
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="name",
                value="上海星河科技有限公司",
            ),
            FieldCandidate(
                source_key=document.source_key,
                source_url="https://other.example.com/about",
                observed_at=document.observed_at,
                field_name="name",
                value="上海星河科技有限公司",
            ),
            FieldCandidate(
                source_key=document.source_key,
                source_url=document.source_url,
                observed_at=document.observed_at + timedelta(seconds=1),
                field_name="name",
                value="上海星河科技有限公司",
            ),
        )

        for candidate in mismatched_candidates:
            with self.subTest(candidate=candidate):
                with self.assertRaises(InvalidSourceData):
                    ingest_evidence(document, (candidate,))

        self.assertFalse(SourceDocument.objects.exists())
        self.assertFalse(EnterpriseProfile.objects.exists())
        self.assertFalse(FieldEvidence.objects.exists())

    def test_candidate_lineage_accepts_normalized_url_and_same_instant(self):
        document = self._document(
            source_url="HTTPS://EXAMPLE.COM/about#document",
        )
        candidate = FieldCandidate(
            source_key=document.source_key,
            source_url="https://example.com/about#candidate",
            observed_at=document.observed_at.astimezone(
                datetime_timezone(timedelta(hours=8))
            ),
            field_name="name",
            value="上海星河科技有限公司",
            confidence=0.9,
        )

        result = ingest_evidence(document, (candidate,))

        self.assertIsNotNone(result.profile)
        self.assertEqual(FieldEvidence.objects.count(), 1)

    def test_identity_lock_is_reused_for_same_name_and_split_by_identity(self):
        documents = (
            self._document(content=b"same-name-1"),
            self._document(content=b"same-name-2"),
            self._document(content=b"other-name"),
        )
        names = (
            "上海星河科技（有限公司）",
            "上海星河科技有限公司",
            "北京远山科技有限公司",
        )

        for index, (document, name) in enumerate(zip(documents, names)):
            ingest_evidence(
                document,
                (self._candidate(document, "name", name),),
                source_record_key=f"identity-{index}",
            )

        self.assertEqual(
            set(
                EnterpriseIdentityLock.objects.values_list(
                    "identity_key",
                    flat=True,
                )
            ),
            {
                "name:上海星河科技有限公司",
                "name:北京远山科技有限公司",
            },
        )

    def test_all_candidate_identity_keys_are_locked_in_sorted_order(self):
        document = self._document(content=b"credit identity")

        with patch.object(
            EnterpriseIdentityLock.objects,
            "select_for_update",
        ) as select_for_update:
            locked_rows = select_for_update.return_value
            locked_rows.get.side_effect = (
                lambda *, pk: EnterpriseIdentityLock.objects.get(pk=pk)
            )
            result = ingest_evidence(
                document,
                (
                    self._candidate(
                        document,
                        "name",
                        "上海星河科技有限公司",
                        confidence=0.1,
                    ),
                    self._candidate(
                        document,
                        "company_name",
                        "北京远山科技有限公司",
                    ),
                    self._candidate(
                        document,
                        "unified_credit_code",
                        " 91310101ma02xyz789 ",
                        confidence=0.1,
                    ),
                    self._candidate(
                        document,
                        "unified_credit_code",
                        "91110101MA01ABC123",
                    ),
                    self._candidate(
                        document,
                        "filing_domain",
                        "https://www.Example.com/company",
                        confidence=0.1,
                    ),
                    self._candidate(
                        document,
                        "website_domain",
                        "https://alpha.example.com/about",
                    ),
                    self._candidate(
                        document,
                        "enterprise_name",
                        "上海星河科技（有限公司）",
                        confidence=0.2,
                    ),
                    self._candidate(
                        document,
                        "unified_credit_code",
                        "91310101MA02XYZ789",
                        confidence=0.2,
                    ),
                    self._candidate(
                        document,
                        "domain",
                        "example.com",
                        confidence=0.2,
                    ),
                ),
            )

        lock_calls = locked_rows.get.call_args_list
        locked_pks = [call.kwargs["pk"] for call in lock_calls]
        identity_locks = EnterpriseIdentityLock.objects
        locked_keys = []
        for pk in locked_pks:
            locked_keys.append(identity_locks.get(pk=pk).identity_key)
        expected_keys = [
            "credit_code:91110101MA01ABC123",
            "credit_code:91310101MA02XYZ789",
            "domain:alpha.example.com",
            "domain:example.com",
            "name:上海星河科技有限公司",
            "name:北京远山科技有限公司",
        ]
        self.assertEqual(locked_keys, expected_keys)
        self.assertEqual(
            set(
                EnterpriseIdentityLock.objects.values_list(
                    "identity_key",
                    flat=True,
                )
            ),
            set(expected_keys),
        )
        result.profile.refresh_from_db()
        self.assertEqual(result.profile.name, "北京远山科技有限公司")
        self.assertEqual(
            result.profile.unified_credit_code,
            "91110101MA01ABC123",
        )
        self.assertEqual(result.profile.filing_domain, "alpha.example.com")

    def test_name_lock_is_shared_when_credit_code_is_missing(self):
        with_code = self._document(content=b"identity-with-code")
        without_code = self._document(content=b"identity-without-code")
        name = "上海星河科技有限公司"
        name_identity_key = f"name:{name}"
        identity_locks = EnterpriseIdentityLock.objects

        ingest_evidence(
            with_code,
            (
                self._candidate(with_code, "name", name),
                self._candidate(
                    with_code,
                    "unified_credit_code",
                    "91310101MA02XYZ789",
                ),
            ),
        )
        name_lock = identity_locks.get(identity_key=name_identity_key)
        ingest_evidence(
            without_code,
            (self._candidate(without_code, "name", name),),
        )

        reused_name_lock = identity_locks.get(identity_key=name_identity_key)
        self.assertEqual(reused_name_lock.pk, name_lock.pk)
        self.assertEqual(EnterpriseIdentityLock.objects.count(), 2)

    def test_conflicting_credit_codes_share_the_name_lock(self):
        name = "上海星河科技有限公司"
        for index, credit_code in enumerate(
            ("91310101MA02XYZ789", "91310101MA02XYZ780")
        ):
            document = self._document(content=f"conflict-{index}".encode())
            ingest_evidence(
                document,
                (
                    self._candidate(document, "name", name),
                    self._candidate(
                        document,
                        "unified_credit_code",
                        credit_code,
                    ),
                ),
            )

        self.assertEqual(
            set(
                EnterpriseIdentityLock.objects.values_list(
                    "identity_key",
                    flat=True,
                )
            ),
            {
                "credit_code:91310101MA02XYZ780",
                "credit_code:91310101MA02XYZ789",
                f"name:{name}",
            },
        )

    def test_candidate_profiles_are_filtered_before_row_locking(self):
        document = self._document(content=b"filtered candidates")
        EnterpriseProfile.objects.create(
            name="无关企业",
            normalized_name="无关企业",
        )

        def inspect_resolution(identity, *, queryset, **kwargs):
            self.assertIn("WHERE", str(queryset.query).upper())
            self.assertEqual(queryset.query.order_by, ("pk",))
            return resolve_enterprise(identity, queryset=queryset, **kwargs)

        with patch(
            "apps.spider.services.evidence.resolve_enterprise",
            side_effect=inspect_resolution,
        ):
            ingest_evidence(
                document,
                (
                    self._candidate(
                        document,
                        "name",
                        "上海星河科技有限公司",
                    ),
                ),
            )

    def test_address_and_legal_person_do_not_open_profile_candidate_scan(self):
        existing = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            registered_address="上海市浦东新区世纪大道1号",
            legal_person="张三",
        )
        document = self._document(content=b"unstable identity only")

        def inspect_resolution(identity, *, queryset, **kwargs):
            self.assertTrue(queryset.query.is_empty())
            return resolve_enterprise(identity, queryset=queryset, **kwargs)

        with patch(
            "apps.spider.services.evidence.resolve_enterprise",
            side_effect=inspect_resolution,
        ):
            result = ingest_evidence(
                document,
                (
                    self._candidate(
                        document,
                        "registered_address",
                        existing.registered_address,
                    ),
                    self._candidate(
                        document,
                        "legal_person",
                        existing.legal_person,
                    ),
                ),
            )

        self.assertEqual(result.resolution.status, ResolutionStatus.REVIEW)
        self.assertIsNone(result.profile)

    def test_raw_name_finds_legacy_profile_without_normalized_name(self):
        existing = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="",
            registered_address="上海市浦东新区世纪大道1号",
            legal_person="张三",
        )
        document = self._document(content=b"legacy exact name")

        result = ingest_evidence(
            document,
            (
                self._candidate(document, "name", existing.name),
                self._candidate(
                    document,
                    "registered_address",
                    existing.registered_address,
                ),
                self._candidate(
                    document,
                    "legal_person",
                    existing.legal_person,
                ),
            ),
        )

        self.assertEqual(result.profile, existing)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)

    def test_legacy_empty_normalized_name_matches(self):
        existing = EnterpriseProfile.objects.create(
            name="上海星河科技（有限公司）",
            normalized_name="上海星河科技有限公司",
            registered_address="上海市浦东新区世纪大道1号",
            legal_person="张三",
        )
        EnterpriseProfile.objects.filter(
            pk=existing.pk,
        ).update(normalized_name="")
        document = self._document(content=b"legacy normalized name")

        result = ingest_evidence(
            document,
            (
                self._candidate(
                    document,
                    "name",
                    existing.name,
                ),
                self._candidate(
                    document,
                    "registered_address",
                    existing.registered_address,
                ),
                self._candidate(
                    document,
                    "legal_person",
                    existing.legal_person,
                ),
            ),
        )

        self.assertEqual(result.profile, existing)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)

    def test_formatted_historical_credit_code_prefilters(self):
        existing = EnterpriseProfile.objects.create(
            name="历史代码企业",
            normalized_name="历史代码企业",
            unified_credit_code="9131-0101-MA02-XYZ789",
        )
        document = self._document(content=b"formatted historical code")

        result = ingest_evidence(
            document,
            (
                self._candidate(document, "name", "本批记录企业"),
                self._candidate(
                    document,
                    "unified_credit_code",
                    "91310101MA02XYZ789",
                ),
            ),
        )

        self.assertEqual(result.profile, existing)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)

    def test_normalized_domain_prefilters_historical_full_url(self):
        existing = EnterpriseProfile.objects.create(
            name="历史域名企业",
            normalized_name="历史域名企业",
            filing_domain="https://www.Example.com/company/about",
            registered_address="北京市海淀区知春路1号",
            legal_person="李四",
        )
        document = self._document(content=b"historical full url domain")

        result = ingest_evidence(
            document,
            (
                self._candidate(document, "name", existing.name),
                self._candidate(document, "filing_domain", "example.com"),
                self._candidate(
                    document,
                    "registered_address",
                    existing.registered_address,
                ),
                self._candidate(
                    document,
                    "legal_person",
                    existing.legal_person,
                ),
            ),
        )

        self.assertEqual(result.profile, existing)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)

    def test_invalid_confidence_rejects_before_metadata_or_persistence(self):
        invalid_values = (
            "0.5",
            float("nan"),
            float("inf"),
            float("-inf"),
            -0.01,
            1.01,
        )

        for index, confidence in enumerate(invalid_values):
            with self.subTest(confidence=confidence):
                content = f"confidence-{index}".encode()
                document = self._document(content=content)
                candidate = self._candidate(
                    document,
                    "name",
                    "上海星河科技有限公司",
                    confidence=confidence,
                )
                with self.assertRaises(InvalidSourceData):
                    ingest_evidence(document, (candidate,))

        self.assertFalse(SourceDocument.objects.exists())
        self.assertFalse(EnterpriseProfile.objects.exists())

    def test_nested_non_finite_numbers_reject_before_persistence(self):
        invalid_values = (
            float("nan"),
            float("inf"),
            float("-inf"),
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        )

        for location in ("value", "candidate_metadata", "document_metadata"):
            for index, invalid_value in enumerate(invalid_values):
                with self.subTest(location=location, value=invalid_value):
                    nested_value = {"items": [{"numbers": {invalid_value}}]}
                    document_metadata = (
                        nested_value if location == "document_metadata" else {}
                    )
                    document = self._document(
                        content=f"non-finite-{location}-{index}".encode(),
                        metadata=document_metadata,
                    )
                    candidates = ()
                    if location != "document_metadata":
                        candidate_value = (
                            nested_value if location == "value" else "valid"
                        )
                        candidate_metadata = {}
                        if location == "candidate_metadata":
                            candidate_metadata = nested_value
                        candidates = (
                            FieldCandidate(
                                source_key=document.source_key,
                                source_url=document.source_url,
                                observed_at=document.observed_at,
                                field_name="custom_field",
                                value=candidate_value,
                                metadata=candidate_metadata,
                            ),
                        )

                    with self.assertRaises(InvalidSourceData):
                        ingest_evidence(document, candidates)

        self.assertFalse(SourceDocument.objects.exists())
        self.assertFalse(EnterpriseProfile.objects.exists())
        self.assertFalse(FieldEvidence.objects.exists())

    def test_non_string_source_record_keys_reject_before_persistence(self):
        cases = (
            ("explicit", 123),
            ("explicit", 0),
            ("metadata", 123),
            ("metadata", 0),
        )

        for index, (source, invalid_value) in enumerate(cases):
            with self.subTest(source=source, value=invalid_value):
                document = self._document(
                    content=f"source-record-key-{index}".encode(),
                    metadata=(
                        {"source_record_key": invalid_value}
                        if source == "metadata"
                        else {}
                    ),
                )
                kwargs = {}
                if source == "explicit":
                    kwargs["source_record_key"] = invalid_value

                with self.assertRaises(InvalidSourceData):
                    ingest_evidence(document, (), **kwargs)

        self.assertFalse(SourceDocument.objects.exists())

    def test_conflicting_source_record_keys_reject_before_persistence(self):
        document = self._document(
            content=b"conflicting source record key",
            metadata={"source_record_key": "metadata-key"},
        )

        with self.assertRaises(InvalidSourceData):
            ingest_evidence(
                document,
                (),
                source_record_key="explicit-key",
            )

        self.assertFalse(SourceDocument.objects.exists())

    def test_overlong_source_record_key_rejects_before_persistence(self):
        for source in ("explicit", "metadata"):
            with self.subTest(source=source):
                key = "x" * 256
                metadata = {}
                if source == "metadata":
                    metadata = {"source_record_key": key}
                document = self._document(
                    content=f"overlong-{source}".encode(),
                    metadata=metadata,
                )
                kwargs = {}
                if source == "explicit":
                    kwargs = {"source_record_key": key}

                with self.assertRaises(InvalidSourceData):
                    ingest_evidence(document, (), **kwargs)

        self.assertFalse(SourceDocument.objects.exists())

    def test_confidence_helper_defensively_rejects_invalid_values(self):
        for confidence in (
            float("nan"),
            float("inf"),
            Decimal("NaN"),
            Decimal("sNaN"),
            -0.1,
            1.1,
        ):
            with self.subTest(confidence=confidence):
                with self.assertRaises(InvalidSourceData):
                    _confidence(confidence)

    def test_stored_confidence_accepts_exact_upper_bound(self):
        self.assertEqual(_stored_confidence(1.0), Decimal("1.0000"))
        self.assertEqual(_stored_confidence(Decimal("1")), Decimal("1.0000"))
        for confidence in (Decimal("1.00001"), Decimal("-0.00001")):
            with self.subTest(confidence=confidence):
                with self.assertRaises(InvalidSourceData):
                    _stored_confidence(confidence)

    def test_decimal_confidence_is_serialized_without_losing_evidence(self):
        document = self._document(content=b"decimal confidence")
        candidate = self._candidate(
            document,
            "name",
            "上海星河科技有限公司",
            confidence=Decimal("0.9"),
        )

        try:
            result = ingest_evidence(document, (candidate,))
        except TypeError as exc:
            self.fail(f"numeric confidence must be serializable: {exc}")

        self.assertEqual(
            result.document.metadata["field_candidates"][0]["confidence"],
            "0.9",
        )
        self.assertEqual(
            FieldEvidence.objects.get().confidence,
            Decimal("0.9"),
        )

    def test_valid_profile_field_values_are_converted_by_model_type(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
            marketing_eligible=True,
        )
        document = self._document(
            source_key="registry-public",
            source_url="https://www.gsxt.gov.cn/company/1",
            content=b"typed values",
        )

        ingest_evidence(
            document,
            (
                self._candidate(
                    document,
                    "unified_credit_code",
                    profile.unified_credit_code,
                ),
                self._candidate(document, "establishment_date", "2026-07-17"),
                self._candidate(document, "insured_employee_count", "42"),
                self._candidate(document, "completeness", "0.75"),
                self._candidate(document, "marketing_eligible", False),
            ),
        )

        profile.refresh_from_db()
        self.assertEqual(profile.establishment_date, date(2026, 7, 17))
        self.assertEqual(profile.insured_employee_count, 42)
        self.assertEqual(profile.completeness, Decimal("0.75"))
        self.assertFalse(profile.marketing_eligible)

    def test_invalid_typed_evidence_is_kept_but_never_current(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
            establishment_date=date(2020, 1, 2),
            insured_employee_count=30,
            completeness=Decimal("0.80"),
            marketing_eligible=True,
        )
        document = self._document(
            source_key="registry-public",
            source_url="https://www.gsxt.gov.cn/company/1",
            content=b"invalid typed values",
        )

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
                    "establishment_date",
                    "2026-07-17 trailing text",
                ),
                self._candidate(document, "insured_employee_count", "many"),
                self._candidate(document, "completeness", "not-decimal"),
                self._candidate(document, "marketing_eligible", "maybe"),
            ),
        )

        profile.refresh_from_db()
        self.assertEqual(profile.establishment_date, date(2020, 1, 2))
        self.assertEqual(profile.insured_employee_count, 30)
        self.assertEqual(profile.completeness, Decimal("0.80"))
        self.assertTrue(profile.marketing_eligible)
        invalid_evidence = FieldEvidence.objects.filter(
            field_name__in={
                "establishment_date",
                "insured_employee_count",
                "completeness",
                "marketing_eligible",
            }
        )
        self.assertEqual(invalid_evidence.count(), 4)
        self.assertFalse(invalid_evidence.filter(is_current=True).exists())

    def test_identity_lock_precedes_resolution_and_profile_is_reused(self):
        documents = (
            self._document(content=b"concurrent registry record 1"),
            self._document(content=b"concurrent registry record 2"),
        )
        events = []
        original_lock = evidence_service._lock_enterprise_identity
        original_resolve = evidence_service.resolve_enterprise
        original_create = evidence_service._create_profile

        def record_lock(candidates):
            events.append("lock")
            return original_lock(candidates)

        def record_resolve(*args, **kwargs):
            events.append("resolve")
            return original_resolve(*args, **kwargs)

        def record_create(identity):
            events.append("create")
            return original_create(identity)

        with (
            patch.object(
                evidence_service,
                "_lock_enterprise_identity",
                side_effect=record_lock,
            ),
            patch.object(
                evidence_service,
                "resolve_enterprise",
                side_effect=record_resolve,
            ),
            patch.object(
                evidence_service,
                "_create_profile",
                side_effect=record_create,
            ),
        ):
            results = []
            for document in documents:
                results.append(
                    ingest_evidence(
                        document,
                        (
                            self._candidate(
                                document,
                                "name",
                                "上海星河科技有限公司",
                            ),
                            self._candidate(
                                document,
                                "unified_credit_code",
                                "91310101MA02XYZ789",
                            ),
                        ),
                    )
                )

        self.assertEqual(
            events,
            ["lock", "resolve", "create", "lock", "resolve"],
        )
        self.assertFalse(results[0].idempotent)
        self.assertFalse(results[1].idempotent)
        self.assertEqual(results[0].profile, results[1].profile)
        self.assertEqual(results[1].resolution.reason, "credit_code_exact")
        self.assertEqual(SourceDocument.objects.count(), 2)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)

    def test_high_ranked_secondary_identities_reuse_created_profile(self):
        documents = (
            self._document(content=b"multi identity profile 1"),
            self._document(content=b"multi identity profile 2"),
        )

        results = [
            ingest_evidence(
                document,
                self._multi_identity_candidates(
                    document,
                    include_credit_code=False,
                ),
            )
            for document in documents
        ]

        self.assertEqual(EnterpriseProfile.objects.count(), 1)
        self.assertEqual(results[0].profile, results[1].profile)
        self.assertEqual(
            results[1].resolution.reason,
            "identity_score_threshold",
        )
        profile = EnterpriseProfile.objects.get()
        self.assertEqual(profile.name, "北京远山科技有限公司")
        self.assertEqual(profile.filing_domain, "alpha.example.com")

    def test_alternate_identity_match_prevents_new_profile_creation(self):
        existing = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
        )
        document = self._document(content=b"alternate identity match")
        candidates = (
            self._candidate(
                document,
                "name",
                "北京远山科技有限公司",
                confidence=0.9,
            ),
            self._candidate(
                document,
                "company_name",
                existing.name,
                confidence=0.1,
            ),
        )

        with patch.object(
            evidence_service,
            "_create_profile",
            wraps=evidence_service._create_profile,
        ) as create_profile:
            result = ingest_evidence(document, candidates)

        create_profile.assert_not_called()
        self.assertEqual(result.resolution.status, ResolutionStatus.REVIEW)
        self.assertEqual(result.resolution.reason, "alternate_identity_match")
        self.assertIsNone(result.profile)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)

    def test_different_stable_profiles_require_review(self):
        name_profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
        )
        code_profile = EnterpriseProfile.objects.create(
            name="北京远山科技有限公司",
            normalized_name="北京远山科技有限公司",
            unified_credit_code="91110101MA01ABC123",
        )
        document = self._document(content=b"cross profile stable identities")

        result = ingest_evidence(
            document,
            (
                self._candidate(document, "name", name_profile.name),
                self._candidate(
                    document,
                    "unified_credit_code",
                    code_profile.unified_credit_code,
                ),
            ),
        )

        self.assertEqual(result.resolution.status, ResolutionStatus.REVIEW)
        self.assertTrue(result.resolution.hard_conflict)
        self.assertIsNone(result.profile)
        self.assertEqual(
            result.document.status,
            SourceDocument.Status.REJECTED,
        )
        self.assertFalse(FieldEvidence.objects.exists())

    def test_incremental_fusion_does_not_update_or_load_all_history(self):
        profile = EnterpriseProfile.objects.create(
            name="上海星河科技有限公司",
            normalized_name="上海星河科技有限公司",
            unified_credit_code="91310101MA02XYZ789",
        )
        documents = []
        evidences = []
        database_observed_at = self.observed_at.replace(tzinfo=None)
        for index in range(200):
            history_content = f"history-{index}".encode()
            content_hash = hashlib.sha256(history_content).hexdigest()
            history_document = SourceDocument(
                source_key="website",
                source_url=f"https://example.com/history/{index}",
                source_record_key=f"history-{index}",
                observed_at=database_observed_at - timedelta(days=201 - index),
                content_hash=content_hash,
                status=SourceDocument.Status.EXTRACTED,
            )
            identity_hash = history_document.build_identity_hash()
            history_document.identity_hash = identity_hash
            documents.append(history_document)
        SourceDocument.objects.bulk_create(documents)
        for index, history_document in enumerate(documents):
            evidences.append(
                FieldEvidence(
                    profile=profile,
                    document=history_document,
                    field_name="registration_status",
                    field_value="存续",
                    field_value_hash=FieldEvidence.build_field_value_hash(
                        "存续",
                    ),
                    confidence=Decimal("0.9"),
                    observed_at=history_document.observed_at,
                    is_current=index == len(documents) - 1,
                    is_conflicting=False,
                )
            )
        FieldEvidence.objects.bulk_create(evidences)
        document = self._document(content=b"incremental fusion")

        with CaptureQueriesContext(connection) as queries:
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
                        "registration_status",
                        "在营",
                    ),
                ),
            )

        evidence_queries = [
            query["sql"]
            for query in queries.captured_queries
            if "spider_fieldevidence" in query["sql"].casefold()
        ]
        evidence_updates = []
        for sql in evidence_queries:
            if sql.lstrip().upper().startswith("UPDATE"):
                evidence_updates.append(sql)
        unbounded_history_selects = [
            sql
            for sql in evidence_queries
            if sql.lstrip().upper().startswith("SELECT")
            and "is_current" not in sql.casefold()
            and " IN (" not in sql.upper()
            and "LIMIT 1" not in sql.upper()
        ]
        self.assertLessEqual(len(evidence_updates), 8)
        self.assertFalse(unbounded_history_selects)
        self.assertEqual(
            FieldEvidence.objects.filter(
                profile=profile,
                field_name="registration_status",
                is_conflicting=True,
            ).count(),
            201,
        )

    def test_quantized_identity_ties_match_current_in_any_order(self):
        candidate_specs = (
            (
                "name",
                "上海星河科技有限公司",
                Decimal("0.90004"),
            ),
            (
                "company_name",
                "上海星河科技（有限公司）",
                Decimal("0.90003"),
            ),
        )
        expected_name = "上海星河科技（有限公司）"
        outcomes = []
        original_create = evidence_service._create_profile

        for index, ordered_specs in enumerate(
            (candidate_specs, tuple(reversed(candidate_specs)))
        ):
            document = self._document(
                content=f"quantized-identity-{index}".encode(),
            )
            candidates = tuple(
                self._candidate(
                    document,
                    field_name,
                    value,
                    confidence=confidence,
                )
                for field_name, value, confidence in ordered_specs
            )
            created_identities = []

            def capture_identity(identity):
                created_identities.append(dict(identity))
                return original_create(identity)

            with patch.object(
                evidence_service,
                "_create_profile",
                side_effect=capture_identity,
            ):
                result = ingest_evidence(document, candidates)

            current = FieldEvidence.objects.get(
                field_name="name",
                is_current=True,
            )
            result.profile.refresh_from_db()
            name_evidence = FieldEvidence.objects.filter(field_name="name")
            self.assertEqual(
                set(
                    name_evidence.values_list(
                        "confidence",
                        flat=True,
                    )
                ),
                {Decimal("0.9000")},
            )
            created_name = created_identities[0]["name"]
            self.assertEqual(created_name, current.field_value)
            self.assertEqual(result.profile.name, current.field_value)
            outcomes.append(current.field_value)

            SourceDocument.objects.all().delete()
            EnterpriseProfile.objects.all().delete()
            EnterpriseIdentityLock.objects.all().delete()

        self.assertEqual(outcomes, [expected_name, expected_name])


HAS_ROW_LOCKING = connection.features.has_select_for_update
SERVER_DATABASES = {"postgresql", "mysql"}
SERVER_ROW_LOCKING = connection.vendor in SERVER_DATABASES and HAS_ROW_LOCKING


@skipUnless(SERVER_ROW_LOCKING, "PostgreSQL/MySQL row locking is required")
class EvidenceConcurrencyTests(TransactionTestCase):
    observed_at = datetime(2026, 7, 17, 8, 0, tzinfo=datetime_timezone.utc)

    def _document(self, content):
        return FetchedDocument(
            source_key="registry-public",
            source_url="https://example.com/company/1",
            observed_at=self.observed_at,
            content=content,
            content_type="text/html",
            content_hash=hashlib.sha256(content).hexdigest(),
        )

    def _candidates(self, document):
        return (
            FieldCandidate(
                source_key=document.source_key,
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="name",
                value="上海星河科技有限公司",
                confidence=0.1,
            ),
            FieldCandidate(
                source_key=document.source_key,
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="company_name",
                value="北京远山科技有限公司",
                confidence=0.9,
            ),
            FieldCandidate(
                source_key=document.source_key,
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="unified_credit_code",
                value="91310101MA02XYZ789",
                confidence=0.1,
            ),
            FieldCandidate(
                source_key=document.source_key,
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="unified_credit_code",
                value="91110101MA01ABC123",
                confidence=0.9,
            ),
            FieldCandidate(
                source_key=document.source_key,
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="filing_domain",
                value="example.com",
                confidence=0.1,
            ),
            FieldCandidate(
                source_key=document.source_key,
                source_url=document.source_url,
                observed_at=document.observed_at,
                field_name="website_domain",
                value="alpha.example.com",
                confidence=0.9,
            ),
        )

    def test_concurrent_documents_create_one_enterprise_profile(self):
        documents = (
            self._document(b"concurrent profile 1"),
            self._document(b"concurrent profile 2"),
        )
        barrier = threading.Barrier(2)
        outcomes = queue.Queue()
        original_lock = evidence_service._lock_enterprise_identity

        def synchronized_lock(candidates):
            barrier.wait(timeout=10)
            return original_lock(candidates)

        def ingest(index):
            close_old_connections()
            try:
                result = ingest_evidence(
                    documents[index],
                    self._candidates(documents[index]),
                )
                outcomes.put(("result", result.profile.pk, result.idempotent))
            except BaseException as exc:
                outcomes.put(("error", exc))
            finally:
                close_old_connections()

        with patch.object(
            evidence_service,
            "_lock_enterprise_identity",
            side_effect=synchronized_lock,
        ):
            threads = [
                threading.Thread(target=ingest, args=(index,), daemon=True)
                for index in range(2)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=20)

        self.assertFalse(any(thread.is_alive() for thread in threads))
        results = [outcomes.get_nowait() for _ in range(outcomes.qsize())]
        errors = [outcome[1] for outcome in results if outcome[0] == "error"]
        if errors:
            raise errors[0]
        profile_ids = {outcome[1] for outcome in results}
        self.assertEqual(len(results), 2)
        self.assertEqual(len(profile_ids), 1)
        self.assertFalse(any(outcome[2] for outcome in results))
        self.assertEqual(SourceDocument.objects.count(), 2)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)
        profile = EnterpriseProfile.objects.get()
        self.assertEqual(profile.name, "北京远山科技有限公司")
        self.assertEqual(profile.unified_credit_code, "91110101MA01ABC123")
        self.assertEqual(profile.filing_domain, "alpha.example.com")

    def test_concurrent_same_document_identity_is_idempotent(self):
        document = self._document(b"concurrent identical document")
        barrier = threading.Barrier(2)
        outcomes = queue.Queue()

        def ingest():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                result = ingest_evidence(document, self._candidates(document))
                outcomes.put(
                    (
                        "result",
                        result.document.pk,
                        result.profile.pk,
                        result.idempotent,
                    )
                )
            except BaseException as exc:
                outcomes.put(("error", exc))
            finally:
                close_old_connections()

        threads = []
        for _ in range(2):
            threads.append(threading.Thread(target=ingest, daemon=True))
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        self.assertFalse(any(thread.is_alive() for thread in threads))
        results = [outcomes.get_nowait() for _ in range(outcomes.qsize())]
        errors = [outcome[1] for outcome in results if outcome[0] == "error"]
        if errors:
            raise errors[0]
        self.assertEqual(len(results), 2)
        self.assertEqual({outcome[1] for outcome in results}, {results[0][1]})
        self.assertEqual({outcome[2] for outcome in results}, {results[0][2]})
        idempotent_results = sorted(outcome[3] for outcome in results)
        self.assertEqual(idempotent_results, [False, True])
        self.assertEqual(SourceDocument.objects.count(), 1)
        self.assertEqual(EnterpriseProfile.objects.count(), 1)
