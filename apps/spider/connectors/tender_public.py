from __future__ import annotations

import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

from bs4 import Tag

from .base import DiscoveredCandidate, FetchedDocument, FieldCandidate
from .registry_public import (
    PublicSourceConnector,
    parse_public_contact,
    register_public_connector,
)


FOREIGN_CURRENCY_PATTERN = re.compile(
    r"(?:USD|美元|EUR|欧元|HKD|港元|JPY|日元|GBP|英镑)",
    re.IGNORECASE,
)


class TenderPublicConnector(PublicSourceConnector):
    key = "tender-public"
    allowed_hostnames = ("ccgp.gov.cn",)
    minimum_interval_seconds = 10.0
    refresh_interval_seconds = 86400
    source_terms_url = "https://www.ccgp.gov.cn/"
    source_terms_note = (
        "Only configured public notices may be accessed under the source "
        "terms; "
        "disabled or restricted access does not imply nationwide coverage."
    )
    capability_fields = (
        "tender_record",
        "project_name",
        "purchaser",
        "winning_bidder",
        "amount",
        "tender_date",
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
                        "tender_record": record,
                        "project_name": record["project_name"],
                        "purchaser": record["purchaser"],
                        "winning_bidder": record["winning_bidder"],
                        "amount": record["amount"],
                        "tender_date": record["tender_date"],
                        "public_contact": contact_value,
                        "contact_name": record["contact_name"],
                        "contact_phone": record["contact_phone"],
                        "contact_email": record["contact_email"],
                    },
                    evidence_snippet=record["evidence_snippet"],
                    evidence_values={
                        "amount": record["amount_raw"],
                        "tender_date": record["date_raw"],
                    },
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
            for role in ("purchaser", "winning_bidder"):
                enterprise_name = str(record[role]).strip()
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
                            "discovery_role": role,
                            "business_signal": True,
                            "signal_type": "tender",
                            "project_name": record["project_name"],
                            "content_hash": document.content_hash,
                        },
                    )
                )
        return tuple(candidates)

    def _records(self, soup) -> tuple[Mapping[str, Any], ...]:
        blocks = soup.select(".tender-record, [data-record-type='tender']")
        if not blocks:
            blocks = [soup]
        records = []
        for block in blocks:
            record = self._record(block)
            if record["project_name"]:
                records.append(record)
        return tuple(records)

    def _record(self, block: Tag) -> Mapping[str, Any]:
        labeled = self._labeled_values(block)
        contact = parse_public_contact(
            labeled,
            name_labels=("项目联系人", "采购联系人", "联系人"),
        )
        amount_raw = self._first(labeled, "中标金额", "成交金额", "金额")
        normalized_amount = self._normalize_amount(amount_raw)
        date_raw = self._first(labeled, "中标日期", "公告日期", "日期")
        project_name = self._first(labeled, "项目名称", "招标项目")
        if not project_name:
            heading = block.find(("h1", "h2", "h3"))
            project_name = heading.get_text(" ", strip=True) if heading else ""
        return {
            "project_name": project_name,
            "purchaser": self._first(
                labeled,
                "招标/采购单位",
                "招标单位",
                "采购单位",
                "采购人",
            ),
            "winning_bidder": self._first(labeled, "中标单位", "供应商", "成交单位"),
            "amount": normalized_amount,
            "amount_raw": amount_raw,
            "tender_date": self._parse_date(date_raw),
            "date_raw": date_raw,
            "contact_name": contact["name"],
            "contact_phone": contact["phone"],
            "contact_email": contact["email"],
            "evidence_snippet": block.get_text(" ", strip=True),
        }

    @staticmethod
    def _normalize_amount(value: str) -> str:
        if not value or FOREIGN_CURRENCY_PATTERN.search(value):
            return ""
        compact = re.sub(r"\s+", "", value)
        if "亿元" in compact or "亿人民币" in compact:
            multiplier = Decimal("100000000")
        elif "万元" in compact or "万人民币" in compact:
            multiplier = Decimal("10000")
        elif "元" in compact or any(
            marker in compact.casefold()
            for marker in ("人民币", "rmb", "cny", "￥", "¥")
        ):
            multiplier = Decimal("1")
        else:
            return ""
        amount_match = re.search(r"\d[\d,]*(?:\.\d+)?", compact)
        if not amount_match:
            return ""
        try:
            amount = Decimal(amount_match.group().replace(",", ""))
        except InvalidOperation:
            return ""
        return format(amount * multiplier, ".2f")


register_public_connector(TenderPublicConnector())
