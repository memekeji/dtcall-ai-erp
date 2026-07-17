import json

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from apps.spider.models import AcquisitionTask
from apps.spider.services.spec_parser import AcquisitionSpecParser


TARGET = "采集上海近三年有招标记录、员工50人以上的自动化设备企业"


class AcquisitionSpecParserTests(SimpleTestCase):
    def test_parses_region_industry_scale_and_recent_tender_signal(self):
        parser = AcquisitionSpecParser()

        first = parser.parse(TARGET)
        second = parser.parse(TARGET)

        self.assertEqual(first, second)
        self.assertEqual(first["version"], 1)
        self.assertEqual(first["regions"], ["上海"])
        self.assertEqual(first["industry_terms"], ["自动化设备"])
        self.assertEqual(first["employee_min"], 50)
        self.assertEqual(
            first["signals"],
            [{"type": "tender", "within_years": 3}],
        )
        self.assertEqual(
            first["contact_requirement"],
            {"required": False, "channels": []},
        )
        self.assertFalse(first["ai_enriched"])

    def test_rejects_empty_or_whitespace_target(self):
        parser = AcquisitionSpecParser()

        for target in ("", "  \t\r\n  "):
            with self.subTest(target=repr(target)):
                with self.assertRaises(ValidationError):
                    parser.parse(target)

    def test_recent_years_applies_only_to_signal_in_same_clause(self):
        spec = AcquisitionSpecParser().parse(
            "近三年有招标记录，官网和联系人"
        )

        self.assertEqual(
            spec["signals"],
            [
                {"type": "tender", "within_years": 3},
                {"type": "website"},
                {"type": "contact"},
            ],
        )

    def test_very_long_numeric_candidates_are_safely_rejected(self):
        digits = "9" * 5000

        first = AcquisitionSpecParser().parse(
            f"员工{digits}人以上，近{digits}年有招标记录"
        )
        second = AcquisitionSpecParser().parse(
            f"员工{digits}人以上，近{digits}年有招标记录"
        )

        self.assertEqual(first, second)
        self.assertIsNone(first["employee_min"])
        self.assertEqual(first["signals"], [{"type": "tender"}])

    def test_rule_numeric_candidates_use_documented_bounds(self):
        parser = AcquisitionSpecParser()

        employee_at_limit = parser.parse("员工10000000人以上的企业")
        employee_over_limit = parser.parse("员工10000001人以上的企业")
        years_at_limit = parser.parse("近100年有招标记录的企业")
        years_over_limit = parser.parse("近101年有招标记录的企业")

        self.assertEqual(employee_at_limit["employee_min"], 10_000_000)
        self.assertIsNone(employee_over_limit["employee_min"])
        self.assertEqual(
            years_at_limit["signals"],
            [{"type": "tender", "within_years": 100}],
        )
        self.assertEqual(
            years_over_limit["signals"],
            [{"type": "tender"}],
        )

    def test_negated_and_contextual_terms_do_not_create_false_signals(self):
        parser = AcquisitionSpecParser()

        no_tender = parser.parse("不需要招标记录的上海企业")
        key_contact = parser.parse("寻找关键岗位联系人")

        self.assertEqual(no_tender["signals"], [])
        self.assertNotIn(
            {"type": "recruitment"},
            key_contact["signals"],
        )
        self.assertIn({"type": "contact"}, key_contact["signals"])

    def test_wuxi_prefix_does_not_negate_positive_signals(self):
        parser = AcquisitionSpecParser()

        recruitment = parser.parse("无锡招聘企业")
        website_contact = parser.parse("无锡有官网和联系人")

        self.assertEqual(recruitment["regions"], ["无锡"])
        self.assertEqual(recruitment["signals"], [{"type": "recruitment"}])
        self.assertEqual(website_contact["regions"], ["无锡"])
        self.assertEqual(
            website_contact["signals"],
            [{"type": "website"}, {"type": "contact"}],
        )
        self.assertEqual(
            website_contact["contact_requirement"],
            {"required": True, "channels": ["website"]},
        )

    def test_direct_signal_negations_remain_effective(self):
        parser = AcquisitionSpecParser()

        for target in (
            "无需招标记录",
            "不需要招标记录",
            "不要招标记录",
            "排除招标记录",
            "没有招标记录",
            "无招标记录",
        ):
            with self.subTest(target=target):
                self.assertEqual(parser.parse(target)["signals"], [])

    def test_signal_negation_allows_only_known_function_word_bridges(self):
        parser = AcquisitionSpecParser()

        no_tender = parser.parse("不需要有招标记录")
        no_contact = parser.parse("无需提供联系方式")
        no_recruitment = parser.parse("没有任何招聘信息")

        self.assertEqual(no_tender["signals"], [])
        self.assertEqual(no_contact["signals"], [])
        self.assertEqual(
            no_contact["contact_requirement"],
            {"required": False, "channels": []},
        )
        self.assertEqual(no_recruitment["signals"], [])

        wuxi = parser.parse("无锡有官网和联系人")
        self.assertEqual(wuxi["regions"], ["无锡"])
        self.assertEqual(
            wuxi["signals"],
            [{"type": "website"}, {"type": "contact"}],
        )

    def test_repeated_rule_signals_consolidate_with_strictest_years(self):
        parser = AcquisitionSpecParser()

        missing_then_qualified = parser.parse("有招标记录，近三年中标")
        multiple_qualified = parser.parse(
            "近五年有招标记录，近三年中标，近四年投标"
        )

        self.assertEqual(
            missing_then_qualified["signals"],
            [{"type": "tender", "within_years": 3}],
        )
        self.assertEqual(
            multiple_qualified["signals"],
            [{"type": "tender", "within_years": 3}],
        )

    def test_region_extraction_rejects_road_names_and_keeps_positive_region(self):
        parser = AcquisitionSpecParser()

        road = parser.parse("北京路企业")
        region = parser.parse("上海企业")

        self.assertEqual(road["regions"], [])
        self.assertEqual(region["regions"], ["上海"])

    def test_region_aliases_resolve_longest_before_road_context_rejection(self):
        parser = AcquisitionSpecParser()

        direct_road = parser.parse("北京市路企业")
        compound_road = parser.parse("北京市东路企业")
        normal_region = parser.parse("北京市企业")

        self.assertEqual(direct_road["regions"], [])
        self.assertEqual(compound_road["regions"], [])
        self.assertEqual(normal_region["regions"], ["北京"])

    def test_employee_min_respects_clause_aware_negation(self):
        parser = AcquisitionSpecParser()

        not_required = parser.parse("不要求员工50人以上")
        unnecessary = parser.parse("无需员工100人以上")
        positive = parser.parse("员工50人以上")

        self.assertIsNone(not_required["employee_min"])
        self.assertIsNone(unnecessary["employee_min"])
        self.assertEqual(positive["employee_min"], 50)

    def test_positive_tender_and_recruitment_terms_are_preserved(self):
        spec = AcquisitionSpecParser().parse(
            "上海企业，有招标记录和招聘信息"
        )

        self.assertEqual(spec["regions"], ["上海"])
        self.assertIn({"type": "tender"}, spec["signals"])
        self.assertIn({"type": "recruitment"}, spec["signals"])

    def test_ai_unavailable_uses_rule_result(self):
        expected = AcquisitionSpecParser().parse(TARGET)

        actual = AcquisitionSpecParser(ai_enricher=None).parse(TARGET)

        self.assertEqual(actual, expected)
        self.assertFalse(actual["ai_enriched"])

    def test_ai_exception_uses_rule_result(self):
        def failing_enricher(_target, _rule_spec):
            raise RuntimeError("AI unavailable")

        expected = AcquisitionSpecParser().parse(TARGET)
        actual = AcquisitionSpecParser(ai_enricher=failing_enricher).parse(TARGET)

        self.assertEqual(actual, expected)
        self.assertFalse(actual["ai_enriched"])

    def test_invalid_ai_json_uses_rule_result(self):
        def invalid_json_enricher(_target, _rule_spec):
            return "not-json"

        expected = AcquisitionSpecParser().parse(TARGET)
        actual = AcquisitionSpecParser(ai_enricher=invalid_json_enricher).parse(TARGET)

        self.assertEqual(actual, expected)
        self.assertFalse(actual["ai_enriched"])

    def test_ai_merges_only_valid_known_fields_without_secrets(self):
        def ai_enricher(_target, _rule_spec):
            return json.dumps(
                {
                    "regions": ["苏州"],
                    "industry_terms": ["工业机器人"],
                    "employee_min": "100",
                    "signals": [
                        {"type": "website"},
                        {"type": "not-supported"},
                    ],
                    "contact_requirement": {
                        "required": True,
                        "channels": ["phone", "unsupported"],
                        "token": "nested-secret-value",
                    },
                    "api_key": "top-level-secret-value",
                    "unknown": "discard-me",
                    "version": 999,
                },
                ensure_ascii=False,
            )

        spec = AcquisitionSpecParser(ai_enricher=ai_enricher).parse(TARGET)

        self.assertEqual(spec["version"], 1)
        self.assertEqual(spec["regions"], ["上海", "苏州"])
        self.assertEqual(
            spec["industry_terms"],
            ["自动化设备", "工业机器人"],
        )
        self.assertEqual(spec["employee_min"], 50)
        self.assertEqual(
            spec["signals"],
            [
                {"type": "tender", "within_years": 3},
                {"type": "website"},
            ],
        )
        self.assertEqual(
            spec["contact_requirement"],
            {"required": True, "channels": ["phone"]},
        )
        self.assertTrue(spec["ai_enriched"])
        self.assertEqual(
            set(spec),
            {
                "version",
                "regions",
                "industry_terms",
                "employee_min",
                "signals",
                "contact_requirement",
                "ai_enriched",
            },
        )
        serialized = json.dumps(spec, ensure_ascii=False)
        self.assertNotIn("secret-value", serialized)
        self.assertNotIn("discard-me", serialized)

    def test_rule_signal_wins_ai_conflict_and_ai_fills_missing_years(self):
        def conflicting_ai(_target, _rule_spec):
            return {
                "signals": [
                    {"type": "tender", "within_years": 1},
                    {"type": "tender", "within_years": 2},
                ]
            }

        rule_wins = AcquisitionSpecParser(ai_enricher=conflicting_ai).parse(
            "近三年有招标记录"
        )
        ai_fills = AcquisitionSpecParser(ai_enricher=conflicting_ai).parse(
            "有招标记录"
        )

        self.assertEqual(
            rule_wins["signals"],
            [{"type": "tender", "within_years": 3}],
        )
        self.assertEqual(
            ai_fills["signals"],
            [{"type": "tender", "within_years": 1}],
        )

    def test_ai_only_duplicate_signal_types_consolidate(self):
        def duplicate_ai(_target, _rule_spec):
            return {
                "signals": [
                    {"type": "tender", "within_years": 5},
                    {"type": "website"},
                    {"type": "tender", "within_years": 2},
                    {"type": "website"},
                ]
            }

        spec = AcquisitionSpecParser(ai_enricher=duplicate_ai).parse("上海企业")

        self.assertEqual(
            spec["signals"],
            [
                {"type": "tender", "within_years": 2},
                {"type": "website"},
            ],
        )

    def test_contact_signal_or_channels_force_required_true(self):
        class ContradictoryRuleParser(AcquisitionSpecParser):
            def _parse_rules(self, _target):
                return {
                    "signals": [
                        {"type": "contact"},
                        {"type": "contact"},
                    ],
                    "contact_requirement": {
                        "required": False,
                        "channels": [
                            "phone",
                            "phone",
                            "invalid",
                            "email",
                        ],
                    },
                }

        contact_signal = ContradictoryRuleParser().parse("有效目标")

        def channels_only_ai(_target, _rule_spec):
            return {
                "contact_requirement": {
                    "required": False,
                    "channels": ["email", "email", "invalid", "phone"],
                }
            }

        channels_only = AcquisitionSpecParser(
            ai_enricher=channels_only_ai
        ).parse("上海企业")

        self.assertEqual(contact_signal["signals"], [{"type": "contact"}])
        self.assertEqual(
            contact_signal["contact_requirement"],
            {"required": True, "channels": ["phone", "email"]},
        )
        self.assertEqual(
            channels_only["contact_requirement"],
            {"required": True, "channels": ["email", "phone"]},
        )

    def test_final_schema_has_at_most_one_signal_per_type(self):
        class DuplicateSignalParser(AcquisitionSpecParser):
            def _parse_rules(self, _target):
                return {
                    "signals": [
                        {"type": "tender", "within_years": 5},
                        {"type": "website"},
                        {"type": "tender"},
                        {"type": "tender", "within_years": 2},
                        {"type": "website"},
                    ]
                }

        spec = DuplicateSignalParser().parse("有效目标")

        self.assertEqual(
            spec["signals"],
            [
                {"type": "tender", "within_years": 2},
                {"type": "website"},
            ],
        )
        signal_types = [signal["type"] for signal in spec["signals"]]
        self.assertEqual(len(signal_types), len(set(signal_types)))

    def test_ai_industry_terms_reject_credentials_and_enforce_list_bounds(self):
        normal_terms = [f"正常行业{i}" for i in range(25)]
        unsafe_terms = [
            "api_key=abc123",
            "sk-live-abc123",
            "token: abc123",
            "secret=abc123",
            "password:abc123",
            "authorization=Bearer abc123",
            "access_key_id=abc123",
            "key=abc123",
            "client_id:abc123",
        ]

        def ai_enricher(_target, _rule_spec):
            return {
                "industry_terms": unsafe_terms
                + ["x" * 101]
                + normal_terms
            }

        spec = AcquisitionSpecParser(ai_enricher=ai_enricher).parse("上海企业")

        self.assertEqual(spec["industry_terms"], normal_terms[:20])
        self.assertTrue(spec["ai_enriched"])
        serialized = json.dumps(spec, ensure_ascii=False).lower()
        for marker in (
            "api_key=",
            "sk-",
            "token",
            "secret",
            "password",
            "authorization",
            "access_key_id=",
            "key=",
            "client_id:",
        ):
            self.assertNotIn(marker, serialized)
        self.assertLessEqual(len(spec["industry_terms"]), 20)
        self.assertTrue(
            all(len(term) <= 100 for term in spec["industry_terms"])
        )

    def test_final_schema_validation_sanitizes_rule_result(self):
        class UnsafeRuleParser(AcquisitionSpecParser):
            def _parse_rules(self, _target):
                return {
                    "version": 999,
                    "regions": ["上海", "not-a-region"],
                    "industry_terms": ["自动化设备", "api_key=secret"],
                    "employee_min": 10_000_001,
                    "signals": [
                        {"type": "tender", "within_years": 101},
                        {"type": "website"},
                    ],
                    "contact_requirement": {
                        "required": "yes",
                        "channels": ["phone", "invalid"],
                    },
                    "ai_enriched": "yes",
                    "unknown": "discard-me",
                }

        spec = UnsafeRuleParser().parse("有效目标")

        self.assertEqual(
            spec,
            {
                "version": 1,
                "regions": ["上海"],
                "industry_terms": ["自动化设备"],
                "employee_min": None,
                "signals": [{"type": "website"}],
                "contact_requirement": {
                    "required": True,
                    "channels": ["phone"],
                },
                "ai_enriched": False,
            },
        )

    def test_final_schema_validation_sanitizes_merged_ai_result(self):
        class UnsafeAiParser(AcquisitionSpecParser):
            def _validate_ai_result(self, _raw_result):
                return {
                    "industry_terms": ["工业机器人", "token=secret"],
                    "employee_min": 10_000_001,
                    "signals": [{"type": "tender", "within_years": 101}],
                }

        spec = UnsafeAiParser(ai_enricher=lambda *_args: {}).parse("上海企业")

        self.assertEqual(spec["industry_terms"], ["工业机器人"])
        self.assertIsNone(spec["employee_min"])
        self.assertEqual(spec["signals"], [])
        self.assertTrue(spec["ai_enriched"])


class AcquisitionSpecPersistenceTests(TestCase):
    def test_persists_versioned_spec_without_secret_values(self):
        spec = AcquisitionSpecParser().parse(TARGET)

        task = AcquisitionTask.objects.create(
            name="上海自动化设备企业",
            target_description=TARGET,
            target_count=20,
            target_spec=spec,
        )

        task.refresh_from_db()
        self.assertEqual(task.target_spec, spec)
        self.assertEqual(task.target_spec["version"], 1)
        serialized = json.dumps(task.target_spec, ensure_ascii=False).lower()
        for sensitive_name in ("secret", "token", "password", "api_key"):
            self.assertNotIn(sensitive_name, serialized)
