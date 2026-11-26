from __future__ import annotations

import hashlib
import heapq
import re
import time
from ipaddress import ip_address as parse_ip_address
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field as dataclass_field
from datetime import datetime, timezone
from itertools import count
from threading import Lock, RLock
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup, Tag
from protego import Protego

from apps.spider.services.contact_validation import (
    registrable_domain,
    validate_cn_phone,
    validate_email,
)

from .base import (
    ComplianceDeclaration,
    Connector,
    ConnectorCapabilities,
    ConnectorHealth,
    DiscoveredCandidate,
    FetchedDocument,
    FieldCandidate,
    InvalidSourceData,
    RetryableSourceError,
    SourceAccessRestricted,
    SourceRateLimited,
)
from .http import DEFAULT_USER_AGENT, SafeHttpClient


HTML_CONTENT_TYPES = ("text/html", "application/xhtml+xml")
MAX_ROBOTS_REDIRECTS = 3
MAX_DOCUMENT_REDIRECTS = 5
PENDING_LINK_FACTOR = 4
ROBOTS_DISALLOW_ALL = "User-agent: *\nDisallow: /\n"
LINK_HINTS = (
    ("contact", "联系", "商务", "销售"),
    ("about", "关于"),
    ("team", "团队"),
    ("management", "管理层", "管理团队"),
    ("news", "新闻", "媒体"),
    ("qualification", "资质", "荣誉"),
    ("product", "产品"),
    ("recruitment", "招聘", "人才"),
)
NON_HTML_EXTENSIONS = frozenset(
    {
        ".7z",
        ".avi",
        ".doc",
        ".docx",
        ".gif",
        ".jpeg",
        ".jpg",
        ".mp3",
        ".mp4",
        ".pdf",
        ".png",
        ".ppt",
        ".pptx",
        ".rar",
        ".svg",
        ".webp",
        ".xls",
        ".xlsx",
        ".zip",
    }
)
EMAIL_FINDER = re.compile(
    r"(?<![\w.+-])[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,63}",
    re.IGNORECASE,
)
PHONE_FINDER = re.compile(
    r"(?<!\d)(?:\+?86[-\s]?)?1[3-9](?:[-\s]?\d){9}(?!\d)"
    r"|(?<!\d)(?:\+?86[-\s]?)?0\d{2,3}[-\s]?\d{7,8}"
    r"(?:[-\s]?\d{1,6})?(?!\d)"
    r"|(?<!\d)(?:400|800)[-\s]?\d{3}[-\s]?\d{4}(?!\d)",
)
POSITION_PATTERN = re.compile(
    r"(人力资源(?:经理|总监)|销售(?:经理|总监|顾问)|商务(?:经理|总监)|"
    r"市场(?:经理|总监)|品牌(?:经理|总监)|采购(?:经理|总监)|"
    r"运营(?:经理|总监)|技术(?:经理|总监)|客户经理|总经理|董事长|"
    r"经理|总监|负责人|联系人)"
)
EXPLICIT_CONTACT_CLASS = re.compile(
    r"(?:contact|person|staff|member|team|management)",
    re.IGNORECASE,
)
EXTERNAL_OWNERSHIP_MARKERS = (
    "第三方",
    "外部平台",
)
EXTERNAL_SERVICE_ENTITY_PATTERN = re.compile(
    r"(?P<entity>[A-Za-z0-9\u4e00-\u9fff]{2,30}?"
    r"(?:地图|导航|快递|物流|外卖|支付|打车|票务)(?:服务|平台)?)"
)
COMPANY_OWNERSHIP_PATTERN = re.compile(
    r"(?:本公司|我司|本企业|公司(?:自有|官方|销售|商务|业务|招聘|采购))"
)
OWNERSHIP_CONTEXT_TAGS = frozenset(
    {"address", "article", "div", "li", "p", "section", "td", "th", "tr"}
)
OWNERSHIP_ENTITY_BRIDGES = frozenset(
    {
        "",
        "的",
        "自有",
        "官方",
        "销售",
        "商务",
        "业务",
        "招聘",
        "采购",
        "旗下",
        "旗下的",
    }
)
CONTACT_PAGE_PATH_PATTERN = re.compile(
    r"(?:^|/)(?:contact(?:-us)?|contacts?|lianxi)(?:/|$)",
    re.IGNORECASE,
)
CONTACT_PAGE_HEADING_MARKERS = ("联系我们", "联系方式", "contact us")
IDENTITY_PAGE_LABELS = (
    "联系我们",
    "联系方式",
    "管理团队",
    "新闻中心",
    "产品中心",
    "关于我们",
    "contact us",
    "home",
    "首页",
)
COMPANY_SUFFIX_PATTERN = re.compile(
    r"(?:有限责任公司|股份有限公司|有限公司|集团有限公司|集团|公司|企业)$"
)
ENTERPRISE_PROFILE_LABELS = {
    "name": ("企业名称", "公司名称", "单位名称", "名称"),
    "former_names": ("曾用名", "历史名称"),
    "unified_credit_code": (
        "统一社会信用代码",
        "统一社会信用代码/注册号",
        "社会信用代码",
    ),
    "registration_number": ("注册号",),
    "organization_code": ("组织机构代码", "组织机构代码证"),
    "taxpayer_number": ("纳税人识别号", "税号"),
    "legal_person": ("法定代表人", "法人代表", "负责人", "法人"),
    "establishment_date": ("成立日期", "注册日期", "成立时间"),
    "approval_date": ("核准日期", "核准时间"),
    "registration_status": ("经营状态", "登记状态", "企业状态", "状态"),
    "enterprise_type": ("企业类型", "公司类型", "主体类型", "类型"),
    "registration_authority": ("登记机关", "登记机构"),
    "business_term": ("营业期限", "经营期限"),
    "registered_capital": ("注册资本",),
    "paid_in_capital": ("实缴资本",),
    "registered_address": ("注册地址", "住所", "注册地"),
    "operating_address": ("经营地址", "办公地址", "联系地址"),
    "industry_code": ("国标行业代码", "行业代码"),
    "industry_name": ("国标行业", "所属行业", "行业"),
    "company_size": ("企业规模", "公司规模", "人员规模"),
    "insured_employee_count": ("参保人数", "社保人数"),
    "taxpayer_qualification": ("纳税人资质", "纳税人资格"),
    "business_scope": ("经营范围", "业务范围"),
}
ENTERPRISE_PUBLIC_RECORD_TYPES = {
    "branch": "branch",
    "change": "change",
    "administrative-license": "license",
    "penalty": "penalty",
    "inspection": "inspection",
    "abnormal": "abnormal",
    "serious-illegal": "serious-illegal",
    "judicial-case": "judicial-case",
    "court-announcement": "court-announcement",
    "enforcement": "enforcement",
    "dishonest": "dishonest",
    "tax-arrears": "tax-arrears",
    "equity-pledge": "equity-pledge",
    "chattel-mortgage": "chattel-mortgage",
    "external-investment": "investment",
    "guarantee": "guarantee",
    "customs": "customs",
    "environmental": "environmental",
    "land": "land",
    "equity-change": "equity-change",
    "deregistration": "deregistration",
    "judicial-auction": "judicial-auction",
    "consumption-limit": "consumption-limit",
    "equity-freeze": "equity-freeze",
    "tax-credit": "tax-credit",
    "social-security": "social-security",
    "bond": "bond",
}


@dataclass
class _WebsiteSession:
    domain: str
    client: SafeHttpClient
    document_cache: OrderedDict[tuple[str, str], "_CachedResponse"] = dataclass_field(
        default_factory=OrderedDict
    )
    robots: OrderedDict[str, Protego] = dataclass_field(default_factory=OrderedDict)
    lock: Any = dataclass_field(default_factory=RLock, repr=False)
    active_count: int = 0


@dataclass(frozen=True)
class _CachedResponse:
    content: bytes
    content_type: str


