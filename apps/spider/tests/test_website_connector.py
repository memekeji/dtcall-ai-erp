from datetime import datetime, timezone
from pathlib import Path

import httpx
from django.test import SimpleTestCase

from apps.spider.connectors.website import WebsiteConnector
from apps.spider.services.contact_validation import (
    validate_cn_phone,
    validate_email,
)


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "website"
OBSERVED_AT = datetime(2026, 7, 17, 9, 0, tzinfo=timezone.utc)


class OfflineWebsite:
    def __init__(self):
        self.requests = []
        self.pages = {
            ("example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nDisallow: /private\n",
            ),
            ("www.example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nDisallow: /private\n",
            ),
            ("example.com", "/"): (
                "text/html; charset=utf-8",
                self.fixture("company_home.html"),
            ),
            ("www.example.com", "/contact"): (
                "text/html; charset=utf-8",
                self.fixture("contact.html"),
            ),
            ("www.example.com", "/team"): (
                "text/html; charset=utf-8",
                self.fixture("team.html"),
            ),
            ("www.example.com", "/news"): (
                "text/html; charset=utf-8",
                "<html><body><h1>新闻中心</h1></body></html>",
            ),
            ("www.example.com", "/products"): (
                "text/html; charset=utf-8",
                "<html><body><h1>产品中心</h1></body></html>",
            ),
            ("www.example.com", "/private/partners"): (
                "text/html; charset=utf-8",
                "<html><body>must not be requested</body></html>",
            ),
            ("www.example.com", "/brochure.pdf"): (
                "application/pdf",
                "%PDF offline",
            ),
        }

    @staticmethod
    def fixture(name):
        return (FIXTURE_DIR / name).read_text(encoding="utf-8")

    def __call__(self, request):
        host = request.headers["host"].split(":", 1)[0]
        key = (host, request.url.path)
        self.requests.append(key)
        if key not in self.pages:
            return httpx.Response(404, headers={"content-type": "text/plain"})
        content_type, text = self.pages[key]
        return httpx.Response(
            200,
            headers={"content-type": content_type},
            text=text,
        )


