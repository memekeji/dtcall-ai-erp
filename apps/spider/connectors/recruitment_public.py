from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from bs4 import Tag

from .base import DiscoveredCandidate, FetchedDocument, FieldCandidate
from .registry_public import (
    EMAIL_PATTERN,
    PHONE_PATTERN,
    PublicSourceConnector,
    register_public_connector,
)


class RecruitmentPublicConnector(PublicSourceConnector):
    key = "recruitment-public"
    allowed_hostnames = ("job.mohrss.gov.cn",)
    minimum_interval_seconds = 10.0
    refresh_interval_seconds = 86400
    source_terms_url = "https://job.mohrss.gov.cn/"
    source_terms_note = (
        "Only configured public job notices may be accessed under the source "
        "terms; disabled or restricted access does not imply nationwide "
        "coverage."
    )
    capability_fields = (
        "recruitment_record",
        "title",
        "salary",
        "education",
        "experience",
        "location",
        "public_contact",
        "contact_name",
        "contact_phone",
        "contact_email",
    )

    def extract(self, document: FetchedDocument) -> tuple[FieldCandidate, ...]:
        soup = self._soup(document)
        candidates = []
        for record in self._records(soup):
            public_contact = {
                "name": record["contact_name"],
                "phone": record["contact_phone"],
                "email": record["contact_email"],
            }
            contact_value = public_contact
            if not any(public_contact.values()):
                contact_value = {}
            candidates.extend(
                self._field_candidates(
                    document,
                    {
                        "recruitment_record": record,
                        "title": record["title"],
                        "salary": record["salary"],
                        "education": record["education"],
                        "experience": record["experience"],
                        "location": record["location"],
                        "public_contact": contact_value,
                        "contact_name": record["contact_name"],
                        "contact_phone": record["contact_phone"],
                        "contact_email": record["contact_email"],
                    },
                    evidence_snippet=record["evidence_snippet"],
                )
            )
        return tuple(candidates)

    def discover_from_document(
        self,
        document: FetchedDocument,
    ) -> tuple[DiscoveredCandidate, ...]:
        soup = self._soup(document)
        candidates = []
        seen = set()
        for record in self._records(soup):
            enterprise_name = str(record["enterprise_name"]).strip()
            if not enterprise_name or enterprise_name in seen:
                continue
            seen.add(enterprise_name)
            candidates.append(
                self.candidate_from_url(
                    document.source_url,
                    source_record_key=enterprise_name,
                    observed_at=document.observed_at,
                    metadata={
                        "enterprise_name": enterprise_name,
                        "business_signal": True,
                        "signal_type": "recruitment",
                        "job_title": record["title"],
                    },
                )
            )
        return tuple(candidates)

    def _records(self, soup) -> tuple[Mapping[str, Any], ...]:
        blocks = soup.select(".job-record, [data-record-type='recruitment']")
        if not blocks:
            blocks = [soup]
        return tuple(self._record(block) for block in blocks)

    def _record(self, block: Tag) -> Mapping[str, Any]:
        labeled = self._labeled_values(block)
        contact_text = self._first(labeled, "公开联系人", "招聘联系人", "联系人")
        contact = self._contact(contact_text)
        title = self._first(labeled, "招聘岗位", "岗位", "职位名称")
        if not title:
            heading = block.find(("h1", "h2", "h3"))
            title = heading.get_text(" ", strip=True) if heading else ""
        enterprise_name = self._first(labeled, "企业名称", "招聘单位", "用人单位")
        if not enterprise_name:
            selector = ".enterprise-name, [data-field='enterprise_name']"
            node = block.select_one(selector)
            enterprise_name = node.get_text(" ", strip=True) if node else ""
        return {
            "enterprise_name": enterprise_name,
            "title": title,
            "salary": self._first(labeled, "薪资", "薪酬", "薪资待遇"),
            "education": self._first(labeled, "学历", "学历要求"),
            "experience": self._first(labeled, "经验", "工作经验"),
            "location": self._first(labeled, "地区", "工作地点", "所在地"),
            "contact_name": contact["name"],
            "contact_phone": contact["phone"],
            "contact_email": contact["email"],
            "evidence_snippet": block.get_text(" ", strip=True),
        }

    @staticmethod
    def _contact(value: str) -> dict[str, str]:
        phone = PHONE_PATTERN.search(value)
        email = EMAIL_PATTERN.search(value)
        prefix = re.split(r"[,，;；]", value, maxsplit=1)[0].strip()
        name = re.sub(r"^(?:公开|招聘)?联系人\s*[:：]?\s*", "", prefix).strip()
        return {
            "name": name,
            "phone": phone.group().strip() if phone else "",
            "email": email.group().strip() if email else "",
        }


register_public_connector(RecruitmentPublicConnector())