class WebsiteConnector(Connector):
    key = "website"
    enabled = True
    compliance = ComplianceDeclaration(
        allows_automated_access=True,
        note="Only public HTML pages allowed by robots.txt are collected.",
    )

    def __init__(
        self,
        *,
        max_pages: int = 12,
        max_depth: int = 2,
        max_sessions: int = 8,
        transport: httpx.BaseTransport | Callable | None = None,
        resolver: Callable[[str], tuple[str, ...]] | None = None,
        minimum_interval_seconds: float = 1.0,
        user_agent: str = DEFAULT_USER_AGENT,
        clock: Callable[[], datetime] | None = None,
        request_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_pages <= 0:
            raise ValueError("max_pages must be positive")
        if max_depth < 0:
            raise ValueError("max_depth cannot be negative")
        if max_sessions <= 0:
            raise ValueError("max_sessions must be positive")
        if request_retries < 0:
            raise ValueError("request_retries cannot be negative")
        if retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds cannot be negative")
        self.max_pages = max_pages
        self.max_depth = max_depth
        self.max_sessions = max_sessions
        self.robots_cache_limit = max_pages * PENDING_LINK_FACTOR
        self._transport = transport
        self._resolver = resolver
        self._minimum_interval_seconds = minimum_interval_seconds
        self._user_agent = user_agent
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._request_retries = request_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._sleeper = sleeper
        self._sessions: OrderedDict[str, _WebsiteSession] = OrderedDict()
        self._sessions_lock = Lock()

    def discover(
        self,
        spec: Mapping[str, Any],
        cursor: Any = None,
    ) -> tuple[tuple[DiscoveredCandidate, ...], Any]:
        del cursor
        start_url = self._start_url(spec)
        session = self._acquire_session(
            registrable_domain(urlsplit(start_url).hostname or "")
        )
        try:
            return self._discover_with_session(spec, start_url, session)
        finally:
            self._release_session(session)

    def _discover_with_session(
        self,
        spec: Mapping[str, Any],
        start_url: str,
        session: _WebsiteSession,
    ) -> tuple[tuple[DiscoveredCandidate, ...], Any]:
        if not self._robots_allowed(session, start_url):
            return (), None

        spec_identity = self._normalize_site_identity(str(spec.get("company_name", "")))
        homepage = self._request_document(
            session,
            start_url,
            depth=0,
            site_identity=spec_identity,
        )
        site_identity = spec_identity or str(homepage.metadata.get("site_identity", ""))
        canonical_url = self._canonical_url(homepage, session.domain) or homepage.source_url
        canonical_domain = urlsplit(canonical_url).hostname or ""
        canonical_parts = urlsplit(canonical_url)
        source_parts = urlsplit(homepage.source_url)
        homepage_link_base = urlunsplit(
            (
                canonical_parts.scheme,
                canonical_parts.netloc,
                source_parts.path,
                source_parts.query,
                "",
            )
        )
        homepage = self.document_from_html(
            homepage.source_url,
            homepage.content,
            canonical_domain=canonical_domain,
            content_type=homepage.content_type,
            depth=0,
            site_identity=site_identity,
        )
        documents = [homepage]
        attempted = 1
        queued = {homepage.source_url}
        sequence = count()
        pending: list[tuple[int, int, int, str]] = []
        self._enqueue_links(
            pending,
            queued,
            homepage,
            base_url=homepage_link_base,
            depth=1,
            sequence=sequence,
            pending_limit=self.max_pages * PENDING_LINK_FACTOR,
            allowed_domain=session.domain,
        )

        while pending and attempted < self.max_pages:
            _, _, depth, url = heapq.heappop(pending)
            if depth > self.max_depth:
                continue
            attempted += 1
            if not self._robots_allowed(session, url):
                continue
            try:
                document = self._request_document(
                    session,
                    url,
                    depth=depth,
                    canonical_domain=canonical_domain,
                    site_identity=site_identity,
                )
            except InvalidSourceData:
                continue
            documents.append(document)
            if depth < self.max_depth:
                self._enqueue_links(
                    pending,
                    queued,
                    document,
                    base_url=document.source_url,
                    depth=depth + 1,
                    sequence=sequence,
                    pending_limit=self.max_pages * PENDING_LINK_FACTOR,
                    allowed_domain=session.domain,
                )

        candidates = tuple(
            DiscoveredCandidate(
                source_key=self.key,
                source_url=document.source_url,
                source_record_key=document.source_url,
                observed_at=document.observed_at,
                metadata={
                    **document.metadata,
                    "content_hash": document.content_hash,
                },
            )
            for document in documents
        )
        return candidates, None

    def fetch(self, candidate: DiscoveredCandidate) -> FetchedDocument:
        hostname = urlsplit(candidate.source_url).hostname or ""
        session = self._acquire_session(registrable_domain(hostname))
        try:
            cache_key = (
                candidate.source_url,
                str(candidate.metadata.get("content_hash", "")),
            )
            with session.lock:
                cached = session.document_cache.get(cache_key)
                if cached is not None:
                    session.document_cache.move_to_end(cache_key)
            if cached is None:
                return self._request_document(
                    session,
                    candidate.source_url,
                    depth=int(candidate.metadata.get("depth", 0)),
                    canonical_domain=str(
                        candidate.metadata.get("canonical_domain", "")
                    ),
                    site_identity=str(candidate.metadata.get("site_identity", "")),
                )
            return self._document_for_candidate(candidate, cached)
        finally:
            self._release_session(session)

    def extract(self, document: FetchedDocument) -> tuple[FieldCandidate, ...]:
        if self._media_type(document.content_type) not in HTML_CONTENT_TYPES:
            return ()
        soup = BeautifulSoup(document.content, "html.parser")
        for hidden in soup.select("script, style, noscript, template"):
            hidden.decompose()
        for hidden in soup.find_all(self._is_hidden_element):
            if hidden.parent is not None:
                hidden.decompose()

        page_purpose = self._contact_page_purpose(soup, document.source_url)
        records = []
        seen_blocks = set()
        for block in self._contact_blocks(
            soup,
            allow_page_fallback=bool(page_purpose),
        ):
            marker = id(block)
            if marker in seen_blocks:
                continue
            seen_blocks.add(marker)
            record = self._extract_record(
                block,
                document,
                page_purpose=page_purpose,
            )
            if record is not None:
                records.append(record)
        records = self._deduplicate_records(records)

        return tuple(
            FieldCandidate(
                source_key=self.key,
                source_url=record["source_url"],
                observed_at=document.observed_at,
                field_name="contact",
                value={
                    "name": record["name"],
                    "position": record["position"],
                    "phone": record["phone"],
                    "email": record["email"],
                    "type": record["type"],
                    "public_purpose": record["public_purpose"],
                    "verification_status": record["verification_status"],
                },
                evidence_snippet=record["evidence_snippet"],
                confidence=record["confidence"],
                metadata={"validation": record["validation"]},
            )
            for record in records
        )

    def collect(self, spec: Mapping[str, Any]) -> tuple[FieldCandidate, ...]:
        candidates, _ = self.discover(spec)
        contacts = []
        for candidate in candidates:
            contacts.extend(self.extract(self.fetch(candidate)))
        return self._deduplicate_candidates(contacts)

    def extract_enterprise_profile(self, document: FetchedDocument) -> dict[str, Any]:
        if self._media_type(document.content_type) not in HTML_CONTENT_TYPES:
            return {}
        soup = BeautifulSoup(document.content, "html.parser")
        for hidden in soup.select("script, style, noscript, template"):
            hidden.decompose()
        for hidden in soup.find_all(self._is_hidden_element):
            if hidden.parent is not None:
                hidden.decompose()
        for record_block in soup.select('[data-record-type], [class$="-record"]'):
            record_block.decompose()

        labeled = self._enterprise_labeled_values(soup)
        profile = {}
        for field_name, aliases in ENTERPRISE_PROFILE_LABELS.items():
            value = self._first_enterprise_value(labeled, (field_name, *aliases))
            if value:
                profile[field_name] = value

        if not profile.get("name"):
            heading = soup.find("h1")
            if heading is not None:
                profile["name"] = heading.get_text(" ", strip=True)
        establishment_date = profile.get("establishment_date", "")
        date_match = re.search(
            r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})",
            establishment_date,
        )
        if date_match:
            year, month, day = (int(part) for part in date_match.groups())
            profile["establishment_date"] = f"{year:04d}-{month:02d}-{day:02d}"
        approval_date = profile.get("approval_date", "")
        approval_match = re.search(
            r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})",
            approval_date,
        )
        if approval_match:
            year, month, day = (int(part) for part in approval_match.groups())
            profile["approval_date"] = f"{year:04d}-{month:02d}-{day:02d}"
        insured_count = profile.get("insured_employee_count", "")
        count_match = re.search(r"\d+", insured_count.replace(",", ""))
        if count_match:
            profile["insured_employee_count"] = int(count_match.group())

        parsed_url = urlsplit(document.source_url)
        profile["website"] = document.source_url
        profile["filing_domain"] = parsed_url.hostname or ""
        extra_fields = self._enterprise_extra_fields(soup)
        if extra_fields:
            profile["extended_fields"] = extra_fields
        return {key: value for key, value in profile.items() if value not in (None, "")}

    def extract_enterprise_records(self, document: FetchedDocument) -> dict[str, list[dict[str, Any]]]:
        if self._media_type(document.content_type) not in HTML_CONTENT_TYPES:
            return {}
        soup = BeautifulSoup(document.content, "html.parser")
        for hidden in soup.select("script, style, noscript, template"):
            hidden.decompose()
        record_specs = {
            "shareholders": (("shareholder", "shareholders"), self._shareholder_record),
            "key_persons": (("key-person", "key_person", "management"), self._key_person_record),
            "job_postings": (("job", "job-posting", "recruitment"), self._job_record),
            "tenders": (("tender", "bid"), self._tender_record),
            "news": (("news", "company-news"), self._news_record),
            "ip_assets": (("ip", "ip-asset", "patent", "trademark"), self._ip_record),
            "filings": (("filing", "icp", "website-filing", "historical-filing"), self._filing_record),
            "website_resolutions": (("website-resolution", "dns-resolution"), self._website_resolution_record),
            "financings": (("financing", "investment"), self._financing_record),
            "certificates": (("certificate", "qualification", "license"), self._certificate_record),
            "digital_products": (("digital-product", "product"), self._digital_product_record),
            "software_copyrights": (("software-copyright", "software-copyrights", "software-copyright-record"), self._software_copyright_record),
            "patents": (("patent", "patents", "patent-record"), self._patent_record),
            "trademarks": (("trademark", "trademarks", "trademark-record"), self._trademark_record),
            "app_store_listings": (("app-store", "mobile-app", "app-store-listing"), self._app_store_record),
            "relationships": (("relationship", "investment-relation", "relationship-branch", "parent-company", "beneficial-owner", "actual-controller", "affiliate"), self._relationship_record),
            "annual_reports": (("annual-report", "annual-report-info", "enterprise-annual-report"), self._annual_report_record),
            "legal_risks": (("legal-risk", "judicial-risk", "execution-risk", "credit-risk"), self._legal_risk_record),
            "web_assets": (("domain-asset", "subdomain", "ssl-certificate", "cdn-asset", "hosting-asset", "website-technology", "web-asset"), self._web_asset_record),
            "public_channels": (("public-channel", "social-account", "official-account", "mini-program", "video-account"), self._public_channel_record),
            "public_records": (tuple(ENTERPRISE_PUBLIC_RECORD_TYPES), self._public_record),
        }
        records = {}
        for record_name, (record_types, parser) in record_specs.items():
            blocks = []
            for record_type in record_types:
                blocks.extend(soup.select(f"[data-record-type='{record_type}'], .{record_type}-record"))
            parsed_records = []
            for block in {id(item): item for item in blocks}.values():
                record = parser(block)
                if record:
                    record["source_url"] = document.source_url
                    parsed_records.append(record)
            if parsed_records:
                records[record_name] = parsed_records
        return records

    @classmethod
    def _record_value(cls, block: Tag, *labels: str) -> str:
        return cls._first_enterprise_value(
            cls._enterprise_labeled_values(block),
            labels,
        )

    @classmethod
    def _record_heading(cls, block: Tag) -> str:
        heading = block.find(("h1", "h2", "h3", "h4"))
        return heading.get_text(" ", strip=True) if heading else ""

    @classmethod
    def _shareholder_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "股东名称", "股东", "名称")
        if not name:
            return {}
        return {
            "name": name,
            "ownership_ratio": re.sub(r"%", "", cls._record_value(block, "持股比例", "股权比例")),
            "subscribed_capital": cls._record_value(block, "认缴出资", "认缴额", "出资额"),
        }

    @classmethod
    def _key_person_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "姓名", "人员姓名", "主要人员")
        if not name:
            return {}
        return {"name": name, "position": cls._record_value(block, "职务", "职位", "任职")}

    @classmethod
    def _job_record(cls, block: Tag) -> dict[str, Any]:
        title = cls._record_value(block, "招聘岗位", "岗位", "职位名称", "职位") or cls._record_heading(block)
        if not title:
            return {}
        return {
            "title": title,
            "salary": cls._record_value(block, "薪资", "薪酬", "薪资待遇"),
            "education": cls._record_value(block, "学历", "学历要求"),
            "experience": cls._record_value(block, "经验", "工作经验"),
            "location": cls._record_value(block, "地区", "工作地点", "所在地"),
            "status": cls._record_value(block, "状态", "招聘状态"),
        }

    @classmethod
    def _tender_record(cls, block: Tag) -> dict[str, Any]:
        project_name = cls._record_value(block, "项目名称", "招标项目") or cls._record_heading(block)
        if not project_name:
            return {}
        return {
            "project_name": project_name,
            "tender_date": cls._record_value(block, "中标日期", "公告日期", "日期"),
            "purchaser": cls._record_value(block, "招标/采购单位", "招标单位", "采购单位", "采购人"),
            "winning_bidder": cls._record_value(block, "中标单位", "供应商", "成交单位"),
            "amount": cls._record_value(block, "中标金额", "成交金额", "金额"),
            "contact_name": cls._record_value(block, "项目联系人", "采购联系人", "联系人"),
            "contact_phone": cls._record_value(block, "联系电话", "电话", "手机"),
        }

    @classmethod
    def _news_record(cls, block: Tag) -> dict[str, Any]:
        title = cls._record_value(block, "标题", "新闻标题") or cls._record_heading(block)
        return {"title": title, "published_at": cls._record_value(block, "发布日期", "发布时间", "日期"), "sentiment": cls._record_value(block, "情感", "舆情"), "risk_tag": cls._record_value(block, "风险标签", "风险") } if title else {}

    @classmethod
    def _ip_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "名称", "专利名称", "商标名称") or cls._record_heading(block)
        return {"asset_type": cls._record_value(block, "资产类型", "类型"), "name": name, "registration_number": cls._record_value(block, "登记号", "申请号", "专利号"), "status": cls._record_value(block, "状态", "法律状态")} if name else {}

    @classmethod
    def _filing_record(cls, block: Tag) -> dict[str, Any]:
        domain = cls._record_value(block, "域名", "网站域名")
        if not domain:
            return {}
        record_type = str(block.get("data-record-type", "")).strip()
        current_marker = cls._record_value(block, "当前记录", "当前状态", "是否当前")
        is_current = record_type != "historical-filing" and current_marker not in {"历史", "否", "失效"}
        excluded = {
            "网站名称", "网站名", "域名", "网站域名", "备案号", "ICP备案号", "状态", "备案状态",
            "备案主体", "主体名称", "主体类型", "网站负责人", "负责人", "负责人电话", "负责人邮箱",
            "首次备案日期", "审核日期", "变更日期", "失效日期", "当前记录", "当前状态", "是否当前", "变更类型",
        }
        return {
            "website_name": cls._record_value(block, "网站名称", "网站名"),
            "domain": domain,
            "filing_number": cls._record_value(block, "备案号", "ICP备案号"),
            "status": cls._record_value(block, "状态", "备案状态"),
            "filing_subject": cls._record_value(block, "备案主体", "主体名称"),
            "subject_type": cls._record_value(block, "主体类型"),
            "responsible_person": cls._record_value(block, "网站负责人", "负责人"),
            "responsible_phone": cls._record_value(block, "负责人电话", "联系电话"),
            "responsible_email": cls._record_value(block, "负责人邮箱", "联系邮箱"),
            "first_filed_date": cls._record_value(block, "首次备案日期"),
            "review_date": cls._record_value(block, "审核日期", "审核通过日期"),
            "change_date": cls._record_value(block, "变更日期"),
            "expiry_date": cls._record_value(block, "失效日期", "注销日期"),
            "is_current": is_current,
            "change_type": cls._record_value(block, "变更类型", "变更事项"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _website_resolution_record(cls, block: Tag) -> dict[str, Any]:
        domain = cls._record_value(block, "解析域名", "域名", "网站域名")
        ip_address = cls._record_value(block, "IP地址", "IP", "解析IP")
        if not domain or not ip_address:
            return {}
        ip_version = cls._record_value(block, "IP版本", "IP类型")
        if not ip_version:
            try:
                ip_version = f"IPv{parse_ip_address(ip_address).version}"
            except ValueError:
                ip_version = ""
        excluded = {
            "解析域名", "域名", "网站域名", "IP地址", "IP", "解析IP", "IP版本", "IP类型",
            "归属运营商", "运营商", "国家", "国家/地区", "地区", "省份", "城市", "当前解析", "是否当前", "解析时间",
        }
        return {
            "domain": domain,
            "ip_address": ip_address,
            "ip_version": ip_version,
            "operator": cls._record_value(block, "归属运营商", "运营商"),
            "country": cls._record_value(block, "国家", "国家/地区"),
            "region": cls._record_value(block, "地区"),
            "province": cls._record_value(block, "省份"),
            "city": cls._record_value(block, "城市"),
            "is_current": cls._record_value(block, "当前解析", "是否当前") not in {"否", "历史", "失效"},
            "resolved_at": cls._record_value(block, "解析时间", "查询时间"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _financing_record(cls, block: Tag) -> dict[str, Any]:
        values = {"round": cls._record_value(block, "融资轮次", "轮次"), "financing_date": cls._record_value(block, "融资日期", "日期"), "amount": cls._record_value(block, "融资金额", "金额"), "investor_name": cls._record_value(block, "投资方", "投资机构")}
        return values if any(values.values()) else {}

    @classmethod
    def _certificate_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "证书名称", "许可证名称", "名称") or cls._record_heading(block)
        return {"name": name, "certificate_number": cls._record_value(block, "证书编号", "许可证编号", "编号"), "valid_from": cls._record_value(block, "生效日期", "开始日期"), "valid_until": cls._record_value(block, "有效期至", "截止日期"), "status": cls._record_value(block, "状态", "证书状态")} if name else {}

    @classmethod
    def _digital_product_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "产品名称", "名称") or cls._record_heading(block)
        return {"product_type": cls._record_value(block, "产品类型", "类型"), "name": name, "public_url": cls._record_value(block, "公开链接", "产品链接", "链接"), "public_account": cls._record_value(block, "公开账号", "账号"), "status": cls._record_value(block, "状态", "产品状态")} if name else {}

    @classmethod
    def _record_extra_fields(cls, block: Tag, excluded: set[str]) -> dict[str, str]:
        return {
            key: value
            for key, value in dict(cls._enterprise_labeled_pairs(block)).items()
            if key not in excluded
        }

    @classmethod
    def _software_copyright_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "软件全称", "软件名称", "名称") or cls._record_heading(block)
        if not name:
            return {}
        excluded = {
            "软件全称", "软件名称", "名称", "软件简称", "版本号", "登记号", "软件著作权登记号",
            "分类号", "开发完成日期", "首次发表日期", "登记批准日期", "著作权人", "权利人", "状态", "法律状态",
        }
        return {
            "name": name,
            "short_name": cls._record_value(block, "软件简称", "简称"),
            "version": cls._record_value(block, "版本号", "版本"),
            "registration_number": cls._record_value(block, "登记号", "软件著作权登记号"),
            "classification_number": cls._record_value(block, "分类号", "软件分类号"),
            "development_date": cls._record_value(block, "开发完成日期"),
            "first_publication_date": cls._record_value(block, "首次发表日期", "首次发表"),
            "approval_date": cls._record_value(block, "登记批准日期", "批准日期", "登记日期"),
            "copyright_owner": cls._record_value(block, "著作权人", "权利人"),
            "status": cls._record_value(block, "状态", "法律状态"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _patent_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "专利名称", "名称") or cls._record_heading(block)
        if not name:
            return {}
        excluded = {
            "专利名称", "名称", "专利类型", "类型", "申请号", "公开号", "申请日", "公开日", "授权日",
            "申请人", "发明人", "法律状态", "状态", "IPC分类", "IPC 分类", "国际专利分类",
        }
        return {
            "name": name,
            "patent_type": cls._record_value(block, "专利类型", "类型"),
            "application_number": cls._record_value(block, "申请号", "专利申请号"),
            "publication_number": cls._record_value(block, "公开号", "公开编号"),
            "application_date": cls._record_value(block, "申请日", "申请日期"),
            "publication_date": cls._record_value(block, "公开日", "公开日期"),
            "grant_date": cls._record_value(block, "授权日", "授权日期"),
            "applicant": cls._record_value(block, "申请人", "专利权人"),
            "inventor": cls._record_value(block, "发明人", "发明人名单"),
            "legal_status": cls._record_value(block, "法律状态", "状态"),
            "ipc_classification": cls._record_value(block, "IPC分类", "IPC 分类", "国际专利分类"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _trademark_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "商标名称", "名称") or cls._record_heading(block)
        if not name:
            return {}
        excluded = {
            "商标名称", "名称", "申请号", "注册号", "国际分类", "类别", "申请日期", "申请日",
            "初审公告日期", "初审公告日", "注册公告日期", "注册公告日", "专用权期限", "申请人", "权利人",
            "状态", "法律状态", "商标图片", "图片", "图片链接",
        }
        return {
            "name": name,
            "application_number": cls._record_value(block, "申请号"),
            "registration_number": cls._record_value(block, "注册号"),
            "international_class": cls._record_value(block, "国际分类", "类别"),
            "application_date": cls._record_value(block, "申请日期", "申请日"),
            "preliminary_announcement_date": cls._record_value(block, "初审公告日期", "初审公告日"),
            "registration_announcement_date": cls._record_value(block, "注册公告日期", "注册公告日"),
            "exclusive_right_period": cls._record_value(block, "专用权期限"),
            "applicant": cls._record_value(block, "申请人", "权利人"),
            "status": cls._record_value(block, "状态", "法律状态"),
            "image_url": cls._record_value(block, "商标图片", "图片", "图片链接"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _app_store_record(cls, block: Tag) -> dict[str, Any]:
        name = cls._record_value(block, "应用名称", "App名称", "名称") or cls._record_heading(block)
        if not name:
            return {}
        excluded = {
            "应用名称", "App名称", "名称", "包名", "Bundle ID", "BundleID", "平台", "应用市场", "市场",
            "开发者", "开发商", "应用分类", "分类", "当前版本", "版本", "发布日期", "上架日期", "更新时间",
            "下载量", "安装量", "评分", "状态", "应用详情链接", "详情链接", "链接",
        }
        return {
            "name": name,
            "package_id": cls._record_value(block, "包名", "Bundle ID", "BundleID"),
            "platform": cls._record_value(block, "平台"),
            "marketplace": cls._record_value(block, "应用市场", "市场"),
            "developer": cls._record_value(block, "开发者", "开发商"),
            "category": cls._record_value(block, "应用分类", "分类"),
            "version": cls._record_value(block, "当前版本", "版本"),
            "release_date": cls._record_value(block, "发布日期", "上架日期"),
            "updated_date": cls._record_value(block, "更新时间", "更新日期"),
            "download_count": cls._record_value(block, "下载量", "安装量"),
            "rating": cls._record_value(block, "评分", "用户评分"),
            "status": cls._record_value(block, "状态"),
            "detail_url": cls._record_value(block, "应用详情链接", "详情链接", "链接"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _relationship_record(cls, block: Tag) -> dict[str, Any]:
        record_type = str(block.get("data-record-type", "")).strip()
        type_map = {
            "investment-relation": "investment",
            "relationship-branch": "branch",
            "parent-company": "parent",
            "beneficial-owner": "beneficial-owner",
            "actual-controller": "actual-controller",
            "affiliate": "affiliate",
        }
        relationship_type = type_map.get(record_type, cls._record_value(block, "关系类型", "关联类型")) or "other"
        name = cls._record_value(
            block,
            "关联主体",
            "被投资企业",
            "分支机构名称",
            "上级企业",
            "实际控制人",
            "最终受益人",
            "名称",
        ) or cls._record_heading(block)
        if not name:
            return {}
        excluded = {
            "关系类型", "关联类型", "关联主体", "被投资企业", "分支机构名称", "上级企业",
            "实际控制人", "最终受益人", "名称", "统一社会信用代码", "法定代表人", "持股比例",
            "认缴出资", "投资金额", "状态", "注册地址", "地址",
        }
        return {
            "relationship_type": relationship_type,
            "name": name,
            "unified_credit_code": cls._record_value(block, "统一社会信用代码", "信用代码"),
            "legal_person": cls._record_value(block, "法定代表人", "负责人"),
            "ownership_ratio": re.sub(r"%", "", cls._record_value(block, "持股比例", "股权比例")),
            "subscribed_capital": cls._record_value(block, "认缴出资", "认缴额", "注册资本"),
            "invested_amount": cls._record_value(block, "投资金额", "投资额"),
            "status": cls._record_value(block, "状态", "登记状态"),
            "address": cls._record_value(block, "注册地址", "地址", "经营地址"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _annual_report_record(cls, block: Tag) -> dict[str, Any]:
        year = cls._record_value(block, "报告年度", "年度", "年份")
        year_match = re.search(r"(?:19|20)\d{2}", year)
        if not year_match:
            year_match = re.search(r"(?:19|20)\d{2}", cls._record_heading(block))
        if not year_match:
            return {}
        excluded = {
            "报告年度", "年度", "年份", "报告日期", "资产总额", "资产", "负债总额", "负债", "营业收入",
            "收入", "利润总额", "利润", "纳税总额", "纳税", "从业人数", "员工人数", "社保人数",
            "年报网站", "网站", "年报状态", "状态",
        }
        return {
            "report_year": int(year_match.group()),
            "report_date": cls._record_value(block, "报告日期", "公示日期"),
            "assets": cls._record_value(block, "资产总额", "资产"),
            "liabilities": cls._record_value(block, "负债总额", "负债"),
            "revenue": cls._record_value(block, "营业收入", "收入"),
            "profit": cls._record_value(block, "利润总额", "利润"),
            "tax": cls._record_value(block, "纳税总额", "纳税"),
            "employee_count": cls._record_value(block, "从业人数", "员工人数"),
            "social_security_count": cls._record_value(block, "社保人数", "参保人数"),
            "websites": [value for value in cls._record_value(block, "年报网站", "网站").split(",") if value],
            "status": cls._record_value(block, "年报状态", "状态"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _legal_risk_record(cls, block: Tag) -> dict[str, Any]:
        record_type = str(block.get("data-record-type", "")).strip()
        risk_type = cls._record_value(block, "风险类型", "类型") or record_type.removesuffix("-risk") or "other"
        title = cls._record_value(block, "风险标题", "标题", "案由", "事项") or cls._record_heading(block)
        if not title:
            return {}
        excluded = {
            "风险类型", "类型", "风险标题", "标题", "案由", "事项", "案号", "文书号", "执行案号",
            "法院", "法院或机关", "机关", "立案日期", "决定日期", "涉案金额", "金额", "相关主体",
            "被执行人", "状态", "风险状态", "内容", "详情",
        }
        return {
            "risk_type": risk_type,
            "title": title,
            "case_number": cls._record_value(block, "案号", "文书号", "执行案号"),
            "court": cls._record_value(block, "法院", "法院或机关", "机关"),
            "filing_date": cls._record_value(block, "立案日期"),
            "decision_date": cls._record_value(block, "决定日期", "裁判日期", "公告日期"),
            "amount": cls._record_value(block, "涉案金额", "金额", "执行标的"),
            "subject": cls._record_value(block, "相关主体", "被执行人", "当事人"),
            "status": cls._record_value(block, "状态", "风险状态", "执行状态"),
            "content": cls._record_value(block, "内容", "详情", "风险内容", "处罚内容"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _web_asset_record(cls, block: Tag) -> dict[str, Any]:
        record_type = str(block.get("data-record-type", "")).strip()
        type_map = {
            "domain-asset": "domain", "subdomain": "subdomain", "ssl-certificate": "ssl",
            "cdn-asset": "cdn", "hosting-asset": "hosting", "website-technology": "technology",
        }
        asset_type = type_map.get(record_type, cls._record_value(block, "资产类型", "类型") or "other")
        name = cls._record_value(block, "资产名称", "域名", "子域名", "证书名称", "技术名称", "名称") or cls._record_heading(block)
        if not name:
            return {}
        excluded = {
            "资产类型", "类型", "资产名称", "域名", "子域名", "证书名称", "技术名称", "名称", "网站域名",
            "公开链接", "网址", "解析端点", "IP地址", "服务商", "CDN服务商", "云服务商", "归属运营商",
            "运营商", "ASN", "证书颁发机构", "颁发机构", "生效日期", "有效期至", "截止日期", "技术栈", "状态",
        }
        return {
            "asset_type": asset_type,
            "name": name,
            "domain": cls._record_value(block, "域名", "子域名", "网站域名"),
            "url": cls._record_value(block, "公开链接", "网址", "链接"),
            "endpoint": cls._record_value(block, "解析端点", "IP地址", "IP"),
            "provider": cls._record_value(block, "服务商", "CDN服务商", "云服务商"),
            "operator": cls._record_value(block, "归属运营商", "运营商"),
            "asn": cls._record_value(block, "ASN", "自治系统号"),
            "certificate_issuer": cls._record_value(block, "证书颁发机构", "颁发机构"),
            "valid_from": cls._record_value(block, "生效日期", "开始日期"),
            "valid_until": cls._record_value(block, "有效期至", "截止日期"),
            "technology": cls._record_value(block, "技术栈", "网站技术", "技术"),
            "status": cls._record_value(block, "状态"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _public_channel_record(cls, block: Tag) -> dict[str, Any]:
        record_type = str(block.get("data-record-type", "")).strip()
        type_map = {
            "social-account": "social-account", "official-account": "official-account",
            "mini-program": "mini-program", "video-account": "video-account",
        }
        channel_type = type_map.get(record_type, cls._record_value(block, "渠道类型", "账号类型") or "other")
        name = cls._record_value(block, "账号名称", "渠道名称", "公众号名称", "小程序名称", "应用名称", "名称") or cls._record_heading(block)
        if not name:
            return {}
        excluded = {
            "渠道类型", "账号类型", "账号名称", "渠道名称", "公众号名称", "小程序名称", "应用名称", "名称",
            "平台", "账号标识", "账号ID", "公开链接", "主页链接", "粉丝数", "订阅数", "是否认证", "认证状态", "状态",
        }
        verified = cls._record_value(block, "是否认证", "认证状态")
        return {
            "channel_type": channel_type,
            "platform": cls._record_value(block, "平台"),
            "name": name,
            "account_id": cls._record_value(block, "账号标识", "账号ID", "原始ID"),
            "url": cls._record_value(block, "公开链接", "主页链接", "链接"),
            "followers": cls._record_value(block, "粉丝数", "订阅数", "关注量"),
            "verified": verified not in {"", "否", "未认证", "否"} if verified else None,
            "status": cls._record_value(block, "状态", "运营状态"),
            "extra_fields": cls._record_extra_fields(block, excluded),
        }

    @classmethod
    def _public_record(cls, block: Tag) -> dict[str, Any]:
        record_type = str(block.get("data-record-type", "")).strip()
        if not record_type:
            record_type = next(
                (
                    class_name.removesuffix("-record")
                    for class_name in block.get("class", ())
                    if class_name.endswith("-record")
                ),
                "",
            )
        category = ENTERPRISE_PUBLIC_RECORD_TYPES.get(record_type)
        if not category:
            return {}

        title = cls._record_value(
            block,
            "变更事项",
            "分支机构名称",
            "决定书文号",
            "案号",
            "执行案号",
            "公告标题",
            "企业名称",
            "事项",
            "标题",
            "名称",
            "文号",
        ) or cls._record_heading(block)
        if not title:
            return {}

        before_value = cls._record_value(block, "变更前", "变更前内容")
        after_value = cls._record_value(block, "变更后", "变更后内容")
        content = cls._record_value(
            block,
            "内容",
            "详情",
            "案由",
            "事由",
            "处罚内容",
            "列入原因",
            "变更内容",
        )
        if not content and (before_value or after_value):
            content = f"变更前：{before_value or '未披露'}；变更后：{after_value or '未披露'}"

        return {
            "category": category,
            "title": title,
            "record_date": cls._record_value(
                block,
                "变更日期",
                "决定日期",
                "公示日期",
                "立案日期",
                "发布日期",
                "成立日期",
                "登记日期",
                "日期",
            ),
            "status": cls._record_value(
                block,
                "状态",
                "处罚结果",
                "检查结果",
                "执行状态",
                "结果",
            ),
            "amount": cls._record_value(
                block,
                "涉案金额",
                "执行标的",
                "罚款金额",
                "出资额",
                "担保金额",
                "金额",
            ),
            "counterparty": cls._record_value(
                block,
                "处罚机关",
                "执行法院",
                "登记机关",
                "被投资企业",
                "关联方",
                "相对方",
                "负责人",
            ),
            "content": content,
            "extra_fields": dict(cls._enterprise_labeled_pairs(block)),
        }

    def document_from_html(
        self,
        source_url: str,
        content: bytes,
        *,
        canonical_domain: str = "",
        content_type: str = "text/html; charset=utf-8",
        depth: int = 0,
        site_identity: str = "",
    ) -> FetchedDocument:
        observed_at = self._clock()
        if not isinstance(observed_at, datetime):
            raise TypeError("clock must return a datetime")
        normalized_identity = self._normalize_site_identity(site_identity)
        if not normalized_identity:
            normalized_identity = self._site_identity_from_html(content)
        content_hash = hashlib.sha256(content).hexdigest()
        return FetchedDocument(
            source_key=self.key,
            source_url=self._normalize_url(source_url),
            observed_at=observed_at,
            content=content,
            content_type=content_type,
            content_hash=content_hash,
            metadata={
                "canonical_domain": canonical_domain,
                "depth": depth,
                "site_identity": normalized_identity,
                "content_hash": content_hash,
            },
        )

    def health_check(self) -> ConnectorHealth:
        return ConnectorHealth(
            available=self.enabled,
            detail="bounded public website crawler available",
            checked_at=self._clock(),
        )

    def capabilities(self) -> ConnectorCapabilities:
        return ConnectorCapabilities(
            fields=("contact", *ENTERPRISE_PROFILE_LABELS),
            regions=("CN",),
            refresh_interval_seconds=86400,
        )

    def close(self) -> None:
        with self._sessions_lock:
            sessions = tuple(self._sessions.values())
            self._sessions = OrderedDict()
        for session in sessions:
            session.client.close()

    def _acquire_session(self, domain: str) -> _WebsiteSession:
        if not domain:
            raise SourceAccessRestricted("website hostname is required")
        with self._sessions_lock:
            session = self._sessions.get(domain)
            if session is None:
                session = _WebsiteSession(
                    domain=domain,
                    client=SafeHttpClient(
                        source_key=self.key,
                        allowed_hostnames=(domain,),
                        minimum_interval_seconds=self._minimum_interval_seconds,
                        user_agent=self._user_agent,
                        require_https=False,
                        transport=self._transport,
                        resolver=self._resolver,
                    ),
                )
                self._sessions[domain] = session
            session.active_count += 1
            self._sessions.move_to_end(domain)
            evicted = self._evict_idle_sessions_locked()
        self._close_sessions(evicted)
        return session

    def _release_session(self, session: _WebsiteSession) -> None:
        with self._sessions_lock:
            current = self._sessions.get(session.domain)
            if current is session:
                session.active_count -= 1
                self._sessions.move_to_end(session.domain)
            elif session.active_count > 0:
                session.active_count -= 1
            evicted = self._evict_idle_sessions_locked()
        self._close_sessions(evicted)

    def _evict_idle_sessions_locked(self) -> tuple[_WebsiteSession, ...]:
        evicted = []
        while len(self._sessions) > self.max_sessions:
            for domain, session in tuple(self._sessions.items()):
                if session.active_count == 0:
                    self._sessions.pop(domain)
                    evicted.append(session)
                    break
            else:
                break
        return tuple(evicted)

    @staticmethod
    def _close_sessions(sessions: tuple[_WebsiteSession, ...]) -> None:
        for session in sessions:
            session.client.close()

    def _request_document(
        self,
        session: _WebsiteSession,
        url: str,
        *,
        depth: int,
        canonical_domain: str = "",
        site_identity: str = "",
    ) -> FetchedDocument:
        response, source_url = self._request_with_redirects(session, url)
        content_type = response.headers.get("content-type", "")
        if self._media_type(content_type) not in HTML_CONTENT_TYPES:
            raise InvalidSourceData(
                f'website returned unexpected content type "{self._media_type(content_type)}"'
            )
        cached = _CachedResponse(
            content=response.content,
            content_type=content_type,
        )
        document = self.document_from_html(
            source_url,
            cached.content,
            canonical_domain=canonical_domain,
            content_type=cached.content_type,
            depth=depth,
            site_identity=site_identity,
        )
        with session.lock:
            cache_key = (document.source_url, document.content_hash)
            session.document_cache[cache_key] = cached
            session.document_cache.move_to_end(cache_key)
            cache_limit = self.max_pages * PENDING_LINK_FACTOR
            while len(session.document_cache) > cache_limit:
                session.document_cache.popitem(last=False)
        return document

    def _request_with_redirects(
        self,
        session: _WebsiteSession,
        url: str,
    ) -> tuple[httpx.Response, str]:
        current_url = self._normalize_url(url)
        seen = {current_url}
        for redirect_count in range(MAX_DOCUMENT_REDIRECTS + 1):
            response = self._get_with_retry(session, current_url)
            if 200 <= response.status_code < 300:
                return response, current_url
            if not 300 <= response.status_code < 400:
                raise InvalidSourceData(
                    f"website returned HTTP {response.status_code}"
                )
            if redirect_count == MAX_DOCUMENT_REDIRECTS:
                raise InvalidSourceData("website exceeded redirect limit")

            location = response.headers.get("location", "").strip()
            try:
                target = self._normalize_url(urljoin(current_url, location))
            except (SourceAccessRestricted, UnicodeError, ValueError) as exc:
                raise InvalidSourceData("website returned an invalid redirect") from exc
            source_scheme = urlsplit(current_url).scheme
            parsed = urlsplit(target)
            if (
                not location
                or parsed.scheme not in {"http", "https"}
                or (source_scheme == "https" and parsed.scheme != "https")
                or registrable_domain(parsed.hostname or "") != session.domain
                or target in seen
            ):
                raise SourceAccessRestricted(
                    "website redirect is outside the allowed secure site boundary"
                )
            seen.add(target)
            current_url = target
        raise InvalidSourceData("website exceeded redirect limit")

    def _get_with_retry(
        self,
        session: _WebsiteSession,
        url: str,
    ) -> httpx.Response:
        for attempt in range(self._request_retries + 1):
            try:
                return session.client.get(url)
            except SourceRateLimited:
                raise
            except RetryableSourceError:
                if attempt == self._request_retries:
                    raise
                delay = self._retry_backoff_seconds * (2 ** attempt)
                if delay:
                    self._sleeper(delay)
        raise AssertionError("website retry loop exited unexpectedly")

    def _document_for_candidate(
        self,
        candidate: DiscoveredCandidate,
        cached: _CachedResponse,
    ) -> FetchedDocument:
        return FetchedDocument(
            source_key=self.key,
            source_url=candidate.source_url,
            observed_at=candidate.observed_at,
            content=cached.content,
            content_type=cached.content_type,
            content_hash=hashlib.sha256(cached.content).hexdigest(),
            metadata=candidate.metadata,
        )

    def _robots_allowed(self, session: _WebsiteSession, url: str) -> bool:
        origin = self._origin(url)
        with session.lock:
            parser = session.robots.get(origin)
            if parser is None:
                parser = Protego.parse(self._fetch_robots_rules(session, origin))
                session.robots[origin] = parser
                while len(session.robots) > self.robots_cache_limit:
                    session.robots.popitem(last=False)
            else:
                session.robots.move_to_end(origin)
        return parser.can_fetch(url, self._user_agent)

    def _fetch_robots_rules(
        self,
        session: _WebsiteSession,
        origin: str,
    ) -> str:
        current_url = origin + "/robots.txt"
        seen = {current_url}
        for redirect_count in range(MAX_ROBOTS_REDIRECTS + 1):
            try:
                response = session.client.get(current_url)
            except InvalidSourceData:
                return ""
            except (RetryableSourceError, SourceAccessRestricted):
                return ROBOTS_DISALLOW_ALL

            if 200 <= response.status_code < 300:
                return response.text
            if not 300 <= response.status_code < 400:
                return ROBOTS_DISALLOW_ALL
            if redirect_count == MAX_ROBOTS_REDIRECTS:
                return ROBOTS_DISALLOW_ALL

            location = response.headers.get("location", "").strip()
            try:
                target = self._normalize_url(urljoin(current_url, location))
            except (SourceAccessRestricted, ValueError):
                return ROBOTS_DISALLOW_ALL
            parsed = urlsplit(target)
            if (
                not location
                or parsed.scheme not in {"http", "https"}
                or (
                    urlsplit(current_url).scheme == "https"
                    and parsed.scheme != "https"
                )
                or registrable_domain(parsed.hostname or "") != session.domain
                or target in seen
            ):
                return ROBOTS_DISALLOW_ALL
            seen.add(target)
            current_url = target
        return ROBOTS_DISALLOW_ALL

    def _canonical_url(
        self,
        document: FetchedDocument,
        allowed_domain: str,
    ) -> str:
        soup = BeautifulSoup(document.content, "html.parser")
        canonical = soup.find(
            "link",
            rel=lambda value: value and "canonical" in value,
        )
        if not isinstance(canonical, Tag) or not canonical.get("href"):
            return ""
        try:
            candidate = self._normalize_url(
                urljoin(document.source_url, str(canonical["href"]))
            )
            parsed = urlsplit(candidate)
        except (SourceAccessRestricted, UnicodeError, ValueError):
            return ""
        if (
            parsed.scheme not in {"http", "https"}
            or (
                urlsplit(document.source_url).scheme == "https"
                and parsed.scheme != "https"
            )
            or registrable_domain(parsed.hostname or "") != allowed_domain
        ):
            return ""
        return candidate

    def _enqueue_links(
        self,
        pending: list[tuple[int, int, int, str]],
        queued: set[str],
        document: FetchedDocument,
        *,
        base_url: str,
        depth: int,
        sequence: count,
        pending_limit: int,
        allowed_domain: str,
    ) -> None:
        soup = BeautifulSoup(document.content, "html.parser")
        link_base_url = base_url
        base = soup.find("base", href=True)
        if isinstance(base, Tag):
            try:
                candidate_base = self._normalize_url(
                    urljoin(base_url, str(base["href"]).strip())
                )
            except (SourceAccessRestricted, ValueError):
                candidate_base = ""
            parsed_base = urlsplit(candidate_base)
            if (
                parsed_base.scheme in {"http", "https"}
                and not (
                    urlsplit(base_url).scheme == "https"
                    and parsed_base.scheme != "https"
                )
                and registrable_domain(parsed_base.hostname or "") == allowed_domain
            ):
                link_base_url = candidate_base
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            if href.casefold().startswith(("mailto:", "tel:", "javascript:")):
                continue
            try:
                url = self._normalize_url(urljoin(link_base_url, href))
                parsed = urlsplit(url)
            except (SourceAccessRestricted, UnicodeError, ValueError):
                continue
            if (
                parsed.scheme not in {"http", "https"}
                or (
                    urlsplit(link_base_url).scheme == "https"
                    and parsed.scheme != "https"
                )
                or registrable_domain(parsed.hostname or "") != allowed_domain
                or self._has_non_html_extension(parsed.path)
                or url in queued
            ):
                continue
            queued.add(url)
            priority = self._link_priority(anchor.get_text(" ", strip=True), url)
            heapq.heappush(
                pending,
                (priority, next(sequence), depth, url),
            )
            if len(pending) > pending_limit:
                dropped = max(pending)
                pending.remove(dropped)
                heapq.heapify(pending)
                queued.remove(dropped[3])

    def _contact_blocks(
        self,
        soup: BeautifulSoup,
        *,
        allow_page_fallback: bool = False,
    ) -> tuple[Tag, ...]:
        blocks = []
        for tag in soup.find_all(
            ("address", "article", "div", "li", "main", "p", "section", "tr")
        ):
            if not isinstance(tag, Tag):
                continue
            text = tag.get_text(" ", strip=True)
            classes = " ".join(str(item) for item in tag.get("class", ()))
            has_contact_value = bool(
                EMAIL_FINDER.search(text)
                or PHONE_FINDER.search(text)
                or tag.find("a", href=re.compile(r"^(?:mailto|tel):", re.I))
            )
            explicit = bool(EXPLICIT_CONTACT_CLASS.search(classes))
            if has_contact_value and (
                explicit or self._has_business_context(text) or allow_page_fallback
            ):
                blocks.append(tag)
        for anchor in soup.find_all("a", href=re.compile(r"^(?:mailto|tel):", re.I)):
            container = anchor.find_parent(
                lambda tag: isinstance(tag, Tag)
                and bool(
                    EXPLICIT_CONTACT_CLASS.search(
                        " ".join(str(item) for item in tag.get("class", ()))
                    )
                )
            )
            if container is not None:
                blocks.append(container)
        unique_blocks = tuple(dict.fromkeys(blocks))
        return tuple(
            block
            for block in unique_blocks
            if not self._should_prune_contact_parent(
                block,
                unique_blocks,
            )
        )

    def _extract_record(
        self,
        block: Tag,
        document: FetchedDocument,
        *,
        page_purpose: tuple[str, str] | None = None,
    ) -> dict[str, Any] | None:
        text = " ".join(block.stripped_strings)
        canonical_domain = str(document.metadata.get("canonical_domain", ""))
        site_identity = str(document.metadata.get("site_identity", ""))
        if not text or self._has_external_service_ownership(
            block,
            site_identity,
        ):
            return None
        public_purpose, contact_type = self._public_purpose(text)
        if not public_purpose and page_purpose:
            public_purpose, contact_type = page_purpose
        if not public_purpose:
            return None

        emails = [
            str(anchor["href"])[7:].split("?", 1)[0]
            for anchor in block.find_all("a", href=re.compile(r"^mailto:", re.I))
        ]
        emails.extend(EMAIL_FINDER.findall(text))
        phones = [
            str(anchor["href"])[4:].split("?", 1)[0]
            for anchor in block.find_all("a", href=re.compile(r"^tel:", re.I))
        ]
        phones.extend(match.group(0) for match in PHONE_FINDER.finditer(text))

        email_result = validate_email(emails[0], canonical_domain) if emails else None
        phone_result = validate_cn_phone(phones[0]) if phones else None
        position_match = POSITION_PATTERN.search(text)
        position = position_match.group(1) if position_match else ""
        name = self._name_before_position(text, position_match)
        if not any((name, email_result, phone_result)):
            return None

        statuses = [
            result.status
            for result in (email_result, phone_result)
            if result is not None
        ]
        status = (
            "invalid"
            if statuses and all(item == "invalid" for item in statuses)
            else (
                "unverified"
                if any(item != "verified" for item in statuses) or not statuses
                else "verified"
            )
        )
        evidence = re.sub(r"\s+", " ", text).strip()[:500]
        return {
            "name": name,
            "position": position,
            "phone": phone_result.normalized_value if phone_result else "",
            "email": email_result.normalized_value if email_result else "",
            "type": contact_type,
            "public_purpose": public_purpose,
            "verification_status": status,
            "confidence": {"verified": 0.9, "unverified": 0.6, "invalid": 0.2}[status],
            "source_url": document.source_url,
            "evidence_snippet": evidence,
            "validation": {
                "email": email_result.status if email_result else "",
                "phone": phone_result.status if phone_result else "",
            },
        }

    @staticmethod
    def _name_before_position(text: str, position_match: re.Match | None) -> str:
        if position_match is None:
            return ""
        prefix = text[: position_match.start()].strip()
        chinese_names = re.findall(
            r"(?<![\u4e00-\u9fff])[\u4e00-\u9fff]{2,4}(?![\u4e00-\u9fff])", prefix
        )
        if chinese_names:
            return chinese_names[-1]
        english_names = re.findall(
            r"\b[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+){0,2}\b",
            prefix,
        )
        return english_names[-1] if english_names else ""

    @staticmethod
    def _public_purpose(text: str) -> tuple[str, str]:
        folded = text.casefold()
        if any(marker in folded for marker in ("招聘", "人才", "简历", "人力资源")):
            return "公开招聘联系", "recruitment"
        if any(marker in folded for marker in ("采购", "供应商")):
            return "公开采购联系", "procurement"
        if any(marker in folded for marker in ("新闻", "媒体", "品牌")):
            return "公开媒体与品牌联系", "business"
        if any(marker in folded for marker in ("销售", "商务", "合作", "咨询")):
            return "公开商务合作联系", "sales"
        if any(marker in folded for marker in ("管理", "董事长", "总经理")):
            return "公开企业管理联系", "management"
        if any(marker in folded for marker in ("联系人", "公司联系", "企业联系")):
            return "公开业务联系", "business"
        return "", "other"

    @classmethod
    def _has_business_context(cls, text: str) -> bool:
        if any(marker in text for marker in EXTERNAL_OWNERSHIP_MARKERS):
            return False
        purpose, _ = cls._public_purpose(text)
        return bool(purpose)

    @staticmethod
    def _contact_page_purpose(
        soup: BeautifulSoup,
        source_url: str,
    ) -> tuple[str, str] | None:
        path = urlsplit(source_url).path
        headings = " ".join(
            tag.get_text(" ", strip=True) for tag in soup.find_all(("title", "h1"))
        ).casefold()
        if CONTACT_PAGE_PATH_PATTERN.search(path) or any(
            marker in headings for marker in CONTACT_PAGE_HEADING_MARKERS
        ):
            return "公开业务联系", "business"
        return None

    @staticmethod
    def _has_external_service_ownership(
        block: Tag,
        site_identity: str,
    ) -> bool:
        text = block.get_text(" ", strip=True)
        if any(marker in text for marker in EXTERNAL_OWNERSHIP_MARKERS):
            return True
        normalized_site_identity = WebsiteConnector._normalize_site_identity(
            site_identity
        )
        for (
            entity_identity,
            locally_owned,
        ) in WebsiteConnector._service_entity_ownerships(block):
            if not locally_owned and (
                not normalized_site_identity
                or entity_identity not in normalized_site_identity
            ):
                return True
        return False

    @staticmethod
    def _service_entity_ownerships(
        block: Tag,
    ) -> tuple[tuple[str, bool], ...]:
        contexts = []
        seen_contexts = set()
        for node in block.find_all(string=True):
            if not EXTERNAL_SERVICE_ENTITY_PATTERN.search(str(node).strip()):
                continue
            context = node.parent
            while (
                isinstance(context, Tag)
                and context is not block
                and context.name not in OWNERSHIP_CONTEXT_TAGS
            ):
                context = context.parent
            if not isinstance(context, Tag) or id(context) in seen_contexts:
                continue
            seen_contexts.add(id(context))
            contexts.append(context)

        entities = []
        for context in contexts:
            context_text = context.get_text(" ", strip=True)
            for match in EXTERNAL_SERVICE_ENTITY_PATTERN.finditer(context_text):
                ownership_matches = tuple(
                    COMPANY_OWNERSHIP_PATTERN.finditer(
                        context_text,
                        0,
                        match.start(),
                    )
                )
                locally_owned = bool(
                    COMPANY_OWNERSHIP_PATTERN.search(match.group("entity"))
                )
                if ownership_matches and not locally_owned:
                    bridge = re.sub(
                        r"[^A-Za-z0-9\u4e00-\u9fff]",
                        "",
                        context_text[ownership_matches[-1].end() : match.start()],
                    )
                    locally_owned = bridge in OWNERSHIP_ENTITY_BRIDGES
                entities.append(
                    (
                        WebsiteConnector._normalize_site_identity(
                            match.group("entity")
                        ),
                        locally_owned,
                    )
                )
        return tuple(entities)

    @classmethod
    def _site_identity_from_html(cls, content: bytes) -> str:
        soup = BeautifulSoup(content, "html.parser")
        candidates = []
        if soup.title:
            candidates.append(soup.title.get_text(" ", strip=True))
        candidates.extend(tag.get_text(" ", strip=True) for tag in soup.find_all("h1"))
        for candidate in candidates:
            for part in re.split(r"\s*[-_|｜]\s*", candidate):
                normalized = cls._normalize_site_identity(part)
                if normalized:
                    return normalized
        return ""

    @classmethod
    def _enterprise_labeled_pairs(cls, soup: BeautifulSoup) -> tuple[tuple[str, str], ...]:
        pairs = []
        for label in soup.find_all("dt"):
            value = label.find_next_sibling("dd")
            if value is not None:
                pairs.append((
                    label.get_text(" ", strip=True),
                    value.get_text(" ", strip=True),
                ))
        for row in soup.find_all("tr"):
            cells = row.find_all(("th", "td"), recursive=False)
            for index in range(0, len(cells) - 1, 2):
                pairs.append((
                    cells[index].get_text(" ", strip=True),
                    cells[index + 1].get_text(" ", strip=True),
                ))
        for node in soup.select("[data-field]"):
            pairs.append((
                str(node.get("data-field", "")).strip(),
                node.get_text(" ", strip=True),
            ))
        return tuple((label, value) for label, value in pairs if label and value)

    @classmethod
    def _enterprise_labeled_values(cls, soup: BeautifulSoup) -> dict[str, str]:
        values = {}
        for label, value in cls._enterprise_labeled_pairs(soup):
            values.setdefault(cls._normalize_enterprise_label(label), value)
        return values

    @classmethod
    def _enterprise_extra_fields(cls, soup: BeautifulSoup) -> dict[str, str]:
        known_labels = {
            cls._normalize_enterprise_label(field_name)
            for field_name in ENTERPRISE_PROFILE_LABELS
        }
        for aliases in ENTERPRISE_PROFILE_LABELS.values():
            known_labels.update(cls._normalize_enterprise_label(alias) for alias in aliases)
        extra = {}
        for label, value in cls._enterprise_labeled_pairs(soup):
            if cls._normalize_enterprise_label(label) not in known_labels:
                extra.setdefault(label, value)
        return extra

    @staticmethod
    def _normalize_enterprise_label(value: str) -> str:
        return re.sub(r"[\s:：/（）()]", "", value or "").casefold()

    @classmethod
    def _first_enterprise_value(
        cls,
        values: Mapping[str, str],
        aliases: tuple[str, ...],
    ) -> str:
        for alias in aliases:
            value = values.get(cls._normalize_enterprise_label(alias), "").strip()
            if value:
                return value
        return ""

    @staticmethod
    def _normalize_site_identity(value: str) -> str:
        normalized = re.sub(
            r"[^A-Za-z0-9\u4e00-\u9fff]",
            "",
            (value or "").casefold(),
        )
        for label in IDENTITY_PAGE_LABELS:
            normalized = normalized.replace(
                re.sub(r"\s+", "", label.casefold()),
                "",
            )
        return COMPANY_SUFFIX_PATTERN.sub("", normalized)

    @staticmethod
    def _is_hidden_element(tag: Tag) -> bool:
        if tag.has_attr("hidden"):
            return True
        if str(tag.get("aria-hidden", "")).strip().casefold() == "true":
            return True
        declarations = {}
        for declaration in str(tag.get("style", "")).split(";"):
            name, separator, value = declaration.partition(":")
            if separator:
                declarations[name.strip().casefold()] = (
                    value.replace("!important", "").strip().casefold()
                )
        return declarations.get("display") == "none" or declarations.get(
            "visibility"
        ) in {"hidden", "collapse"}

    @staticmethod
    def _is_semantic_contact_block(tag: Tag) -> bool:
        classes = " ".join(str(item) for item in tag.get("class", ()))
        return bool(
            EXPLICIT_CONTACT_CLASS.search(classes)
            or POSITION_PATTERN.search(tag.get_text(" ", strip=True))
        )

    @classmethod
    def _should_prune_contact_parent(
        cls,
        block: Tag,
        blocks: tuple[Tag, ...],
    ) -> bool:
        semantic_descendants = tuple(
            descendant
            for descendant in blocks
            if descendant is not block
            and block in descendant.parents
            and cls._is_semantic_contact_block(descendant)
        )
        independent_descendants = tuple(
            descendant
            for descendant in semantic_descendants
            if not any(
                ancestor is not descendant and ancestor in descendant.parents
                for ancestor in semantic_descendants
            )
        )
        if len(independent_descendants) > 1:
            return True
        parent_channels = cls._contact_channel_values(block)
        return any(
            parent_channels <= cls._contact_channel_values(descendant)
            for descendant in semantic_descendants
        )

    @staticmethod
    def _contact_channel_values(tag: Tag) -> set[str]:
        text = tag.get_text(" ", strip=True)
        values = {"email:" + email.casefold() for email in EMAIL_FINDER.findall(text)}
        values.update(
            "email:" + str(anchor["href"])[7:].split("?", 1)[0].strip().casefold()
            for anchor in tag.find_all("a", href=re.compile(r"^mailto:", re.I))
        )
        values.update(
            "phone:" + re.sub(r"\D", "", match.group(0))
            for match in PHONE_FINDER.finditer(text)
        )
        values.update(
            "phone:"
            + re.sub(
                r"\D",
                "",
                str(anchor["href"])[4:].split("?", 1)[0],
            )
            for anchor in tag.find_all("a", href=re.compile(r"^tel:", re.I))
        )
        return values

    @staticmethod
    def _deduplicate_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result = []
        for record in records:
            duplicate = next(
                (
                    existing
                    for existing in result
                    if WebsiteConnector._record_keys(existing)
                    & WebsiteConnector._record_keys(record)
                    and WebsiteConnector._names_are_compatible(
                        existing,
                        record,
                    )
                ),
                None,
            )
            if duplicate is None:
                duplicate = next(
                    (
                        existing
                        for existing in result
                        if WebsiteConnector._can_merge_anonymous_channels(
                            existing,
                            record,
                        )
                    ),
                    None,
                )
            if duplicate is None:
                result.append(record)
                continue
            for field in ("name", "position", "phone", "email"):
                if not duplicate[field] and record[field]:
                    duplicate[field] = record[field]
            duplicate["validation"].update(
                {key: value for key, value in record["validation"].items() if value}
            )
            statuses = tuple(duplicate["validation"].values())
            status = (
                "invalid"
                if statuses and all(item == "invalid" for item in statuses)
                else (
                    "unverified"
                    if any(item != "verified" for item in statuses) or not statuses
                    else "verified"
                )
            )
            duplicate["verification_status"] = status
            duplicate["confidence"] = {
                "verified": 0.9,
                "unverified": 0.6,
                "invalid": 0.2,
            }[status]
            if record["evidence_snippet"] not in duplicate["evidence_snippet"]:
                duplicate["evidence_snippet"] = (
                    f'{duplicate["evidence_snippet"]} | '
                    f'{record["evidence_snippet"]}'
                )[:500]
        return result

    @staticmethod
    def _can_merge_anonymous_channels(
        first: Mapping[str, Any],
        second: Mapping[str, Any],
    ) -> bool:
        if any(
            str(record.get(field, "")).strip()
            for record in (first, second)
            for field in ("name", "position")
        ):
            return False
        return bool(
            first["source_url"] == second["source_url"]
            and first["public_purpose"] == second["public_purpose"]
            and (
                bool(first["phone"])
                and not first["email"]
                and bool(second["email"])
                and not second["phone"]
                or bool(first["email"])
                and not first["phone"]
                and bool(second["phone"])
                and not second["email"]
            )
        )

    @staticmethod
    def _deduplicate_candidates(
        candidates: list[FieldCandidate],
    ) -> tuple[FieldCandidate, ...]:
        result = []
        keys = []
        for candidate in candidates:
            candidate_keys = WebsiteConnector._value_keys(candidate.value)
            duplicate_index = next(
                (
                    index
                    for index, existing in enumerate(keys)
                    if candidate_keys & existing
                    and WebsiteConnector._names_are_compatible(
                        result[index].value,
                        candidate.value,
                    )
                ),
                None,
            )
            if duplicate_index is None:
                result.append(candidate)
                keys.append(candidate_keys)
                continue
            current = result[duplicate_index]
            if WebsiteConnector._contact_richness(candidate.value) > (
                WebsiteConnector._contact_richness(current.value)
            ):
                result[duplicate_index] = candidate
                keys[duplicate_index] = candidate_keys
        return tuple(result)

    @staticmethod
    def _contact_richness(value: Mapping[str, Any]) -> int:
        return sum(
            bool(str(value.get(field, "")).strip())
            for field in ("name", "position", "phone", "email")
        )

    @staticmethod
    def _names_are_compatible(
        first: Mapping[str, Any],
        second: Mapping[str, Any],
    ) -> bool:
        first_name = str(first.get("name", "")).strip().casefold()
        second_name = str(second.get("name", "")).strip().casefold()
        return not first_name or not second_name or first_name == second_name

    @staticmethod
    def _record_keys(record: Mapping[str, Any]) -> set[str]:
        return WebsiteConnector._value_keys(record)

    @staticmethod
    def _value_keys(value: Mapping[str, Any]) -> set[str]:
        keys = set()
        email = str(value.get("email", "")).casefold()
        phone = re.sub(r"\D", "", str(value.get("phone", "")))
        if phone.startswith("86") and len(phone) == 13:
            phone = phone[2:]
        if email:
            keys.add("email:" + email)
        if phone:
            keys.add("phone:" + phone)
        name = str(value.get("name", "")).strip().casefold()
        position = str(value.get("position", "")).strip().casefold()
        if name:
            keys.add(f"person:{name}:{position}")
        return keys

    @staticmethod
    def _start_url(spec: Mapping[str, Any]) -> str:
        for field in ("website_url", "homepage_url", "website", "url"):
            value = spec.get(field)
            if isinstance(value, str) and value.strip():
                raw_url = value.strip()
                if raw_url.startswith("//"):
                    raw_url = f"https:{raw_url}"
                elif not urlsplit(raw_url).scheme:
                    raw_url = f"https://{raw_url}"
                normalized = WebsiteConnector._normalize_url(raw_url)
                if urlsplit(normalized).scheme not in {"http", "https"}:
                    raise SourceAccessRestricted("website URL must use HTTP or HTTPS")
                return normalized
        raise InvalidSourceData("website URL is required")

    @staticmethod
    def _normalize_url(url: str) -> str:
        parsed = urlsplit(url.strip())
        if parsed.scheme.casefold() not in {"http", "https"}:
            raise SourceAccessRestricted("website URL must use HTTP or HTTPS")
        if parsed.username is not None or parsed.password is not None:
            raise SourceAccessRestricted("credentials in website URLs are forbidden")
        hostname = (parsed.hostname or "").casefold().encode("idna").decode("ascii")
        if not hostname:
            raise SourceAccessRestricted("website hostname is required")
        port = f":{parsed.port}" if parsed.port else ""
        path = parsed.path or "/"
        return urlunsplit(
            (parsed.scheme.casefold(), hostname + port, path, parsed.query, "")
        )

    @staticmethod
    def _origin(url: str) -> str:
        parsed = urlsplit(url)
        return urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))

    @staticmethod
    def _media_type(content_type: str) -> str:
        return content_type.casefold().split(";", 1)[0].strip()

    @staticmethod
    def _has_non_html_extension(path: str) -> bool:
        folded = path.casefold()
        return any(folded.endswith(extension) for extension in NON_HTML_EXTENSIONS)

    @staticmethod
    def _link_priority(text: str, url: str) -> int:
        haystack = f"{text} {urlsplit(url).path}".casefold()
        for index, hints in enumerate(LINK_HINTS):
            if any(hint in haystack for hint in hints):
                return index
        return len(LINK_HINTS)


__all__ = ("WebsiteConnector",)
