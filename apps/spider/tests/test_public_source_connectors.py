from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from django.test import SimpleTestCase

from apps.spider.connectors.base import (
    Connector,
    ConnectorDisabled,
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
