from __future__ import annotations

from .base import FetchedDocument, FieldCandidate
from .registry_public import PublicSourceConnector, register_public_connector


class IcpPublicConnector(PublicSourceConnector):
    key = "icp-public"
    allowed_hostnames = ("beian.miit.gov.cn",)
    minimum_interval_seconds = 10.0
    refresh_interval_seconds = 30 * 86400
    source_terms_url = "https://beian.miit.gov.cn/"
    source_terms_note = (
        "Only configured public filing pages may be accessed under the source "
        "terms; disabled or restricted access does not imply nationwide "
        "coverage."
    )
    capability_fields = (
        "enterprise_name",
        "icp_subject",
        "icp_domain",
        "icp_number",
        "domain",
        "filing_domain",
        "filing_number",
    )

    def extract(self, document: FetchedDocument) -> tuple[FieldCandidate, ...]:
        soup = self._soup(document)
        labeled = self._labeled_values(soup)
        subject = self._first(
            labeled,
            "主办单位名称",
            "备案主体",
            "单位名称",
            "企业名称",
        )
        domain = self._first(labeled, "网站域名", "域名", "主域名")
        filing_number = self._first(labeled, "备案号", "ICP备案号")
        values = {
            "enterprise_name": subject,
            "icp_subject": subject,
            "icp_domain": domain,
            "icp_number": filing_number,
            "domain": domain,
            "filing_domain": domain,
            "filing_number": filing_number,
        }
        return self._field_candidates(
            document,
            values,
            evidence_snippet=soup.get_text(" ", strip=True),
        )


ICPPublicConnector = IcpPublicConnector
register_public_connector(IcpPublicConnector())