class WebsiteConnectorTests(SimpleTestCase):
    def make_connector(self, site, **overrides):
        values = {
            "transport": httpx.MockTransport(site),
            "resolver": lambda hostname: ("93.184.216.34",),
            "minimum_interval_seconds": 0,
            "clock": lambda: OBSERVED_AT,
        }
        values.update(overrides)
        return WebsiteConnector(**values)

    def test_discovers_canonical_domain_and_prioritizes_same_site_pages(self):
        site = OfflineWebsite()
        connector = self.make_connector(site, max_pages=4, max_depth=1)

        candidates, cursor = connector.discover(
            {"website_url": "https://example.com/"}
        )

        self.assertIsNone(cursor)
        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            [
                "https://example.com/",
                "https://www.example.com/contact",
                "https://www.example.com/team",
                "https://www.example.com/news",
            ],
        )
        self.assertEqual(
            candidates[0].metadata["canonical_domain"],
            "www.example.com",
        )
        self.assertNotIn(("www.example.com", "/products"), site.requests)
        self.assertNotIn(("www.example.com", "/private/partners"), site.requests)
        self.assertFalse(any(host == "vendor.invalid" for host, _ in site.requests))

    def test_private_suffix_tenants_are_not_treated_as_the_same_site(self):
        site = OfflineWebsite()
        site.pages = {
            ("tenant.github.io", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("tenant.github.io", "/"): (
                "text/html",
                '<html><body><a href="https://evil.github.io/contact">'
                "联系我们</a></body></html>",
            ),
            ("evil.github.io", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("evil.github.io", "/contact"): (
                "text/html",
                "<html><body>cross tenant</body></html>",
            ),
        }
        connector = self.make_connector(site, max_pages=4, max_depth=1)

        candidates, _ = connector.discover(
            {"website_url": "https://tenant.github.io/"}
        )

        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            ["https://tenant.github.io/"],
        )
        self.assertFalse(
            any(host == "evil.github.io" for host, _ in site.requests)
        )

    def test_bounds_depth_obeys_robots_and_skips_non_html(self):
        site = OfflineWebsite()
        content_type, homepage = site.pages[("example.com", "/")]
        site.pages[("example.com", "/")] = (
            content_type,
            homepage.replace(
                "</nav>",
                '<a href="/download">联系我们资料</a></nav>',
            ),
        )
        site.pages[("www.example.com", "/download")] = (
            "application/pdf",
            "%PDF no extension",
        )
        site.pages[("www.example.com", "/contact")] = (
            "text/html; charset=utf-8",
            '<html><body><a href="/contact/deep">Deep contact</a></body></html>',
        )
        site.pages[("www.example.com", "/contact/deep")] = (
            "text/html; charset=utf-8",
            "<html><body>too deep</body></html>",
        )
        connector = self.make_connector(site, max_pages=10, max_depth=1)

        candidates, _ = connector.discover(
            {"website_url": "https://example.com/"}
        )

        urls = {candidate.source_url for candidate in candidates}
        self.assertNotIn("https://www.example.com/contact/deep", urls)
        self.assertNotIn(("www.example.com", "/contact/deep"), site.requests)
        self.assertNotIn(("www.example.com", "/private/partners"), site.requests)
        self.assertNotIn("https://www.example.com/brochure.pdf", urls)
        self.assertIn(("www.example.com", "/download"), site.requests)
        self.assertNotIn("https://www.example.com/download", urls)
        self.assertLessEqual(len(candidates), 10)

    def test_canonical_host_robots_rules_stop_canonical_page_traversal(self):
        site = OfflineWebsite()
        site.pages[("www.example.com", "/robots.txt")] = (
            "text/plain",
            "User-agent: *\nDisallow: /\n",
        )
        connector = self.make_connector(site, max_pages=10, max_depth=2)

        candidates, _ = connector.discover(
            {"website_url": "https://example.com/"}
        )

        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            ["https://example.com/"],
        )
        self.assertNotIn(("www.example.com", "/contact"), site.requests)

    def test_extracts_visible_public_contacts_with_roles_and_deduplicates(self):
        site = OfflineWebsite()
        content_type, homepage = site.pages[("example.com", "/")]
        site.pages[("example.com", "/")] = (
            content_type,
            homepage.replace(
                "</main>",
                "<p>商务联系 sales@example.com</p></main>",
            ),
        )
        connector = self.make_connector(site, max_pages=4, max_depth=1)

        contacts = connector.collect({"website_url": "https://example.com/"})
        values = [dict(candidate.value) for candidate in contacts]

        self.assertEqual(len(values), 4)
        zhang = next(value for value in values if value["name"] == "张伟")
        self.assertEqual(zhang["position"], "销售总监")
        self.assertEqual(zhang["email"], "sales@example.com")
        self.assertEqual(zhang["phone"], "+8613800138000")
        self.assertEqual(zhang["verification_status"], "verified")

        wang = next(value for value in values if value["name"] == "王敏")
        self.assertEqual(wang["position"], "商务经理")
        self.assertEqual(wang["verification_status"], "unverified")

        li_na = next(value for value in values if value["name"] == "李娜")
        self.assertEqual(li_na["position"], "市场总监")
        self.assertEqual(li_na["email"], "li.na@example.com")
        self.assertEqual(li_na["phone"], "01088886666")

        chen_hao = next(value for value in values if value["name"] == "陈浩")
        self.assertEqual(chen_hao["position"], "技术总监")
        self.assertEqual(chen_hao["email"], "chen.hao@example.com")
        self.assertEqual(chen_hao["phone"], "02161234567")

        all_text = repr(values)
        self.assertNotIn("hidden@example.com", all_text)
        self.assertNotIn("style@example.com", all_text)
        self.assertNotIn("4009990000", all_text)
        for candidate in contacts:
            self.assertTrue(candidate.source_url)
            self.assertTrue(candidate.evidence_snippet)
            self.assertTrue(candidate.value["public_purpose"])

    def test_mailto_and_tel_values_are_used_when_anchor_text_is_not_the_value(self):
        html = """
            <html><body><div class='contact-card'>
              <h2>招聘联系</h2><p>赵强 人力资源经理</p>
              <a href='mailto:jobs@example.com'>发送简历</a>
              <a href='tel:021-61234567'>电话咨询</a>
            </div></body></html>
        """.encode()
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://www.example.com/recruitment",
            html,
            canonical_domain="www.example.com",
        )

        contacts = connector.extract(document)

        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0].value["email"], "jobs@example.com")
        self.assertEqual(contacts[0].value["phone"], "02161234567")
        self.assertEqual(contacts[0].value["position"], "人力资源经理")

    def test_hidden_dom_contacts_are_excluded(self):
        html = """
            <html><body>
              <div hidden><p>隐藏销售 隐藏销售经理 hidden@example.com</p></div>
              <div aria-hidden="true">
                <p>无障碍隐藏销售经理 aria-hidden@example.com</p>
              </div>
              <div style="display: none">
                <p>样式隐藏销售经理 display-none@example.com</p>
              </div>
              <div style="VISIBILITY:hidden">
                <p>不可见销售经理 visibility-hidden@example.com</p>
              </div>
              <div><p>公开销售 王明 销售经理 visible@example.com</p></div>
            </body></html>
        """.encode()
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://www.example.com/contact",
            html,
            canonical_domain="www.example.com",
        )

        contacts = connector.extract(document)

        self.assertEqual(
            [candidate.value["email"] for candidate in contacts],
            ["visible@example.com"],
        )

    def test_only_explicit_business_purpose_phones_become_contacts(self):
        html = """
            <html><body>
              <p>百度地图客服电话：400-099-8998</p>
              <p>公司销售电话：400-123-4567</p>
            </body></html>
        """.encode()
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://www.example.com/contact",
            html,
            canonical_domain="www.example.com",
        )

        contacts = connector.extract(document)

        self.assertEqual(
            [candidate.value["phone"] for candidate in contacts],
            ["4001234567"],
        )
        self.assertEqual(
            contacts[0].value["public_purpose"],
            "公开商务合作联系",
        )

    def test_external_service_ownership_overrides_business_wording(self):
        html = """
            <html><body>
              <p>百度地图商务合作电话：400-099-8998</p>
              <p>公司销售电话：400-123-4567</p>
            </body></html>
        """.encode()
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://www.example.com/contact",
            html,
            canonical_domain="www.example.com",
        )

        contacts = connector.extract(document)

        self.assertEqual(
            [candidate.value["phone"] for candidate in contacts],
            ["4001234567"],
        )

    def test_company_ownership_elsewhere_does_not_own_external_phone(self):
        html = """
            <html><body>
              <div class="contact-card">
                <p>本公司联系方式</p>
                <p>百度地图商务合作电话：400-099-8998</p>
              </div>
            </body></html>
        """.encode()
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://www.example.com/contact",
            html,
            canonical_domain="www.example.com",
        )

        contacts = connector.extract(document)

        self.assertEqual(contacts, ())

    def test_site_identity_elsewhere_in_block_does_not_own_external_phone(self):
        html = """
            <html><head><title>迅达物流 - 联系我们</title></head><body>
              <h1>迅达物流</h1>
              <div class="contact-card">
                <p>迅达物流官网</p>
                <p>百度地图商务合作电话：400-099-8998</p>
              </div>
            </body></html>
        """.encode()
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://www.example.com/contact",
            html,
            canonical_domain="www.example.com",
        )

        contacts = connector.extract(document)

        self.assertEqual(contacts, ())

    def test_official_service_industry_company_contact_is_retained(self):
        html = """
            <html><head><title>迅达物流 - 联系我们</title></head><body>
              <h1>迅达物流</h1>
              <p>迅达物流商务合作电话：400-123-4567</p>
            </body></html>
        """.encode()
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://www.example.com/contact",
            html,
            canonical_domain="www.example.com",
        )

        contacts = connector.extract(document)

        self.assertEqual(
            [candidate.value["phone"] for candidate in contacts],
            ["4001234567"],
        )

    def test_homepage_identity_is_propagated_to_contact_documents(self):
        site = OfflineWebsite()
        site.pages = {
            ("example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("example.com", "/"): (
                "text/html",
                "<html><title>迅达物流</title><body>"
                '<h1>迅达物流</h1><a href="/contact">联系我们</a>'
                "</body></html>",
            ),
            ("example.com", "/contact"): (
                "text/html",
                "<html><h1>联系我们</h1>"
                "<p>迅达物流商务合作电话：400-123-4567</p></html>",
            ),
        }
        connector = self.make_connector(site, max_pages=2, max_depth=1)

        contacts = connector.collect({"website_url": "https://example.com/"})

        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0].value["phone"], "4001234567")

    def test_homepage_title_identity_precedes_marketing_h1(self):
        site = OfflineWebsite()
        site.pages = {
            ("example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("example.com", "/"): (
                "text/html",
                "<html><title>迅达物流</title><body>"
                '<h1>让供应链更简单</h1><a href="/contact">联系我们</a>'
                "</body></html>",
            ),
            ("example.com", "/contact"): (
                "text/html",
                "<html><h1>联系我们</h1>"
                "<p>迅达物流商务合作电话：400-123-4567</p></html>",
            ),
        }
        connector = self.make_connector(site, max_pages=2, max_depth=1)

        contacts = connector.collect({"website_url": "https://example.com/"})

        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0].value["phone"], "4001234567")

    def test_spec_identity_does_not_leak_to_the_next_collect(self):
        site = OfflineWebsite()
        site.pages = {
            ("example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("example.com", "/"): (
                "text/html",
                '<html><body><a href="/contact">联系我们</a></body></html>',
            ),
            ("example.com", "/contact"): (
                "text/html",
                "<html><h1>联系我们</h1>"
                "<p>迅达物流商务合作电话：400-123-4567</p></html>",
            ),
        }
        connector = self.make_connector(site, max_pages=2, max_depth=1)

        owned = connector.collect(
            {
                "website_url": "https://example.com/",
                "company_name": "迅达物流有限公司",
            }
        )
        unknown = connector.collect({"website_url": "https://example.com/"})

        self.assertEqual(len(owned), 1)
        self.assertEqual(unknown, ())

    def test_contact_page_context_supplies_public_purpose_fallback(self):
        html = """
            <html><head><title>联系我们</title></head><body>
              <h1>联系我们</h1>
              <p>电话：010-88886666</p>
              <p>邮箱：service@example.com</p>
            </body></html>
        """.encode()
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://www.example.com/contact",
            html,
            canonical_domain="www.example.com",
        )

        contacts = connector.extract(document)

        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0].value["phone"], "01088886666")
        self.assertEqual(contacts[0].value["email"], "service@example.com")
        self.assertEqual(
            contacts[0].value["public_purpose"],
            "公开业务联系",
        )


