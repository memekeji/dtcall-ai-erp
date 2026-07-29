import json
import re
from datetime import date, datetime
from decimal import Decimal

from apps.ai.models import AIModelConfig
from apps.ai.utils.ai_client import AIClient, AIClientError
from apps.spider.models import (
    EnterpriseCertificate,
    EnterpriseDigitalProduct,
    EnterpriseFiling,
    EnterpriseFinancing,
    EnterpriseIPAsset,
    EnterpriseJobPosting,
    EnterpriseNews,
    EnterpriseTender,
    FieldEvidence,
)


class AIOutputError(ValueError):
    """模型返回了无法安全使用的结构化结果。"""


class MarketingAIService:
    """营销领域 AI 门面，所有模型结果都必须经过证据和策略校验。"""

    MAX_TEXT_LENGTH = 2000
    MAX_BODY_LENGTH = 12000
    MAX_ITEMS = 20
    ALLOWED_PLACEHOLDERS = frozenset(
        {
            "customer_name",
            "contact_name",
            "contact_position",
            "unsubscribe_url",
        }
    )
    REPLY_CLASSES = frozenset(
        {
            "unknown",
            "positive",
            "considering",
            "rejected",
            "unsubscribe",
            "irrelevant",
            "needs_human",
        }
    )
    UNSUBSCRIBE_MARKERS = (
        "退订",
        "取消订阅",
        "不要再联系",
        "别再联系",
        "停止联系",
        "unsubscribe",
        "opt out",
        "remove me",
        "stop emailing",
    )
    COMPLAINT_MARKERS = (
        "投诉",
        "举报",
        "骚扰",
        "垃圾邮件",
        "spam",
        "complain",
    )
    REJECTION_MARKERS = ("没兴趣", "不需要", "不用了", "拒绝", "不考虑")

    RECORD_TYPES = (
        (
            EnterpriseTender,
            "tenders",
            "tender",
            (
                "project_name",
                "tender_date",
                "purchaser",
                "winning_bidder",
                "amount",
            ),
        ),
        (
            EnterpriseJobPosting,
            "jobs",
            "job",
            (
                "title",
                "salary",
                "education",
                "experience",
                "location",
                "status",
            ),
        ),
        (
            EnterpriseNews,
            "news",
            "news",
            ("title", "published_at", "sentiment", "risk_tag"),
        ),
        (
            EnterpriseIPAsset,
            "ip_assets",
            "ip_asset",
            ("asset_type", "name", "registration_number", "status"),
        ),
        (
            EnterpriseFiling,
            "filings",
            "filing",
            ("website_name", "domain", "filing_number", "status"),
        ),
        (
            EnterpriseFinancing,
            "financing",
            "financing",
            ("round", "financing_date", "amount", "investor_name"),
        ),
        (
            EnterpriseCertificate,
            "certificates",
            "certificate",
            (
                "name",
                "certificate_number",
                "valid_from",
                "valid_until",
                "status",
            ),
        ),
        (
            EnterpriseDigitalProduct,
            "digital_products",
            "digital_product",
            ("product_type", "name", "public_url", "public_account", "status"),
        ),
    )

    def __init__(self, ai_client=None):
        self.ai_client = ai_client

    def research_enterprise(self, profile):
        dossier = self._build_dossier(profile)
        try:
            payload = self._call_json(
                "enterprise_research",
                dossier,
                "输出企业研究摘要和可验证业务信号。每条 signal 必须引用 dossier 中已有的 evidence_ref。",
            )
            result = self._validate_research(
                payload,
                dossier["allowed_evidence_refs"],
            )
            if result["signals"] or result["summary"]:
                return {
                    **result,
                    "profile_id": profile.pk,
                    "ai_enriched": True,
                    "source_refs": dossier["allowed_evidence_refs"],
                }
        except Exception:
            pass
        return self._fallback_research(profile, dossier)

    def score_lead(self, profile, product_knowledge=None):
        dossier = self._build_dossier(profile)
        knowledge = self._normalize_product_knowledge(product_knowledge)
        allowed_refs = set(dossier["allowed_evidence_refs"]) | {
            item["id"] for item in knowledge
        }
        try:
            payload = self._call_json(
                "lead_scoring",
                {**dossier, "product_knowledge": knowledge},
                "输出 0 到 100 的客户优先级评分、评分理由和推荐下一动作。每条理由必须引用 evidence_ref。",
            )
            result = self._validate_score(payload, allowed_refs)
            if result["reasons"]:
                return {
                    **result,
                    "profile_id": profile.pk,
                    "ai_enriched": True,
                }
        except Exception:
            pass
        return self._fallback_score(profile, dossier)

    def generate_content(
        self,
        profile,
        *,
        channel,
        objective,
        product_knowledge=None,
    ):
        dossier = self._build_dossier(profile)
        knowledge = self._normalize_product_knowledge(product_knowledge)
        support_catalog = self._build_claim_support_catalog(dossier, knowledge)
        try:
            payload = self._call_json(
                "marketing_content",
                {
                    **dossier,
                    "channel": str(channel),
                    "objective": str(objective or "").strip()[:300],
                    "product_knowledge": knowledge,
                },
                "生成可发送的营销内容。只能使用 dossier 或 "
                "product_knowledge 的事实，逐条 claims 引用 evidence_ref；"
                "只能使用允许的模板占位符，不要输出 JSON 以外的内容。",
            )
            result = self._validate_content(payload, support_catalog)
            if result["subject"] or result["body"]:
                return {
                    **result,
                    "profile_id": profile.pk,
                    "channel": str(channel),
                    "ai_enriched": True,
                }
        except Exception:
            pass
        return self._fallback_content(
            profile, channel=channel, objective=objective, knowledge=knowledge
        )

    def classify_reply(self, message):
        text = str(message or "").strip()
        hard_result = self._classify_hard_policy(text)
        if hard_result:
            return hard_result
        try:
            payload = self._call_json(
                "marketing_reply",
                {"message": text[:6000]},
                "将回复分类为 allowed reply_class，并给出 0 到 100 的 intent_score 和下一动作。",
            )
            result = self._validate_reply(payload)
            return {**result, "ai_enriched": True}
        except Exception:
            return {**self._fallback_reply(text), "ai_enriched": False}

    def _build_dossier(self, profile):
        evidence_refs = []
        evidence_catalog = {}
        for evidence in (
            FieldEvidence.objects.filter(profile=profile, is_current=True)
            .select_related("document")
            .order_by("id")[:100]
        ):
            ref = f"field:{evidence.pk}"
            evidence_refs.append(ref)
            evidence_catalog[ref] = {
                "field": evidence.field_name,
                "value": str(evidence.field_value)[:500],
                "source_url": evidence.document.source_url,
            }

        records = {}
        for model, key, reference_prefix, fields in self.RECORD_TYPES:
            items = []
            for record in model.objects.filter(profile=profile).order_by("id")[
                : self.MAX_ITEMS
            ]:
                ref = f"{reference_prefix}:{record.pk}"
                evidence_refs.append(ref)
                item = {"evidence_ref": ref}
                for field in fields:
                    value = getattr(record, field, "")
                    item[field] = self._safe_value(value)
                if record.source_url:
                    item["source_url"] = record.source_url
                items.append(item)
            records[key] = items

        fields = {
            "profile_id": profile.pk,
            "name": profile.name,
            "establishment_date": self._safe_value(profile.establishment_date),
            "registration_status": profile.registration_status,
            "enterprise_type": profile.enterprise_type,
            "registered_capital": profile.registered_capital,
            "operating_address": profile.operating_address,
            "industry_code": profile.industry_code,
            "industry_name": profile.industry_name,
            "company_size": profile.company_size,
            "insured_employee_count": profile.insured_employee_count,
            "taxpayer_qualification": profile.taxpayer_qualification,
            "business_scope": profile.business_scope[:1000],
            "website": profile.website,
            "filing_domain": profile.filing_domain,
            "completeness": float(profile.completeness or 0),
            "confidence": float(profile.confidence or 0),
        }
        return {
            "authorized_fields": fields,
            "records": records,
            "evidence_catalog": evidence_catalog,
            "allowed_evidence_refs": evidence_refs,
        }

    def _call_json(self, scenario, dossier, instruction):
        client = self._get_client()
        if client is None:
            raise AIClientError("未配置可用 AI 模型")
        messages = [
            {
                "role": "system",
                "content": "你是企业营销助手。只能基于给定公开企业档案作答，不能猜测或补全事实。必须返回 JSON 对象。",
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "scenario": scenario,
                        "instruction": instruction,
                        "dossier": dossier,
                    },
                    ensure_ascii=False,
                    default=self._safe_value,
                ),
            },
        ]
        response = client.chat_completion(
            messages,
            temperature=0,
            max_tokens=1800,
        )
        payload = (
            response.get("content")
            if isinstance(response, dict) and "content" in response
            else response
        )
        if isinstance(payload, dict):
            return payload
        if not isinstance(payload, str):
            raise AIOutputError("AI 返回不是 JSON 文本")
        text = payload.strip()
        if text.startswith("```"):
            text = re.sub(
                r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I | re.S
            ).strip()
        try:
            decoded = json.loads(text)
        except (TypeError, ValueError) as exc:
            raise AIOutputError("AI 返回 JSON 无法解析") from exc
        if not isinstance(decoded, dict):
            raise AIOutputError("AI 返回必须是 JSON 对象")
        return decoded

    def _get_client(self):
        if self.ai_client is not None:
            return self.ai_client
        try:
            config = AIModelConfig.get_latest_chat_runtime_config()
            if not config:
                return None
            return AIClient.from_config(config)
        except Exception:
            return None

    def _validate_research(self, payload, allowed_refs):
        summary = self._text(payload.get("summary"), 500)
        signals = []
        for raw in self._list(payload.get("signals"))[: self.MAX_ITEMS]:
            if not isinstance(raw, dict):
                continue
            refs = self._valid_refs(raw.get("evidence_refs"), allowed_refs)
            detail = self._text(raw.get("detail"), 500)
            kind = self._text(raw.get("kind"), 80)
            if refs and detail and kind:
                signals.append(
                    {
                        "kind": kind,
                        "detail": detail,
                        "evidence_refs": refs,
                    }
                )
        return {
            "summary": summary,
            "signals": signals,
            "confidence": self._score_0_1(payload.get("confidence")),
        }

    def _validate_score(self, payload, allowed_refs):
        raw_score = payload.get("score")
        try:
            score = max(0, min(100, int(float(raw_score))))
        except (TypeError, ValueError):
            raise AIOutputError("评分不是数字")
        reasons = []
        for raw in self._list(payload.get("reasons"))[: self.MAX_ITEMS]:
            if not isinstance(raw, dict):
                continue
            reason = self._text(raw.get("reason"), 300)
            refs = self._valid_refs(raw.get("evidence_refs"), allowed_refs)
            if reason and refs:
                reasons.append({"reason": reason, "evidence_refs": refs})
        return {
            "score": score,
            "reasons": reasons,
            "recommended_action": self._text(
                payload.get("recommended_action"),
                300,
            ),
        }

    def _validate_content(self, payload, support_catalog):
        subject = self._clean_placeholders(
            self._text(payload.get("subject"), 255)
        )
        body = self._clean_placeholders(
            self._text(payload.get("body"), self.MAX_BODY_LENGTH)
        )
        claims = []
        removed_claims = []
        for raw in self._list(payload.get("claims"))[: self.MAX_ITEMS]:
            if not isinstance(raw, dict):
                continue
            claim = self._text(raw.get("text"), 500)
            refs = self._valid_refs(
                raw.get("evidence_refs"),
                support_catalog,
            )
            if not claim:
                continue
            if refs and self._claim_is_supported(
                claim,
                refs,
                support_catalog,
            ):
                claims.append({"text": claim, "evidence_refs": refs})
            else:
                removed_claims.append(claim)
                body = body.replace(claim, "")
        return {
            "subject": subject,
            "body": body.strip(),
            "claims": claims,
            "removed_claims": removed_claims,
        }

    def _validate_reply(self, payload):
        reply_class = (
            str(payload.get("reply_class") or "unknown").strip().lower()
        )
        if reply_class not in self.REPLY_CLASSES:
            raise AIOutputError("回复分类不在白名单")
        try:
            intent_score = max(
                0,
                min(100, int(float(payload.get("intent_score", 0)))),
            )
        except (TypeError, ValueError):
            intent_score = 0
        return {
            "reply_class": reply_class,
            "intent_score": intent_score,
            "next_action": self._text(payload.get("next_action"), 300),
            "reason": self._text(payload.get("reason"), 500),
            "suppression_required": False,
        }

    def _classify_hard_policy(self, text):
        lowered = text.casefold()
        if any(
            marker.casefold() in lowered
            for marker in self.UNSUBSCRIBE_MARKERS
        ):
            return {
                "reply_class": "unsubscribe",
                "intent_score": 0,
                "next_action": "立即停止自动触达并记录退订",
                "reason": "命中退订表达",
                "suppression_required": True,
                "suppression_reason": "unsubscribe",
                "ai_enriched": False,
            }
        if any(
            marker.casefold() in lowered
            for marker in self.COMPLAINT_MARKERS
        ):
            return {
                "reply_class": "needs_human",
                "intent_score": 0,
                "next_action": "立即停止自动触达并转人工处理投诉",
                "reason": "命中投诉表达",
                "suppression_required": True,
                "suppression_reason": "complaint",
                "ai_enriched": False,
            }
        if any(marker in text for marker in self.REJECTION_MARKERS):
            return {
                "reply_class": "rejected",
                "intent_score": 0,
                "next_action": "停止当前旅程并等待人工判断",
                "reason": "命中明确拒绝表达",
                "suppression_required": False,
                "ai_enriched": False,
            }
        return None

    def _fallback_research(self, profile, dossier):
        signals = []
        refs = dossier["allowed_evidence_refs"]
        fields = dossier["authorized_fields"]
        field_refs = {
            ref: value
            for ref, value in dossier["evidence_catalog"].items()
        }
        industry_ref = next(
            (
                ref
                for ref, value in field_refs.items()
                if value["field"] == "industry_name"
            ),
            None,
        )
        if fields.get("industry_name") and industry_ref:
            signals.append(
                {
                    "kind": "industry_fit",
                    "detail": f"企业公开行业为{fields['industry_name']}。",
                    "evidence_refs": [industry_ref],
                }
            )
        for item in dossier["records"].get("tenders", [])[:3]:
            signals.append(
                {
                    "kind": "tender_activity",
                    "detail": f"公开记录显示存在项目：{item.get('project_name', '')}。",
                    "evidence_refs": [item["evidence_ref"]],
                }
            )
        if dossier["records"].get("jobs"):
            signals.append(
                {
                    "kind": "recruitment_activity",
                    "detail": "公开招聘记录显示企业仍在补充岗位。",
                    "evidence_refs": [
                        item["evidence_ref"]
                        for item in dossier["records"]["jobs"][:3]
                    ],
                }
            )
        summary = (
            f"{profile.name}公开档案已整理，当前形成{len(signals)}条可验证业务信号。"
        )
        return {
            "profile_id": profile.pk,
            "summary": summary,
            "signals": signals,
            "confidence": round(float(profile.confidence or 0), 4),
            "source_refs": [
                ref
                for ref in refs
                if ref
                in {
                    item
                    for signal in signals
                    for item in signal["evidence_refs"]
                }
            ],
            "ai_enriched": False,
        }

    def _fallback_score(self, profile, dossier):
        score = 10
        reasons = []
        refs = dossier["allowed_evidence_refs"]
        field_ref = next(
            (ref for ref in refs if ref.startswith("field:")),
            None,
        )
        if profile.industry_name and field_ref:
            score += 25
            reasons.append(
                {
                    "reason": "已有公开行业档案，便于判断业务匹配。",
                    "evidence_refs": [field_ref],
                }
            )
        tenders = dossier["records"].get("tenders", [])
        if tenders:
            score += 30
            reasons.append(
                {
                    "reason": "存在公开招投标活动信号。",
                    "evidence_refs": [tenders[0]["evidence_ref"]],
                }
            )
        jobs = dossier["records"].get("jobs", [])
        if jobs:
            score += 15
            reasons.append(
                {
                    "reason": "存在公开招聘需求信号。",
                    "evidence_refs": [jobs[0]["evidence_ref"]],
                }
            )
        if (
            profile.insured_employee_count
            and profile.insured_employee_count >= 50
        ):
            score += 10
        if profile.website or profile.filing_domain:
            score += 5
        if not reasons:
            reasons.append(
                {"reason": "公开证据不足，建议先人工核验。", "evidence_refs": []}
            )
        return {
            "profile_id": profile.pk,
            "score": min(score, 100),
            "reasons": reasons,
            "recommended_action": "优先核验公开业务联系人并准备小范围触达。",
            "ai_enriched": False,
        }

    def _fallback_content(self, profile, *, channel, objective, knowledge):
        fact = (
            knowledge[0]["fact"]
            if knowledge
            else "我们提供面向企业客户的业务协同服务。"
        )
        return {
            "profile_id": profile.pk,
            "channel": str(channel),
            "subject": "{{ customer_name }}业务交流",
            "body": "{{ contact_name }}您好，基于公开信息整理了与贵司相关的交流建议。"
            f"{fact}本次联系希望{str(objective or '了解合作需求')[:100]}。",
            "claims": (
                [{"text": fact, "evidence_refs": [knowledge[0]["id"]]}]
                if knowledge
                else []
            ),
            "removed_claims": [],
            "ai_enriched": False,
        }

    def _build_claim_support_catalog(self, dossier, knowledge):
        catalog = {
            ref: [item.get("value", "")]
            for ref, item in dossier["evidence_catalog"].items()
        }
        for records in dossier["records"].values():
            for item in records:
                ref = item.get("evidence_ref")
                catalog[ref] = [
                    str(value)
                    for key, value in item.items()
                    if key not in {"evidence_ref", "source_url"}
                    and value not in (None, "")
                ]
        for item in knowledge:
            catalog[item["id"]] = [item["fact"]]
        return catalog

    def _claim_is_supported(self, claim, refs, support_catalog):
        normalized_claim = self._normalize_fact(claim)
        if len(normalized_claim) < 4:
            return False
        for ref in refs:
            for fact in support_catalog.get(ref, []):
                normalized_fact = self._normalize_fact(fact)
                if len(normalized_fact) < 4:
                    continue
                if normalized_fact in normalized_claim:
                    return True
        return False

    @staticmethod
    def _normalize_fact(value):
        return re.sub(
            r"[^0-9A-Za-z\u4e00-\u9fff]+",
            "",
            str(value or "").casefold(),
        )

    def _fallback_reply(self, text):
        if not text:
            return {
                "reply_class": "unknown",
                "intent_score": 0,
                "next_action": "等待人工判断",
                "reason": "回复为空",
                "suppression_required": False,
            }
        if any(word in text for word in ("考虑", "了解", "资料", "报价")):
            return {
                "reply_class": "considering",
                "intent_score": 55,
                "next_action": "补充资料并安排人工跟进",
                "reason": "存在潜在兴趣",
                "suppression_required": False,
            }
        return {
            "reply_class": "unknown",
            "intent_score": 0,
            "next_action": "转人工判断",
            "reason": "无法稳定分类",
            "suppression_required": False,
        }

    @staticmethod
    def _safe_value(value):
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        return value

    @staticmethod
    def _text(value, limit):
        if value is None:
            return ""
        return str(value).strip()[:limit]

    @staticmethod
    def _list(value):
        return value if isinstance(value, list) else []

    @staticmethod
    def _valid_refs(value, allowed_refs):
        if not isinstance(value, list):
            return []
        return [
            str(ref).strip()
            for ref in value
            if str(ref).strip() in allowed_refs
        ]

    @staticmethod
    def _score_0_1(value):
        try:
            return round(max(0.0, min(1.0, float(value))), 4)
        except (TypeError, ValueError):
            return 0.0

    def _clean_placeholders(self, text):
        def replace(match):
            name = match.group(1)
            return match.group(0) if name in self.ALLOWED_PLACEHOLDERS else ""

        return re.sub(r"{{\s*([A-Za-z0-9_]+)\s*}}", replace, text)

    @staticmethod
    def _normalize_product_knowledge(items):
        result = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id") or "").strip()
            fact = str(item.get("fact") or "").strip()
            if item_id and fact:
                result.append({"id": item_id[:100], "fact": fact[:1000]})
        return result[:20]


__all__ = ["AIOutputError", "MarketingAIService"]
