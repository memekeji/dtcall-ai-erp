from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from django.test import SimpleTestCase

from apps.spider.connectors.base import (
    Connector,
    ConnectorDisabled,
    FetchedDocument,
    InvalidSourceData,
    SourceAccessRestricted,
)
from apps.spider.connectors.icp_public import IcpPublicConnector
from apps.spider.connectors.recruitment_public import (
    RecruitmentPublicConnector,
)
from apps.spider.connectors.registry_public import (
    RegistryPublicConnector,
    public_registry,
)
from apps.spider.connectors.tender_public import TenderPublicConnector


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "public_sources"
OBSERVED_AT = datetime(2026, 7, 17, 1, 0, tzinfo=timezone.utc)


class PublicSourceConnectorTests(SimpleTestCase):
    def document(self, connector, name, url=None):
        url = url or "https://public.example.test/sample"
        return connector.document_from_html(
            url,
            (FIXTURE_DIR / name).read_bytes(),
            observed_at=OBSERVED_AT,
        )

    @staticmethod
    def values(candidates):
        values = {}
        for candidate in candidates:
            values[candidate.field_name] = candidate.value
        return values

    def test_unconfigured_connectors_are_disabled(self):
        connectors = (
            RegistryPublicConnector(),
            IcpPublicConnector(),
            TenderPublicConnector(),
            RecruitmentPublicConnector(),
        )

        self.assertEqual(public_registry.all_connectors(), ())
        for connector in connectors:
            with self.subTest(connector=connector.key):
                self.assertFalse(connector.enabled)
                self.assertFalse(connector.compliance.allows_automated_access)
                self.assertTrue(connector.allowed_hostnames)
                self.assertGreater(connector.minimum_interval_seconds, 0)
                self.assertTrue(connector.source_terms_note)
                with self.assertRaises(ConnectorDisabled):
                    connector.fetch(
                        connector.candidate_from_url("https://example.test")
                    )

    def test_disabled_and_restricted_sources_claim_no_region_coverage(self):
        connectors = (
            RegistryPublicConnector(),
            IcpPublicConnector(),
            TenderPublicConnector(),
            RecruitmentPublicConnector(),
        )

        for connector in connectors:
            with self.subTest(connector=connector.key):
                self.assertFalse(connector.enabled)
                self.assertEqual(connector.capabilities().regions, ())
                document = self.document(
                    connector,
                    "restricted_access.html",
                )
                with self.assertRaises(SourceAccessRestricted):
                    connector.extract(document)
                self.assertEqual(connector.capabilities().regions, ())

    def test_registry_fixture_extracts_enterprise_identity_fields(self):
        connector = RegistryPublicConnector()

        fields = self.values(
            connector.extract(self.document(connector, "registry.html"))
        )

        self.assertEqual(fields["enterprise_name"], "示例星河科技有限公司")
        self.assertEqual(fields["unified_credit_code"], "91110000MA0000000X")
        self.assertEqual(fields["legal_representative"], "林示例")
        self.assertEqual(fields["legal_person"], "林示例")
        self.assertEqual(fields["registered_capital"], "1000万元人民币")
        self.assertEqual(fields["establishment_date"], date(2020, 6, 18))
        self.assertEqual(fields["address"], "北京市海淀区示例路1号")
        self.assertEqual(fields["registered_address"], "北京市海淀区示例路1号")
        self.assertEqual(fields["business_scope"], "软件开发；技术服务；信息咨询。")

    def test_icp_fixture_extracts_filing_subject_domain_and_number(self):
        connector = IcpPublicConnector()

        document = self.document(connector, "icp.html")
        fields = self.values(connector.extract(document))

        self.assertEqual(fields["icp_subject"], "示例星河科技有限公司")
        self.assertEqual(fields["icp_domain"], "www.xinghe-example.test")
        self.assertEqual(fields["icp_number"], "京ICP备2026000000号")
        self.assertEqual(fields["domain"], "www.xinghe-example.test")
        self.assertEqual(fields["filing_domain"], "www.xinghe-example.test")
        self.assertEqual(fields["filing_number"], "京ICP备2026000000号")

    def test_tender_extracts_signal_and_discovery_candidate(self):
        connector = TenderPublicConnector()
        document = self.document(connector, "tender.html")

        fields = self.values(connector.extract(document))
        records = connector.discover_from_document(document)
        record = fields["tender_record"]

        self.assertEqual(record["project_name"], "示例园区智能化升级项目")
        self.assertEqual(record["purchaser"], "示例市公共服务中心")
        self.assertEqual(record["winning_bidder"], "示例星河科技有限公司")
        self.assertEqual(record["amount"], "1280000.00")
        self.assertEqual(record["tender_date"], date(2026, 5, 20))
        self.assertEqual(record["contact_name"], "周公开")
        self.assertEqual(fields["contact_phone"], "010-12345678")
        self.assertIn(
            "示例星河科技有限公司",
            {candidate.source_record_key for candidate in records},
        )
        self.assertTrue(records[0].metadata["business_signal"])

    def test_tender_normalizes_explicit_rmb_units_and_keeps_raw_amount(self):
        connector = TenderPublicConnector()
        cases = (
            ("128元", "128.00"),
            ("128万元", "1280000.00"),
            ("1.28亿元", "128000000.00"),
            ("USD 128", None),
            ("128", None),
        )

        for amount_raw, expected in cases:
            with self.subTest(amount_raw=amount_raw):
                html = (
                    "<article class='tender-record'><dl>"
                    "<dt>项目名称</dt><dd>金额测试项目</dd>"
                    f"<dt>中标金额</dt><dd>{amount_raw}</dd>"
                    "</dl></article>"
                )
                document = connector.document_from_html(
                    "https://public.example.test/tender-amount",
                    html,
                    observed_at=OBSERVED_AT,
                )

                fields = self.values(connector.extract(document))
                record = fields["tender_record"]

                self.assertEqual(record["amount_raw"], amount_raw)
                if expected is None:
                    self.assertNotIn("amount", fields)
                    self.assertEqual(record["amount"], "")
                else:
                    self.assertEqual(fields["amount"], expected)
                    self.assertEqual(record["amount"], expected)

    def test_tender_specific_date_labels_override_generic_date(self):
        connector = TenderPublicConnector()
        html = (
            "<article class='tender-record'><dl>"
            "<dt>项目名称</dt><dd>日期测试项目</dd>"
            "<dt>日期</dt><dd>2026-01-01</dd>"
            "<dt>公告日期</dt><dd>2026-02-02</dd>"
            "<dt>中标日期</dt><dd>2026-03-03</dd>"
            "</dl></article>"
        )
        document = connector.document_from_html(
            "https://public.example.test/tender-date",
            html,
            observed_at=OBSERVED_AT,
        )

        record = self.values(connector.extract(document))["tender_record"]

        self.assertEqual(record["tender_date"], date(2026, 3, 3))

    def test_field_evidence_follows_values_after_long_record_prefix(self):
        connector = TenderPublicConnector()
        long_prefix = "前置公开说明" * 240
        html = (
            "<article class='tender-record'>"
            f"<p>{long_prefix}</p><dl>"
            "<dt>项目名称</dt><dd>后置证据项目</dd>"
            "<dt>联系电话</dt><dd>010-45678901</dd>"
            "</dl></article>"
        )
        document = connector.document_from_html(
            "https://public.example.test/long-evidence",
            html,
            observed_at=OBSERVED_AT,
        )

        candidates = {}
        for candidate in connector.extract(document):
            candidates[candidate.field_name] = candidate

        self.assertIn(
            "后置证据项目",
            candidates["project_name"].evidence_snippet,
        )
        self.assertIn(
            "010-45678901",
            candidates["contact_phone"].evidence_snippet,
        )
        record_evidence = candidates["tender_record"].evidence_snippet
        self.assertIn("后置证据项目", record_evidence)
        self.assertIn("010-45678901", record_evidence)

    def test_normalized_fields_use_raw_evidence_after_long_prefix(self):
        long_prefix = "前置公开说明" * 240
        tender = TenderPublicConnector()
        tender_html = (
            "<article class='tender-record'>"
            f"<p>{long_prefix}</p><dl>"
            "<dt>项目名称</dt><dd>归一化证据项目</dd>"
            "<dt>中标金额</dt><dd>128万元</dd>"
            "<dt>中标日期</dt><dd>2026年03月03日</dd>"
            "</dl></article>"
        )
        tender_document = tender.document_from_html(
            "https://public.example.test/normalized-evidence",
            tender_html,
            observed_at=OBSERVED_AT,
        )

        tender_candidates = {}
        for candidate in tender.extract(tender_document):
            tender_candidates[candidate.field_name] = candidate

        amount = tender_candidates["amount"]
        tender_date = tender_candidates["tender_date"]
        record = tender_candidates["tender_record"].value
        self.assertEqual(amount.value, "1280000.00")
        self.assertIn("中标金额", amount.evidence_snippet)
        self.assertIn("128万元", amount.evidence_snippet)
        self.assertIn("中标日期", tender_date.evidence_snippet)
        self.assertIn("2026年03月03日", tender_date.evidence_snippet)
        self.assertEqual(record["amount_raw"], "128万元")
        self.assertEqual(record["date_raw"], "2026年03月03日")

        registry = RegistryPublicConnector()
        registry_html = (
            "<main>"
            f"<p>{long_prefix}</p><dl>"
            "<dt>企业名称</dt><dd>日期证据企业</dd>"
            "<dt>成立日期</dt><dd>2020年06月18日</dd>"
            "</dl></main>"
        )
        registry_document = registry.document_from_html(
            "https://public.example.test/registry-date-evidence",
            registry_html,
            observed_at=OBSERVED_AT,
        )

        registry_candidates = {}
        for candidate in registry.extract(registry_document):
            registry_candidates[candidate.field_name] = candidate

        establishment = registry_candidates["establishment_date"]
        self.assertEqual(establishment.value, date(2020, 6, 18))
        self.assertIn("成立日期", establishment.evidence_snippet)
        self.assertIn("2020年06月18日", establishment.evidence_snippet)

    def test_recruitment_extracts_signal_and_discovery_candidate(self):
        connector = RecruitmentPublicConnector()
        document = self.document(connector, "recruitment.html")

        fields = self.values(connector.extract(document))
        records = connector.discover_from_document(document)
        record = fields["recruitment_record"]

        self.assertEqual(record["title"], "高级客户成功经理")
        self.assertEqual(record["salary"], "15-25K·13薪")
        self.assertEqual(record["education"], "本科")
        self.assertEqual(record["experience"], "3-5年")
        self.assertEqual(record["location"], "北京")
        self.assertEqual(record["contact_name"], "赵公开")
        self.assertEqual(fields["contact_email"], "recruiting@example.test")
        self.assertIn(
            "示例星河科技有限公司",
            {candidate.source_record_key for candidate in records},
        )
        self.assertTrue(records[0].metadata["business_signal"])

    def test_signal_contacts_combine_separate_public_contact_fields(self):
        cases = (
            (
                TenderPublicConnector(),
                "项目名称",
                "分行联系人项目",
                "项目联系人",
            ),
            (
                RecruitmentPublicConnector(),
                "招聘岗位",
                "分行联系人岗位",
                "招聘联系人",
            ),
        )
        for connector, required_label, required_value, name_label in cases:
            with self.subTest(connector=connector.key):
                html = (
                    "<article class='tender-record job-record'><dl>"
                    f"<dt>{required_label}</dt><dd>{required_value}</dd>"
                    f"<dt>{name_label}</dt><dd>李公开</dd>"
                    "<dt>联系电话</dt><dd>010-23456789</dd>"
                    "<dt>电子邮箱</dt><dd>contact@example.test</dd>"
                    "</dl></article>"
                )
                document = connector.document_from_html(
                    "https://public.example.test/separate-contact",
                    html,
                    observed_at=OBSERVED_AT,
                )

                fields = self.values(connector.extract(document))

                self.assertEqual(fields["contact_name"], "李公开")
                self.assertEqual(fields["contact_phone"], "010-23456789")
                self.assertEqual(
                    fields["contact_email"],
                    "contact@example.test",
                )

    def test_phone_only_public_contact_does_not_become_contact_name(self):
        cases = (
            (TenderPublicConnector(), "项目名称", "纯电话项目"),
            (RecruitmentPublicConnector(), "招聘岗位", "纯电话岗位"),
        )
        for connector, required_label, required_value in cases:
            with self.subTest(connector=connector.key):
                html = (
                    "<article class='tender-record job-record'><dl>"
                    f"<dt>{required_label}</dt><dd>{required_value}</dd>"
                    "<dt>公开联系人</dt><dd>010-34567890</dd>"
                    "</dl></article>"
                )
                document = connector.document_from_html(
                    "https://public.example.test/phone-only-contact",
                    html,
                    observed_at=OBSERVED_AT,
                )

                fields = self.values(connector.extract(document))
                record_name = (
                    "tender_record"
                    if connector.key == "tender-public"
                    else "recruitment_record"
                )

                self.assertNotIn("contact_name", fields)
                self.assertEqual(fields["contact_phone"], "010-34567890")
                self.assertEqual(fields[record_name]["contact_name"], "")

    def test_connector_contract_exposes_secondary_discovery(self):
        self.assertIn("discover_from_document", Connector.__dict__)

        registry: Connector = RegistryPublicConnector()
        registry_document = self.document(registry, "registry.html")
        secondary_discovery = registry.discover_from_document
        registry_candidates = secondary_discovery(registry_document)
        self.assertEqual(registry_candidates, ())

        cases = (
            (
                TenderPublicConnector(),
                "tender.html",
                {
                    "示例市公共服务中心",
                    "示例星河科技有限公司",
                },
            ),
            (
                RecruitmentPublicConnector(),
                "recruitment.html",
                {"示例星河科技有限公司"},
            ),
        )
        for concrete_connector, fixture, expected_names in cases:
            connector: Connector = concrete_connector
            document = self.document(connector, fixture)

            candidates = connector.discover_from_document(document)

            self.assertEqual(
                {candidate.source_record_key for candidate in candidates},
                expected_names,
            )

    def test_extract_and_secondary_discovery_reject_foreign_source_key(self):
        cases = (
            (RegistryPublicConnector(), "registry.html", False),
            (IcpPublicConnector(), "icp.html", False),
            (TenderPublicConnector(), "tender.html", True),
            (RecruitmentPublicConnector(), "recruitment.html", True),
        )
        for connector, fixture, has_secondary in cases:
            with self.subTest(connector=connector.key):
                document = self.document(connector, fixture)
                foreign = FetchedDocument(
                    source_key="evil-source",
                    source_url=document.source_url,
                    observed_at=document.observed_at,
                    content=document.content,
                    content_type=document.content_type,
                    content_hash=document.content_hash,
                )

                with self.assertRaises(InvalidSourceData):
                    connector.extract(foreign)
                if has_secondary:
                    with self.assertRaises(InvalidSourceData):
                        connector.discover_from_document(foreign)

    def test_secondary_candidates_keep_source_document_hash(self):
        for connector, fixture in (
            (TenderPublicConnector(), "tender.html"),
            (RecruitmentPublicConnector(), "recruitment.html"),
        ):
            with self.subTest(connector=connector.key):
                document = self.document(connector, fixture)

                candidates = connector.discover_from_document(document)

                self.assertTrue(candidates)
                candidate_hashes = set()
                for candidate in candidates:
                    candidate_hashes.add(candidate.metadata["content_hash"])
                self.assertEqual(
                    candidate_hashes,
                    {document.content_hash},
                )

    def test_restricted_pages_raise_instead_of_becoming_empty_success(self):
        for connector, filename in (
            (RegistryPublicConnector(), "restricted.html"),
            (IcpPublicConnector(), "restricted.html"),
            (TenderPublicConnector(), "restricted.html"),
            (RecruitmentPublicConnector(), "restricted.html"),
        ):
            with self.subTest(connector=connector.key):
                with self.assertRaises(SourceAccessRestricted):
                    connector.extract(self.document(connector, filename))

    def test_plain_english_restricted_access_page_raises(self):
        connectors = (
            RegistryPublicConnector(),
            IcpPublicConnector(),
            TenderPublicConnector(),
            RecruitmentPublicConnector(),
        )

        for connector in connectors:
            with self.subTest(connector=connector.key):
                document = self.document(
                    connector,
                    "restricted_access.html",
                )
                with self.assertRaises(SourceAccessRestricted):
                    connector.extract(document)

    def test_human_slider_and_browser_checks_are_restricted(self):
        connectors = (
            RegistryPublicConnector(),
            IcpPublicConnector(),
            TenderPublicConnector(),
            RecruitmentPublicConnector(),
        )
        access_messages = (
            "请先完成人机验证",
            "请拖动滑块完成滑块验证",
            "Checking your browser before accessing this source",
        )

        for connector in connectors:
            for message in access_messages:
                with self.subTest(connector=connector.key, message=message):
                    document = connector.document_from_html(
                        "https://public.example.test/verify",
                        f"<html><body><h1>{message}</h1></body></html>",
                        observed_at=OBSERVED_AT,
                    )
                    with self.assertRaises(SourceAccessRestricted):
                        connector.extract(document)

    def test_signal_connectors_skip_pages_without_required_fields(self):
        for connector in (
            TenderPublicConnector(),
            RecruitmentPublicConnector(),
        ):
            with self.subTest(connector=connector.key):
                document = self.document(connector, "empty.html")

                self.assertEqual(connector.extract(document), ())
                self.assertEqual(
                    connector.discover_from_document(document),
                    (),
                )

    def test_configured_fetch_uses_safe_http_client(self):
        requests = []

        def transport(request):
            requests.append(request)
            return httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                content=(FIXTURE_DIR / "icp.html").read_bytes(),
            )

        connector = IcpPublicConnector(
            production_url="https://beian.miit.gov.cn/sample",
            access_allowed=True,
            transport=httpx.MockTransport(transport),
            resolver=lambda hostname: ("93.184.216.34",),
            minimum_interval_seconds=0,
        )
        candidate = connector.candidate_from_url(connector.production_url)

        document = connector.fetch(candidate)

        self.assertTrue(connector.enabled)
        self.assertEqual(requests[0].headers["host"], "beian.miit.gov.cn")
        self.assertEqual(
            self.values(connector.extract(document))["icp_subject"],
            "示例星河科技有限公司",
        )

    def test_disallowed_production_hostname_cannot_enable_live_connector(self):
        connector = IcpPublicConnector(
            production_url="https://not-miit.example.test/sample",
            access_allowed=True,
        )

        self.assertFalse(connector.enabled)

    def test_live_configuration_rejects_unsafe_overrides(self):
        with self.assertRaises(TypeError):
            IcpPublicConnector(
                production_url="https://evil.example/sample",
                access_allowed=True,
                allowed_hostnames=("evil.example",),
            )

        for field, value in (
            ("access_allowed", "false"),
            ("access_allowed", 1),
            ("enabled", "false"),
            ("enabled", 1),
        ):
            with self.subTest(field=field, value=value):
                options = {
                    "production_url": "https://beian.miit.gov.cn/sample",
                    "access_allowed": True,
                    field: value,
                }
                with self.assertRaises(TypeError):
                    IcpPublicConnector(**options)