class ContactValidationTests(SimpleTestCase):
    def test_email_checks_syntax_and_relationship_without_dropping_uncertainty(self):
        related = validate_email(" SALES@sub.example.com ", "www.example.com")
        unrelated = validate_email("sales@public-mail.test", "www.example.com")
        malformed = validate_email("not-an-email", "www.example.com")

        self.assertEqual(related.normalized_value, "sales@sub.example.com")
        self.assertEqual(related.status, "verified")
        self.assertEqual(unrelated.status, "unverified")
        self.assertEqual(malformed.status, "invalid")

    def test_email_rejects_invalid_local_part_dot_placement(self):
        for value in (
            ".sales@example.com",
            "sales.@example.com",
            "sales..team@example.com",
        ):
            with self.subTest(value=value):
                self.assertEqual(
                    validate_email(value, "www.example.com").status,
                    "invalid",
                )

    def test_chinese_phone_validation_normalizes_supported_formats(self):
        mobile = validate_cn_phone("+86 138-0013-8000")
        landline = validate_cn_phone("010-88886666")
        uncertain = validate_cn_phone("12345")

        self.assertEqual(mobile.normalized_value, "+8613800138000")
        self.assertEqual(mobile.status, "verified")
        self.assertEqual(landline.normalized_value, "01088886666")
        self.assertEqual(landline.status, "verified")
        self.assertEqual(uncertain.status, "unverified")
