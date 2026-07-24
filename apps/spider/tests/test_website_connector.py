from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from inspect import signature
from pathlib import Path
from threading import Barrier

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

    def test_http_entry_without_scheme_follows_same_site_redirect(self):
        requests = []

        def handler(request):
            host = request.headers["host"].split(":", 1)[0]
            key = (request.url.scheme, host, request.url.path)
            requests.append(key)
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            if key == ("http", "example.com", "/"):
                return httpx.Response(
                    301,
                    headers={"location": "https://www.example.com/"},
                )
            if key == ("https", "www.example.com", "/"):
                return httpx.Response(
                    200,
                    headers={"content-type": "text/html"},
                    text='<html><body><a href="/contact">联系我们</a></body></html>',
                )
            if key == ("https", "www.example.com", "/contact"):
                return httpx.Response(
                    200,
                    headers={"content-type": "text/html"},
                    text="<html><body>公开商务合作电话：400-123-4567</body></html>",
                )
            return httpx.Response(404, headers={"content-type": "text/plain"})

        connector = self.make_connector(handler, max_pages=2, max_depth=1)

        candidates, _ = connector.discover({"website_url": "http://example.com"})

        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            ["https://www.example.com/", "https://www.example.com/contact"],
        )
        self.assertIn(("http", "example.com", "/"), requests)

    def test_transient_homepage_failure_is_retried(self):
        homepage_requests = 0

        def handler(request):
            nonlocal homepage_requests
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            if request.url.path == "/":
                homepage_requests += 1
                if homepage_requests == 1:
                    return httpx.Response(503)
                return httpx.Response(
                    200,
                    headers={"content-type": "text/html"},
                    text="<html><body>公开商务合作电话：400-123-4567</body></html>",
                )
            return httpx.Response(404, headers={"content-type": "text/plain"})

        connector = self.make_connector(
            handler,
            max_pages=1,
            retry_backoff_seconds=0,
        )

        candidates, _ = connector.discover({"website_url": "example.com"})

        self.assertEqual(len(candidates), 1)
        self.assertEqual(homepage_requests, 2)

    def test_extracts_comprehensive_enterprise_profile_from_public_html(self):
        connector = self.make_connector(OfflineWebsite())
        document = connector.document_from_html(
            "https://example.com/company-profile",
            """
            <html><body>
              <h1>示例星河科技有限公司</h1>
              <table>
                <tr><th>统一社会信用代码</th><td>91310000MA1K3TEST9</td></tr>
                <tr><th>注册号</th><td>310115000123456</td></tr>
                <tr><th>组织机构代码</th><td>MA1K3TEST-9</td></tr>
                <tr><th>纳税人识别号</th><td>91310000MA1K3TEST9</td></tr>
                <tr><th>法定代表人</th><td>刘强</td></tr>
                <tr><th>注册资本</th><td>1000万人民币</td></tr>
                <tr><th>实缴资本</th><td>600万人民币</td></tr>
                <tr><th>成立日期</th><td>2020-05-20</td></tr>
                <tr><th>核准日期</th><td>2024-06-18</td></tr>
                <tr><th>经营状态</th><td>存续</td></tr>
                <tr><th>企业类型</th><td>有限责任公司</td></tr>
                <tr><th>注册地址</th><td>上海市浦东新区张江路100号</td></tr>
                <tr><th>登记机关</th><td>上海市浦东新区市场监督管理局</td></tr>
                <tr><th>营业期限</th><td>2020-05-20 至 2040-05-19</td></tr>
                <tr><th>注销日期</th><td>未注销</td></tr>
                <tr><th>经营地址</th><td>上海市浦东新区科苑路88号</td></tr>
                <tr><th>所属行业</th><td>软件和信息技术服务业</td></tr>
                <tr><th>企业规模</th><td>100-499人</td></tr>
                <tr><th>参保人数</th><td>186人</td></tr>
                <tr><th>纳税人资质</th><td>增值税一般纳税人</td></tr>
                <tr><th>经营范围</th><td>软件开发、数据服务、企业管理咨询</td></tr>
              </table>
              <section data-record-type="shareholder">
                <dl><dt>股东名称</dt><dd>上海星河投资合伙企业</dd></dl>
                <dl><dt>持股比例</dt><dd>60%</dd></dl>
                <dl><dt>认缴出资</dt><dd>600万人民币</dd></dl>
              </section>
              <section data-record-type="key-person">
                <dl><dt>姓名</dt><dd>刘强</dd></dl>
                <dl><dt>职务</dt><dd>执行董事</dd></dl>
              </section>
              <section data-record-type="job">
                <dl><dt>岗位</dt><dd>高级销售经理</dd></dl>
                <dl><dt>薪资</dt><dd>15-25K</dd></dl>
                <dl><dt>工作地点</dt><dd>上海</dd></dl>
              </section>
              <section data-record-type="change">
                <dl><dt>变更事项</dt><dd>注册资本变更</dd></dl>
                <dl><dt>变更日期</dt><dd>2024-06-18</dd></dl>
                <dl><dt>变更前</dt><dd>500万人民币</dd></dl>
                <dl><dt>变更后</dt><dd>1000万人民币</dd></dl>
              </section>
              <section data-record-type="penalty">
                <dl><dt>决定书文号</dt><dd>沪市监罚字〔2025〕1号</dd></dl>
                <dl><dt>决定日期</dt><dd>2025-03-15</dd></dl>
                <dl><dt>处罚机关</dt><dd>上海市市场监督管理局</dd></dl>
                <dl><dt>处罚结果</dt><dd>警告</dd></dl>
              </section>
              <section data-record-type="software-copyright">
                <dl><dt>软件全称</dt><dd>星河企业数据平台软件</dd></dl>
                <dl><dt>软件简称</dt><dd>星河数据</dd></dl>
                <dl><dt>版本号</dt><dd>V3.2</dd></dl>
                <dl><dt>登记号</dt><dd>2026SR0123456</dd></dl>
                <dl><dt>分类号</dt><dd>30200-0000</dd></dl>
                <dl><dt>开发完成日期</dt><dd>2025-08-01</dd></dl>
                <dl><dt>首次发表日期</dt><dd>2025-09-10</dd></dl>
                <dl><dt>登记批准日期</dt><dd>2026-01-20</dd></dl>
                <dl><dt>著作权人</dt><dd>示例星河科技有限公司</dd></dl>
                <dl><dt>状态</dt><dd>有效</dd></dl>
                <dl><dt>开发方式</dt><dd>原始取得</dd></dl>
              </section>
              <section data-record-type="patent">
                <dl><dt>专利名称</dt><dd>一种企业数据处理方法</dd></dl>
                <dl><dt>专利类型</dt><dd>发明专利</dd></dl>
                <dl><dt>申请号</dt><dd>CN202610123456.7</dd></dl>
                <dl><dt>公开号</dt><dd>CN118765432A</dd></dl>
                <dl><dt>申请日</dt><dd>2026-02-01</dd></dl>
                <dl><dt>公开日</dt><dd>2026-06-01</dd></dl>
                <dl><dt>授权日</dt><dd>2026-12-01</dd></dl>
                <dl><dt>申请人</dt><dd>示例星河科技有限公司</dd></dl>
                <dl><dt>发明人</dt><dd>刘强、李明</dd></dl>
                <dl><dt>法律状态</dt><dd>审查中</dd></dl>
                <dl><dt>IPC分类</dt><dd>G06F16/00</dd></dl>
              </section>
              <section data-record-type="trademark">
                <dl><dt>商标名称</dt><dd>星河数据</dd></dl>
                <dl><dt>申请号</dt><dd>78901234</dd></dl>
                <dl><dt>注册号</dt><dd>76543210</dd></dl>
                <dl><dt>国际分类</dt><dd>42</dd></dl>
                <dl><dt>申请日期</dt><dd>2025-03-01</dd></dl>
                <dl><dt>初审公告日期</dt><dd>2025-09-01</dd></dl>
                <dl><dt>注册公告日期</dt><dd>2025-12-01</dd></dl>
                <dl><dt>专用权期限</dt><dd>2025-12-01至2035-11-30</dd></dl>
                <dl><dt>申请人</dt><dd>示例星河科技有限公司</dd></dl>
                <dl><dt>状态</dt><dd>注册</dd></dl>
                <dl><dt>商标图片</dt><dd>https://example.com/trademark.png</dd></dl>
              </section>
              <section data-record-type="app-store">
                <dl><dt>应用名称</dt><dd>星河数据</dd></dl>
                <dl><dt>包名</dt><dd>com.xinghe.data</dd></dl>
                <dl><dt>平台</dt><dd>Android</dd></dl>
                <dl><dt>应用市场</dt><dd>华为应用市场</dd></dl>
                <dl><dt>开发者</dt><dd>示例星河科技有限公司</dd></dl>
                <dl><dt>应用分类</dt><dd>效率</dd></dl>
                <dl><dt>当前版本</dt><dd>3.2.0</dd></dl>
                <dl><dt>发布日期</dt><dd>2026-03-01</dd></dl>
                <dl><dt>更新时间</dt><dd>2026-07-01</dd></dl>
                <dl><dt>下载量</dt><dd>10万+</dd></dl>
                <dl><dt>评分</dt><dd>4.8</dd></dl>
                <dl><dt>状态</dt><dd>上架</dd></dl>
                <dl><dt>应用详情链接</dt><dd>https://appgallery.huawei.com/app/C123456</dd></dl>
              </section>
              <section data-record-type="mobile-app">
                <dl><dt>应用名称</dt><dd>星河数据</dd></dl>
                <dl><dt>包名</dt><dd>com.xinghe.data</dd></dl>
                <dl><dt>平台</dt><dd>iOS</dd></dl>
                <dl><dt>应用市场</dt><dd>Apple App Store</dd></dl>
                <dl><dt>开发者</dt><dd>示例星河科技有限公司</dd></dl>
                <dl><dt>当前版本</dt><dd>3.2.1</dd></dl>
                <dl><dt>评分</dt><dd>4.7</dd></dl>
                <dl><dt>状态</dt><dd>上架</dd></dl>
                <dl><dt>应用详情链接</dt><dd>https://apps.apple.com/app/id123456789</dd></dl>
              </section>
              <section data-record-type="website-filing">
                <dl><dt>网站名称</dt><dd>星河科技官网</dd></dl>
                <dl><dt>域名</dt><dd>xinghe-example.com</dd></dl>
                <dl><dt>备案号</dt><dd>沪ICP备20260001号</dd></dl>
                <dl><dt>备案状态</dt><dd>正常</dd></dl>
                <dl><dt>备案主体</dt><dd>示例星河科技有限公司</dd></dl>
                <dl><dt>主体类型</dt><dd>企业</dd></dl>
                <dl><dt>网站负责人</dt><dd>张伟</dd></dl>
                <dl><dt>负责人电话</dt><dd>02161234567</dd></dl>
                <dl><dt>首次备案日期</dt><dd>2020-06-01</dd></dl>
                <dl><dt>审核日期</dt><dd>2026-06-20</dd></dl>
                <dl><dt>变更日期</dt><dd>2026-06-20</dd></dl>
                <dl><dt>当前记录</dt><dd>当前</dd></dl>
                <dl><dt>变更类型</dt><dd>新增备案</dd></dl>
              </section>
              <section data-record-type="historical-filing">
                <dl><dt>网站名称</dt><dd>星河科技旧官网</dd></dl>
                <dl><dt>域名</dt><dd>old-xinghe-example.com</dd></dl>
                <dl><dt>备案号</dt><dd>沪ICP备20190001号</dd></dl>
                <dl><dt>备案状态</dt><dd>注销</dd></dl>
                <dl><dt>备案主体</dt><dd>上海星河软件有限公司</dd></dl>
                <dl><dt>网站负责人</dt><dd>李明</dd></dl>
                <dl><dt>失效日期</dt><dd>2025-12-31</dd></dl>
                <dl><dt>当前记录</dt><dd>历史</dd></dl>
                <dl><dt>变更类型</dt><dd>注销备案</dd></dl>
              </section>
              <section data-record-type="website-resolution">
                <dl><dt>解析域名</dt><dd>xinghe-example.com</dd></dl>
                <dl><dt>IP地址</dt><dd>203.0.113.10</dd></dl>
                <dl><dt>IP版本</dt><dd>IPv4</dd></dl>
                <dl><dt>归属运营商</dt><dd>中国电信</dd></dl>
                <dl><dt>国家</dt><dd>中国</dd></dl>
                <dl><dt>省份</dt><dd>上海市</dd></dl>
                <dl><dt>城市</dt><dd>上海市</dd></dl>
                <dl><dt>当前解析</dt><dd>是</dd></dl>
                <dl><dt>解析时间</dt><dd>2026-07-23T10:00:00+08:00</dd></dl>
              </section>
              <section data-record-type="dns-resolution">
                <dl><dt>域名</dt><dd>xinghe-example.com</dd></dl>
                <dl><dt>IP地址</dt><dd>2001:db8::10</dd></dl>
                <dl><dt>归属运营商</dt><dd>中国电信</dd></dl>
                <dl><dt>国家/地区</dt><dd>中国</dd></dl>
                <dl><dt>当前解析</dt><dd>是</dd></dl>
                <dl><dt>解析时间</dt><dd>2026-07-23T10:00:00+08:00</dd></dl>
              </section>
              <section data-record-type="investment-relation">
                <dl><dt>被投资企业</dt><dd>上海星河数据服务有限公司</dd></dl>
                <dl><dt>统一社会信用代码</dt><dd>91310000MA2RELATION1</dd></dl>
                <dl><dt>法定代表人</dt><dd>刘强</dd></dl>
                <dl><dt>持股比例</dt><dd>80%</dd></dl>
                <dl><dt>投资金额</dt><dd>800万人民币</dd></dl>
                <dl><dt>状态</dt><dd>存续</dd></dl>
              </section>
              <section data-record-type="annual-report">
                <dl><dt>报告年度</dt><dd>2025</dd></dl>
                <dl><dt>资产总额</dt><dd>5000万人民币</dd></dl>
                <dl><dt>营业收入</dt><dd>3200万人民币</dd></dl>
                <dl><dt>利润总额</dt><dd>600万人民币</dd></dl>
                <dl><dt>社保人数</dt><dd>186</dd></dl>
                <dl><dt>年报状态</dt><dd>已公示</dd></dl>
              </section>
              <section data-record-type="legal-risk">
                <dl><dt>风险类型</dt><dd>执行风险</dd></dl>
                <dl><dt>风险标题</dt><dd>企业执行案件</dd></dl>
                <dl><dt>案号</dt><dd>沪0115执123号</dd></dl>
                <dl><dt>法院</dt><dd>上海市浦东新区人民法院</dd></dl>
                <dl><dt>执行标的</dt><dd>100000元</dd></dl>
                <dl><dt>风险状态</dt><dd>执行中</dd></dl>
              </section>
              <section data-record-type="ssl-certificate">
                <dl><dt>证书名称</dt><dd>xinghe-example.com SSL</dd></dl>
                <dl><dt>域名</dt><dd>xinghe-example.com</dd></dl>
                <dl><dt>公开链接</dt><dd>https://xinghe-example.com</dd></dl>
                <dl><dt>证书颁发机构</dt><dd>Let's Encrypt</dd></dl>
                <dl><dt>有效期至</dt><dd>2027-07-23</dd></dl>
                <dl><dt>状态</dt><dd>有效</dd></dl>
              </section>
              <section data-record-type="official-account">
                <dl><dt>公众号名称</dt><dd>星河数据服务</dd></dl>
                <dl><dt>平台</dt><dd>微信公众号</dd></dl>
                <dl><dt>账号标识</dt><dd>gh_xinghe_data</dd></dl>
                <dl><dt>公开链接</dt><dd>https://mp.weixin.qq.com/xinghe</dd></dl>
                <dl><dt>粉丝数</dt><dd>10万+</dd></dl>
                <dl><dt>是否认证</dt><dd>已认证</dd></dl>
              </section>
            </body></html>
            """.encode("utf-8"),
            canonical_domain="example.com",
        )

        profile = connector.extract_enterprise_profile(document)

        self.assertEqual(profile["name"], "示例星河科技有限公司")
        self.assertEqual(profile["unified_credit_code"], "91310000MA1K3TEST9")
        self.assertEqual(profile["registration_number"], "310115000123456")
        self.assertEqual(profile["organization_code"], "MA1K3TEST-9")
        self.assertEqual(profile["taxpayer_number"], "91310000MA1K3TEST9")
        self.assertEqual(profile["legal_person"], "刘强")
        self.assertEqual(profile["registered_capital"], "1000万人民币")
        self.assertEqual(profile["paid_in_capital"], "600万人民币")
        self.assertEqual(profile["establishment_date"], "2020-05-20")
        self.assertEqual(profile["approval_date"], "2024-06-18")
        self.assertEqual(profile["registration_status"], "存续")
        self.assertEqual(profile["enterprise_type"], "有限责任公司")
        self.assertEqual(profile["registered_address"], "上海市浦东新区张江路100号")
        self.assertEqual(profile["registration_authority"], "上海市浦东新区市场监督管理局")
        self.assertEqual(profile["business_term"], "2020-05-20 至 2040-05-19")
        self.assertEqual(profile["extended_fields"], {"注销日期": "未注销"})
        self.assertEqual(profile["operating_address"], "上海市浦东新区科苑路88号")
        self.assertEqual(profile["industry_name"], "软件和信息技术服务业")
        self.assertEqual(profile["company_size"], "100-499人")
        self.assertEqual(profile["insured_employee_count"], 186)
        self.assertEqual(profile["taxpayer_qualification"], "增值税一般纳税人")
        self.assertEqual(profile["business_scope"], "软件开发、数据服务、企业管理咨询")
        self.assertEqual(profile["website"], "https://example.com/company-profile")
        self.assertEqual(profile["filing_domain"], "example.com")

        records = connector.extract_enterprise_records(document)

        self.assertEqual(records["shareholders"][0]["name"], "上海星河投资合伙企业")
        self.assertEqual(records["shareholders"][0]["ownership_ratio"], "60")
        self.assertEqual(records["key_persons"][0]["position"], "执行董事")
        self.assertEqual(records["job_postings"][0]["title"], "高级销售经理")
        self.assertEqual(records["job_postings"][0]["salary"], "15-25K")
        self.assertEqual(records["public_records"][0]["category"], "change")
        self.assertEqual(records["public_records"][0]["title"], "注册资本变更")
        self.assertEqual(records["public_records"][0]["record_date"], "2024-06-18")
        self.assertEqual(records["public_records"][1]["category"], "penalty")
        self.assertEqual(records["public_records"][1]["counterparty"], "上海市市场监督管理局")
        self.assertEqual(records["software_copyrights"][0]["registration_number"], "2026SR0123456")
        self.assertEqual(records["software_copyrights"][0]["version"], "V3.2")
        self.assertEqual(records["software_copyrights"][0]["extra_fields"], {"开发方式": "原始取得"})
        self.assertEqual(records["patents"][0]["application_number"], "CN202610123456.7")
        self.assertEqual(records["patents"][0]["ipc_classification"], "G06F16/00")
        self.assertEqual(records["trademarks"][0]["registration_number"], "76543210")
        self.assertEqual(records["trademarks"][0]["image_url"], "https://example.com/trademark.png")
        self.assertEqual(len(records["app_store_listings"]), 2)
        self.assertEqual(records["app_store_listings"][0]["marketplace"], "华为应用市场")
        self.assertEqual(records["app_store_listings"][1]["platform"], "iOS")
        self.assertEqual(len(records["filings"]), 2)
        self.assertEqual(records["filings"][0]["responsible_person"], "张伟")
        self.assertTrue(records["filings"][0]["is_current"])
        self.assertFalse(records["filings"][1]["is_current"])
        self.assertEqual(records["filings"][1]["domain"], "old-xinghe-example.com")
        self.assertEqual(len(records["website_resolutions"]), 2)
        self.assertEqual(records["website_resolutions"][0]["ip_version"], "IPv4")
        self.assertEqual(records["website_resolutions"][0]["operator"], "中国电信")
        self.assertEqual(records["website_resolutions"][1]["ip_address"], "2001:db8::10")
        self.assertEqual(records["website_resolutions"][1]["ip_version"], "IPv6")
        self.assertEqual(records["relationships"][0]["relationship_type"], "investment")
        self.assertEqual(records["relationships"][0]["ownership_ratio"], "80")
        self.assertEqual(records["annual_reports"][0]["report_year"], 2025)
        self.assertEqual(records["annual_reports"][0]["revenue"], "3200万人民币")
        self.assertEqual(records["legal_risks"][0]["case_number"], "沪0115执123号")
        self.assertEqual(records["web_assets"][0]["asset_type"], "ssl")
        self.assertEqual(records["web_assets"][0]["certificate_issuer"], "Let's Encrypt")
        self.assertEqual(records["public_channels"][0]["platform"], "微信公众号")
        self.assertTrue(records["public_channels"][0]["verified"])

    def test_discovers_canonical_domain_and_prioritizes_same_site_pages(self):
        site = OfflineWebsite()
        connector = self.make_connector(site, max_pages=4, max_depth=1)

        candidates, cursor = connector.discover({"website_url": "https://example.com/"})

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

    def test_relative_links_use_document_url_instead_of_canonical_url(self):
        site = OfflineWebsite()
        site.pages = {
            ("example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("example.com", "/company/index"): (
                "text/html",
                "<html><head><link rel='canonical' href='/company/'></head>"
                "<body><a href='contact'>联系我们</a></body></html>",
            ),
            ("example.com", "/company/contact"): (
                "text/html",
                "<html><body>correct contact page</body></html>",
            ),
            ("example.com", "/contact"): (
                "text/html",
                "<html><body>wrong contact page</body></html>",
            ),
        }
        connector = self.make_connector(site, max_pages=2, max_depth=1)

        candidates, _ = connector.discover(
            {"website_url": "https://example.com/company/index"}
        )

        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            [
                "https://example.com/company/index",
                "https://example.com/company/contact",
            ],
        )
        self.assertNotIn(("example.com", "/contact"), site.requests)

    def test_malformed_link_is_skipped_before_later_valid_link(self):
        site = OfflineWebsite()
        site.pages = {
            ("example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("example.com", "/"): (
                "text/html",
                "<html><body>"
                '<a href="https://[broken">损坏链接</a>'
                '<a href="/contact">联系我们</a>'
                "</body></html>",
            ),
            ("example.com", "/contact"): (
                "text/html",
                "<html><body>valid contact page</body></html>",
            ),
        }
        connector = self.make_connector(site, max_pages=2, max_depth=1)

        candidates, _ = connector.discover({"website_url": "https://example.com/"})

        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            ["https://example.com/", "https://example.com/contact"],
        )

    def test_malformed_canonical_is_ignored_before_valid_link_discovery(self):
        site = OfflineWebsite()
        site.pages = {
            ("example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("example.com", "/"): (
                "text/html",
                "<html><head>"
                '<link rel="canonical" href="https://[broken">'
                "</head><body>"
                '<a href="/contact">联系我们</a>'
                "</body></html>",
            ),
            ("example.com", "/contact"): (
                "text/html",
                "<html><body>valid contact page</body></html>",
            ),
        }
        connector = self.make_connector(site, max_pages=2, max_depth=1)

        candidates, _ = connector.discover({"website_url": "https://example.com/"})

        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            ["https://example.com/", "https://example.com/contact"],
        )
        self.assertEqual(candidates[0].metadata["canonical_domain"], "example.com")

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

        candidates, _ = connector.discover({"website_url": "https://tenant.github.io/"})

        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            ["https://tenant.github.io/"],
        )
        self.assertFalse(any(host == "evil.github.io" for host, _ in site.requests))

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

        candidates, _ = connector.discover({"website_url": "https://example.com/"})

        urls = {candidate.source_url for candidate in candidates}
        self.assertNotIn("https://www.example.com/contact/deep", urls)
        self.assertNotIn(("www.example.com", "/contact/deep"), site.requests)
        self.assertNotIn(("www.example.com", "/private/partners"), site.requests)
        self.assertNotIn("https://www.example.com/brochure.pdf", urls)
        self.assertIn(("www.example.com", "/download"), site.requests)
        self.assertNotIn("https://www.example.com/download", urls)
        self.assertLessEqual(len(candidates), 10)

    def test_max_pages_bounds_robots_requests_for_many_origins(self):
        requests = []

        def handler(request):
            host = request.headers["host"].split(":", 1)[0]
            key = (host, request.url.path)
            requests.append(key)
            if key == ("example.com", "/robots.txt"):
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            if key == ("example.com", "/"):
                links = "".join(
                    f'<a href="https://{subdomain}.example.com/contact">' "联系我们</a>"
                    for subdomain in ("one", "two", "three", "four")
                )
                return httpx.Response(
                    200,
                    headers={"content-type": "text/html"},
                    text=f"<html><body>{links}</body></html>",
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/plain"},
                text="User-agent: *\nAllow: /\n",
            )

        connector = self.make_connector(handler, max_pages=1, max_depth=1)

        candidates, _ = connector.discover({"website_url": "https://example.com/"})

        self.assertEqual(len(candidates), 1)
        self.assertEqual(
            requests,
            [("example.com", "/robots.txt"), ("example.com", "/")],
        )

    def test_discovering_another_domain_does_not_break_fetch_for_first_domain(self):
        def handler(request):
            host = request.headers["host"].split(":", 1)[0]
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=f"<html><body>{host}</body></html>",
            )

        connector = self.make_connector(handler, max_pages=1)
        first, _ = connector.discover({"website_url": "https://alpha.com/"})
        connector.discover({"website_url": "https://beta.com/"})

        document = connector.fetch(first[0])

        self.assertEqual(document.source_url, "https://alpha.com/")
        self.assertIn(b"alpha.com", document.content)

    def test_concurrent_domains_use_independent_sessions(self):
        robots_barrier = Barrier(2)

        def handler(request):
            host = request.headers["host"].split(":", 1)[0]
            if request.url.path == "/robots.txt":
                robots_barrier.wait(timeout=5)
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=f"<html><body>{host}</body></html>",
            )

        connector = self.make_connector(handler, max_pages=1, max_sessions=1)
        domains = ("alpha.com", "beta.com")

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    connector.discover,
                    {"website_url": f"https://{domain}/"},
                )
                for domain in domains
            ]
            discovered = [future.result(timeout=5)[0] for future in futures]

        self.assertEqual(
            [candidates[0].source_url for candidates in discovered],
            ["https://alpha.com/", "https://beta.com/"],
        )
        self.assertLessEqual(len(connector._sessions), 1)

    def test_sessions_are_lru_bounded_across_many_domains(self):
        self.assertIn(
            "max_sessions",
            signature(WebsiteConnector.__init__).parameters,
        )

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html><body>public page</body></html>",
            )

        connector = self.make_connector(
            handler,
            max_pages=1,
            max_sessions=4,
        )

        for index in range(24):
            connector.discover({"website_url": f"https://company-{index}.com/"})
            self.assertLessEqual(len(connector._sessions), 4)

        self.assertEqual(
            tuple(connector._sessions),
            tuple(f"company-{index}.com" for index in range(20, 24)),
        )

    def test_document_cache_is_lru_bounded_within_one_session(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html><body>public page</body></html>",
            )

        connector = self.make_connector(
            handler,
            max_pages=1,
            max_sessions=2,
        )

        for index in range(20):
            connector.discover({"website_url": f"https://example.com/page-{index}"})

        session = connector._sessions["example.com"]
        self.assertLessEqual(
            len(session.document_cache),
            connector.max_pages * 4,
        )

    def test_canonical_host_robots_rules_stop_canonical_page_traversal(self):
        site = OfflineWebsite()
        site.pages[("www.example.com", "/robots.txt")] = (
            "text/plain",
            "User-agent: *\nDisallow: /\n",
        )
        connector = self.make_connector(site, max_pages=10, max_depth=2)

        candidates, _ = connector.discover({"website_url": "https://example.com/"})

        self.assertEqual(
            [candidate.source_url for candidate in candidates],
            ["https://example.com/"],
        )
        self.assertNotIn(("www.example.com", "/contact"), site.requests)

    def test_robots_follows_same_site_https_redirect_and_honors_wildcard(self):
        for redirect_status in (301, 302):
            with self.subTest(redirect_status=redirect_status):
                requests = []

                def handler(request):
                    host = request.headers["host"].split(":", 1)[0]
                    key = (host, request.url.path)
                    requests.append(key)
                    if key == ("example.com", "/robots.txt"):
                        return httpx.Response(
                            redirect_status,
                            headers={
                                "location": "https://www.example.com/robots.txt",
                            },
                        )
                    if key == ("www.example.com", "/robots.txt"):
                        return httpx.Response(
                            200,
                            headers={"content-type": "text/plain"},
                            text="User-agent: *\nDisallow: /*.pdf$\n",
                        )
                    return httpx.Response(
                        200,
                        headers={"content-type": "text/html"},
                        text="<html><body>must not be requested</body></html>",
                    )

                connector = self.make_connector(handler)

                candidates, _ = connector.discover(
                    {"website_url": "https://example.com/files/manual.pdf"}
                )

                self.assertEqual(candidates, ())
                self.assertEqual(
                    requests,
                    [
                        ("example.com", "/robots.txt"),
                        ("www.example.com", "/robots.txt"),
                    ],
                )

    def test_robots_accepts_valid_rules_without_relying_on_mime(self):
        for content_type in ("text/html", "", "application/octet-stream"):
            with self.subTest(content_type=content_type or "missing"):
                requests = []

                def handler(request):
                    key = (
                        request.headers["host"].split(":", 1)[0],
                        request.url.path,
                    )
                    requests.append(key)
                    if key[1] == "/robots.txt":
                        headers = {"content-type": content_type} if content_type else {}
                        return httpx.Response(
                            200,
                            headers=headers,
                            content=b"User-agent: *\nDisallow: /blocked\n",
                        )
                    return httpx.Response(
                        200,
                        headers={"content-type": "text/html"},
                        text="<html><body>must not be requested</body></html>",
                    )

                connector = self.make_connector(handler)

                candidates, _ = connector.discover(
                    {"website_url": "https://example.com/blocked"}
                )

                self.assertEqual(candidates, ())
                self.assertEqual(requests, [("example.com", "/robots.txt")])

    def test_robots_rejects_unsafe_or_excessive_redirects(self):
        redirect_targets = (
            "https://outside.invalid/robots.txt",
            "http://www.example.com/robots.txt",
            "https://example.com/robots.txt",
        )
        for target in redirect_targets:
            with self.subTest(target=target):
                requests = []

                def handler(request):
                    key = (
                        request.headers["host"].split(":", 1)[0],
                        request.url.path,
                    )
                    requests.append(key)
                    if key[1] == "/robots.txt":
                        return httpx.Response(
                            302,
                            headers={"location": target},
                        )
                    return httpx.Response(
                        200,
                        headers={"content-type": "text/html"},
                        text="<html><body>must not be requested</body></html>",
                    )

                connector = self.make_connector(handler)

                candidates, _ = connector.discover(
                    {"website_url": "https://example.com/"}
                )

                self.assertEqual(candidates, ())
                self.assertEqual(requests, [("example.com", "/robots.txt")])

    def test_robots_limits_redirect_count(self):
        requests = []

        def handler(request):
            path = request.url.path
            requests.append(path)
            if path == "/robots.txt":
                next_path = "/robots-1"
            elif path.startswith("/robots-"):
                next_path = f"/robots-{int(path.rsplit('-', 1)[1]) + 1}"
            else:
                return httpx.Response(
                    200,
                    headers={"content-type": "text/html"},
                    text="<html><body>must not be requested</body></html>",
                )
            return httpx.Response(302, headers={"location": next_path})

        connector = self.make_connector(handler)

        candidates, _ = connector.discover({"website_url": "https://example.com/"})

        self.assertEqual(candidates, ())
        self.assertEqual(
            requests,
            ["/robots.txt", "/robots-1", "/robots-2", "/robots-3"],
        )

    def test_robots_status_failures_use_conservative_semantics(self):
        for status, expected_count in ((404, 1), (403, 0), (500, 0)):
            with self.subTest(status=status):
                requests = []

                def handler(request):
                    requests.append(request.url.path)
                    if request.url.path == "/robots.txt":
                        return httpx.Response(status)
                    return httpx.Response(
                        200,
                        headers={"content-type": "text/html"},
                        text="<html><body>public page</body></html>",
                    )

                connector = self.make_connector(handler, max_pages=1)

                candidates, _ = connector.discover(
                    {"website_url": "https://example.com/"}
                )

                self.assertEqual(len(candidates), expected_count)
                self.assertEqual(
                    requests,
                    ["/robots.txt", "/"] if status == 404 else ["/robots.txt"],
                )

    def test_robots_cache_is_lru_bounded_across_many_origins(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html><body>public page</body></html>",
            )

        connector = self.make_connector(handler, max_pages=1)

        for index in range(20):
            connector.discover({"website_url": f"https://s{index}.example.com/"})

        session = connector._sessions["example.com"]
        self.assertLessEqual(len(session.robots), connector.max_pages * 4)
        self.assertEqual(
            tuple(session.robots),
            tuple(f"https://s{index}.example.com" for index in range(16, 20)),
        )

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

    def test_parent_contact_card_aggregates_channels_from_sibling_blocks(self):
        html = """
            <html><body>
              <div class="contact-card">
                <div class="person">
                  <p>张伟 销售经理</p>
                  <a href="mailto:sales@example.com">销售邮箱</a>
                </div>
                <p>销售电话：<a href="tel:021-61234567">立即联系</a></p>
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

        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0].value["name"], "张伟")
        self.assertEqual(contacts[0].value["position"], "销售经理")
        self.assertEqual(contacts[0].value["email"], "sales@example.com")
        self.assertEqual(contacts[0].value["phone"], "02161234567")

    def test_semantic_contact_container_keeps_sibling_name_and_channels(self):
        html = """
            <html><body>
              <main class="contact-card">
                <h1>联系我们</h1>
                <p>张伟 销售经理</p>
                <p>公开商务合作联系：电话 021-61234567，邮箱 sales@example.com</p>
              </main>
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
        self.assertEqual(contacts[0].value["name"], "张伟")
        self.assertEqual(contacts[0].value["position"], "销售经理")
        self.assertEqual(contacts[0].value["email"], "sales@example.com")
        self.assertEqual(contacts[0].value["phone"], "02161234567")

    def test_multiple_child_contacts_do_not_break_single_card_aggregation(self):
        connector = self.make_connector(OfflineWebsite())

        team_document = connector.document_from_html(
            "https://www.example.com/team",
            """
                <html><body><div class="team-list">
                  <div class="person">
                    <p>张伟 销售经理</p>
                    <p>销售邮箱 sales@example.com</p>
                  </div>
                  <div class="person">
                    <p>李娜 市场总监</p>
                    <p>媒体联系 +86 138-0013-8000</p>
                  </div>
                </div></body></html>
            """.encode(),
            canonical_domain="www.example.com",
        )
        single_document = connector.document_from_html(
            "https://www.example.com/contact",
            """
                <html><body><div class="contact-card">
                  <div class="person">
                    <p>王明 销售经理</p>
                    <p>销售邮箱 wang@example.com</p>
                  </div>
                  <p>销售电话 021-61234567</p>
                </div></body></html>
            """.encode(),
            canonical_domain="www.example.com",
        )

        team_contacts = connector.extract(team_document)
        single_contacts = connector.extract(single_document)

        team_values = {
            candidate.value["name"]: candidate.value
            for candidate in team_contacts
            if candidate.value["name"]
        }
        self.assertEqual(set(team_values), {"张伟", "李娜"})
        self.assertEqual(team_values["张伟"]["email"], "sales@example.com")
        self.assertEqual(team_values["张伟"]["phone"], "")
        self.assertEqual(team_values["李娜"]["email"], "")
        self.assertEqual(team_values["李娜"]["phone"], "+8613800138000")

        self.assertEqual(len(single_contacts), 1)
        self.assertEqual(single_contacts[0].value["name"], "王明")
        self.assertEqual(single_contacts[0].value["email"], "wang@example.com")
        self.assertEqual(single_contacts[0].value["phone"], "02161234567")

    def test_named_contacts_are_not_merged_by_a_shared_company_phone(self):
        html = """
            <html><body>
              <div class="contact-card">
                <p>张伟 销售经理</p>
                <p>销售邮箱 sales@example.com</p>
                <p>公司总机 010-88886666</p>
              </div>
              <div class="contact-card">
                <p>李娜 市场总监</p>
                <p>媒体邮箱 media@example.com</p>
                <p>公司总机 010-88886666</p>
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

        self.assertEqual(
            [candidate.value["name"] for candidate in contacts],
            ["张伟", "李娜"],
        )
        self.assertEqual(
            [candidate.value["email"] for candidate in contacts],
            ["sales@example.com", "media@example.com"],
        )

    def test_collect_keeps_conflicting_names_that_share_a_company_phone(self):
        site = OfflineWebsite()
        site.pages = {
            ("example.com", "/robots.txt"): (
                "text/plain",
                "User-agent: *\nAllow: /\n",
            ),
            ("example.com", "/"): (
                "text/html",
                "<html><body><div class='contact-card'>"
                "<p>张伟 销售经理 sales@example.com 010-88886666</p>"
                "</div><a href='/media'>媒体联系</a></body></html>",
            ),
            ("example.com", "/media"): (
                "text/html",
                "<html><body><div class='contact-card'>"
                "<p>李娜 市场总监 媒体邮箱 media@example.com "
                "010-88886666</p>"
                "</div></body></html>",
            ),
        }
        connector = self.make_connector(site, max_pages=2, max_depth=1)

        contacts = connector.collect({"website_url": "https://example.com/"})

        self.assertEqual(
            [candidate.value["name"] for candidate in contacts],
            ["张伟", "李娜"],
        )
        self.assertEqual(
            [candidate.value["email"] for candidate in contacts],
            ["sales@example.com", "media@example.com"],
        )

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

    def test_external_profile_links_do_not_discard_official_contact(self):
        html = """
            <html><body>
              <p class="contact-card">
                张伟 销售经理 sales@example.com
                <a href="https://www.linkedin.com/in/zhang-wei">LinkedIn</a>
                <a href="https://weixin.qq.com/company/example">微信公众号</a>
              </p>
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
        self.assertEqual(contacts[0].value["name"], "张伟")
        self.assertEqual(contacts[0].value["email"], "sales@example.com")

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

    def test_fetch_rebuilds_cached_document_with_candidate_identity(self):
        site = OfflineWebsite()
        observed_times = iter(OBSERVED_AT.replace(minute=minute) for minute in range(4))
        connector = self.make_connector(
            site,
            max_pages=1,
            clock=lambda: next(observed_times),
        )

        first, _ = connector.discover(
            {
                "website_url": "https://example.com/",
                "company_name": "甲方科技有限公司",
            }
        )
        second, _ = connector.discover(
            {
                "website_url": "https://example.com/",
                "company_name": "乙方科技有限公司",
            }
        )

        document = connector.fetch(first[0])

        self.assertEqual(first[0].metadata["site_identity"], "甲方科技")
        self.assertEqual(second[0].metadata["site_identity"], "乙方科技")
        self.assertEqual(document.observed_at, first[0].observed_at)
        self.assertEqual(document.metadata, first[0].metadata)

    def test_fetch_uses_candidate_content_version_from_cache(self):
        state = {"content": b"<html><body>version one</body></html>"}

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                content=state["content"],
            )

        observed_times = iter(OBSERVED_AT.replace(second=second) for second in range(4))
        connector = self.make_connector(
            handler,
            max_pages=1,
            clock=lambda: next(observed_times),
        )

        first, _ = connector.discover(
            {
                "website_url": "https://example.com/",
                "company_name": "甲方科技有限公司",
            }
        )
        state["content"] = b"<html><body>version two</body></html>"
        second, _ = connector.discover(
            {
                "website_url": "https://example.com/",
                "company_name": "乙方科技有限公司",
            }
        )

        self.assertIn("content_hash", first[0].metadata)
        document = connector.fetch(first[0])

        self.assertNotEqual(
            first[0].metadata["content_hash"],
            second[0].metadata["content_hash"],
        )
        self.assertEqual(document.content, b"<html><body>version one</body></html>")
        self.assertEqual(document.content_hash, first[0].metadata["content_hash"])
        self.assertEqual(document.observed_at, first[0].observed_at)

    def test_fetch_returns_actual_observation_after_version_cache_miss(self):
        state = {"content": b""}
        requests = []

        def handler(request):
            requests.append(request.url.path)
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    text="User-agent: *\nAllow: /\n",
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                content=state["content"],
            )

        observed_times = iter(
            OBSERVED_AT.replace(second=second) for second in range(11)
        )
        connector = self.make_connector(
            handler,
            max_pages=1,
            clock=lambda: next(observed_times),
        )

        candidates = []
        for version in range(1, 6):
            state["content"] = f"<html><body>version {version}</body></html>".encode()
            discovered, _ = connector.discover(
                {
                    "website_url": "https://example.com/",
                    "company_name": "甲方科技有限公司",
                }
            )
            candidates.append(discovered[0])

        self.assertIn("content_hash", candidates[0].metadata)
        state["content"] = b"<html><body>version 6</body></html>"
        document = connector.fetch(candidates[0])

        self.assertEqual(document.content, state["content"])
        self.assertNotEqual(document.observed_at, candidates[0].observed_at)
        self.assertNotEqual(
            document.content_hash,
            candidates[0].metadata["content_hash"],
        )
        self.assertEqual(document.metadata["site_identity"], "甲方科技")
        self.assertEqual(requests.count("/"), 6)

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
