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
