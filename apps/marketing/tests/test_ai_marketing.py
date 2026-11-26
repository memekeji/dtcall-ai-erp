import json
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.spider.models import (
    EnterpriseJobPosting,
    EnterpriseNews,
    EnterpriseProfile,
    EnterpriseTender,
    FieldEvidence,
    SourceDocument,
)


class StubAIClient:
    def __init__(self, responses=None, error=None):
        self.responses = list(responses or [])
        self.error = error
        self.requests = []

    def chat_completion(self, messages, **kwargs):
        self.requests.append({"messages": messages, "kwargs": kwargs})
        if self.error:
            raise self.error
        return json.dumps(self.responses.pop(0), ensure_ascii=False)


class MarketingAIServiceTests(TestCase):
    def setUp(self):
        self.profile = EnterpriseProfile.objects.create(
            name="上海精工自动化有限公司",
            unified_credit_code="91310000MARKETING01",
            establishment_date=date(2018, 5, 9),
            registration_status="存续",
            enterprise_type="有限责任公司",
            registered_capital="1000万元人民币",
            operating_address="上海市浦东新区",
            industry_name="通用设备制造业",
            company_size="50-99人",
            insured_employee_count=68,
            business_scope="工业自动化设备研发、生产与销售",
            website="https://example.com",
            filing_domain="example.com",
            completeness=Decimal("0.90"),
            confidence=Decimal("0.9200"),
            marketing_eligible=True,
        )
        self.document = SourceDocument.objects.create(
            source_key="registry_public",
            source_url="https://public.example.com/company/1",
            observed_at=timezone.now(),
            content_hash="registry-document-1",
            content_text="企业所属行业为通用设备制造业。",
        )
        self.industry_evidence = FieldEvidence.objects.create(
            profile=self.profile,
            document=self.document,
            field_name="industry_name",
            field_value=self.profile.industry_name,
            evidence_snippet="行业：通用设备制造业",
            confidence=Decimal("0.9500"),
            observed_at=timezone.now(),
        )
        self.tender = EnterpriseTender.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="tender-1",
            source_url="https://public.example.com/tender/1",
            observed_at=timezone.now(),
            project_name="智能产线升级项目",
            tender_date=date(2026, 6, 1),
            purchaser="某制造集团",
            winning_bidder=self.profile.name,
            amount=Decimal("2800000.00"),
        )
        self.job = EnterpriseJobPosting.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="job-1",
            source_url="https://public.example.com/jobs/1",
            observed_at=timezone.now(),
            title="自动化工程师",
            salary="15-25K",
            education="本科",
            experience="3-5年",
            location="上海",
            status="招聘中",
        )
        self.news = EnterpriseNews.objects.create(
            profile=self.profile,
            source_document=self.document,
            source_record_key="news-1",
            source_url="https://public.example.com/news/1",
            observed_at=timezone.now(),
            title="企业发布新一代自动化产品",
            published_at=timezone.now(),
            sentiment="positive",
        )

    def service(self, client):
        from apps.marketing.services.ai_marketing import MarketingAIService

        return MarketingAIService(ai_client=client)

    def test_research_is_grounded_in_authorized_dossier_evidence(self):
        evidence_ref = f"field:{self.industry_evidence.pk}"
        tender_ref = f"tender:{self.tender.pk}"
        client = StubAIClient(
            [
                {
                    "summary": "该企业聚焦自动化设备并有近期中标记录。",
                    "signals": [
                        {
                            "kind": "industry_fit",
                            "detail": "企业属于通用设备制造业。",
                            "evidence_refs": [evidence_ref],
                        },
                        {
                            "kind": "purchase_signal",
                            "detail": "近期中标智能产线项目。",
                            "evidence_refs": [tender_ref],
                        },
                    ],
                    "confidence": 0.88,
                }
            ]
        )

        result = self.service(client).research_enterprise(self.profile)

        self.assertTrue(result["ai_enriched"])
        self.assertEqual(result["confidence"], 0.88)
        self.assertEqual(
            {
                ref
                for signal in result["signals"]
                for ref in signal["evidence_refs"]
            },
            {evidence_ref, tender_ref},
        )
        prompt = client.requests[0]["messages"][1]["content"]
        self.assertIn(self.profile.name, prompt)
        self.assertNotIn("unified_credit_code", prompt)
        self.assertNotIn("phone", prompt)
        self.assertNotIn("email", prompt)

    def test_score_is_bounded_and_drops_reasons_without_known_evidence(self):
        evidence_ref = f"field:{self.industry_evidence.pk}"
        client = StubAIClient(
            [
                {
                    "score": 143,
                    "reasons": [
                        {"reason": "行业匹配", "evidence_refs": [evidence_ref]},
                        {"reason": "营收高速增长", "evidence_refs": ["model:guess"]},
                    ],
                    "recommended_action": "优先联系采购负责人",
                }
            ]
        )

        result = self.service(client).score_lead(self.profile)

        self.assertEqual(result["score"], 100)
        self.assertEqual(
            result["reasons"],
            [
                {
                    "reason": "行业匹配",
                    "evidence_refs": [evidence_ref],
                }
            ],
        )
        self.assertEqual(result["recommended_action"], "优先联系采购负责人")

    def test_news_signal_uses_stable_evidence_reference(self):
        news_ref = f"news:{self.news.pk}"
        client = StubAIClient(
            [
                {
                    "summary": "企业近期发布产品动态。",
                    "signals": [
                        {
                            "kind": "news_signal",
                            "detail": "企业发布新一代自动化产品。",
                            "evidence_refs": [news_ref],
                        }
                    ],
                    "confidence": 0.8,
                }
            ]
        )

        result = self.service(client).research_enterprise(self.profile)

        self.assertEqual(result["signals"][0]["evidence_refs"], [news_ref])

    def test_content_keeps_placeholders_and_removes_unsupported_claims(self):
        tender_ref = f"tender:{self.tender.pk}"
        client = StubAIClient(
            [
                {
                    "subject": "{{ customer_name }}智能产线交流",
                    "body": (
                        "{{ contact_name }}您好，关注到贵司近期参与智能产线升级项目。"
                        "贵司营收连续三年增长50%。{{ secret_token }}"
                    ),
                    "claims": [
                        {
                            "text": "贵司近期参与智能产线升级项目。",
                            "evidence_refs": [tender_ref],
                        },
                        {
                            "text": "贵司营收连续三年增长50%。",
                            "evidence_refs": [tender_ref],
                        },
                    ],
                }
            ]
        )

        result = self.service(client).generate_content(
            self.profile,
            channel="email",
            objective="预约产品交流",
            product_knowledge=[
                {
                    "id": "product:automation-platform",
                    "fact": "平台用于自动化设备客户线索管理。",
                }
            ],
        )

        self.assertIn("{{ customer_name }}", result["subject"])
        self.assertIn("{{ contact_name }}", result["body"])
        self.assertIn("智能产线升级项目", result["body"])
        self.assertNotIn("营收连续三年增长", result["body"])
        self.assertNotIn("secret_token", result["body"])
        self.assertEqual(len(result["claims"]), 1)
        self.assertEqual(result["removed_claims"], ["贵司营收连续三年增长50%。"])

    def test_ai_failure_uses_deterministic_research_and_score_fallback(self):
        client = StubAIClient(error=TimeoutError("model unavailable"))
        service = self.service(client)

        research = service.research_enterprise(self.profile)
        first_score = service.score_lead(self.profile)
        second_score = service.score_lead(self.profile)

        self.assertFalse(research["ai_enriched"])
        self.assertTrue(research["summary"])
        self.assertFalse(first_score["ai_enriched"])
        self.assertEqual(first_score, second_score)
        self.assertGreaterEqual(first_score["score"], 0)
        self.assertLessEqual(first_score["score"], 100)
        self.assertTrue(first_score["reasons"])

    def test_reply_classification_accepts_valid_structured_class(self):
        client = StubAIClient(
            [
                {
                    "reply_class": "positive",
                    "intent_score": 86,
                    "next_action": "安排销售顾问回电",
                    "reason": "明确要求进一步沟通",
                }
            ]
        )

        result = self.service(client).classify_reply("可以，明天下午联系我详谈")

        self.assertEqual(result["reply_class"], "positive")
        self.assertEqual(result["intent_score"], 86)
        self.assertFalse(result["suppression_required"])
        self.assertTrue(result["ai_enriched"])

    def test_unsubscribe_language_overrides_ai_and_forces_suppression(self):
        client = StubAIClient(
            [
                {
                    "reply_class": "positive",
                    "intent_score": 99,
                    "next_action": "继续跟进",
                    "reason": "模型误判",
                }
            ]
        )

        result = self.service(client).classify_reply("请立即退订，不要再联系我")

        self.assertEqual(result["reply_class"], "unsubscribe")
        self.assertEqual(result["intent_score"], 0)
        self.assertTrue(result["suppression_required"])
        self.assertEqual(result["suppression_reason"], "unsubscribe")
        self.assertFalse(result["ai_enriched"])
        self.assertEqual(client.requests, [])

    def test_business_scenario_catalog_includes_marketing_ai_roles(self):
        from apps.ai.services.business_scenarios import (
            get_business_ai_task_type,
        )

        self.assertEqual(
            get_business_ai_task_type("enterprise_research"),
            "customer_analysis",
        )
        self.assertEqual(
            get_business_ai_task_type("lead_scoring"),
            "customer_analysis",
        )
        self.assertEqual(
            get_business_ai_task_type("marketing_content"),
            "text_generation",
        )
        self.assertEqual(
            get_business_ai_task_type("marketing_reply"),
            "customer_analysis",
        )
