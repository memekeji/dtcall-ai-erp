import json
import re
from copy import deepcopy

from django.core.exceptions import ValidationError


class AcquisitionSpecParser:
    VERSION = 1
    MAX_EMPLOYEE_MIN = 10_000_000
    MAX_WITHIN_YEARS = 100
    MAX_LIST_ITEMS = 20
    MAX_INDUSTRY_TERM_LENGTH = 100

    REGION_ALIASES = {
        "北京市": "北京",
        "北京": "北京",
        "上海市": "上海",
        "上海": "上海",
        "天津市": "天津",
        "天津": "天津",
        "重庆市": "重庆",
        "重庆": "重庆",
        "河北省": "河北",
        "河北": "河北",
        "山西省": "山西",
        "山西": "山西",
        "辽宁省": "辽宁",
        "辽宁": "辽宁",
        "吉林省": "吉林",
        "吉林": "吉林",
        "黑龙江省": "黑龙江",
        "黑龙江": "黑龙江",
        "江苏省": "江苏",
        "江苏": "江苏",
        "浙江省": "浙江",
        "浙江": "浙江",
        "安徽省": "安徽",
        "安徽": "安徽",
        "福建省": "福建",
        "福建": "福建",
        "江西省": "江西",
        "江西": "江西",
        "山东省": "山东",
        "山东": "山东",
        "河南省": "河南",
        "河南": "河南",
        "湖北省": "湖北",
        "湖北": "湖北",
        "湖南省": "湖南",
        "湖南": "湖南",
        "广东省": "广东",
        "广东": "广东",
        "海南省": "海南",
        "海南": "海南",
        "四川省": "四川",
        "四川": "四川",
        "贵州省": "贵州",
        "贵州": "贵州",
        "云南省": "云南",
        "云南": "云南",
        "陕西省": "陕西",
        "陕西": "陕西",
        "甘肃省": "甘肃",
        "甘肃": "甘肃",
        "青海省": "青海",
        "青海": "青海",
        "台湾省": "台湾",
        "台湾": "台湾",
        "内蒙古自治区": "内蒙古",
        "内蒙古": "内蒙古",
        "广西壮族自治区": "广西",
        "广西": "广西",
        "西藏自治区": "西藏",
        "西藏": "西藏",
        "宁夏回族自治区": "宁夏",
        "宁夏": "宁夏",
        "新疆维吾尔自治区": "新疆",
        "新疆": "新疆",
        "香港特别行政区": "香港",
        "香港": "香港",
        "澳门特别行政区": "澳门",
        "澳门": "澳门",
        "广州市": "广州",
        "广州": "广州",
        "深圳市": "深圳",
        "深圳": "深圳",
        "苏州市": "苏州",
        "苏州": "苏州",
        "杭州市": "杭州",
        "杭州": "杭州",
        "南京市": "南京",
        "南京": "南京",
        "宁波市": "宁波",
        "宁波": "宁波",
        "无锡市": "无锡",
        "无锡": "无锡",
        "佛山市": "佛山",
        "佛山": "佛山",
        "东莞市": "东莞",
        "东莞": "东莞",
        "成都市": "成都",
        "成都": "成都",
        "武汉市": "武汉",
        "武汉": "武汉",
        "西安市": "西安",
        "西安": "西安",
        "青岛市": "青岛",
        "青岛": "青岛",
        "济南市": "济南",
        "济南": "济南",
        "郑州市": "郑州",
        "郑州": "郑州",
        "长沙市": "长沙",
        "长沙": "长沙",
        "合肥市": "合肥",
        "合肥": "合肥",
        "厦门市": "厦门",
        "厦门": "厦门",
        "福州市": "福州",
        "福州": "福州",
        "泉州市": "泉州",
        "泉州": "泉州",
        "温州市": "温州",
        "温州": "温州",
        "嘉兴市": "嘉兴",
        "嘉兴": "嘉兴",
        "绍兴市": "绍兴",
        "绍兴": "绍兴",
        "金华市": "金华",
        "金华": "金华",
        "南通市": "南通",
        "南通": "南通",
        "常州市": "常州",
        "常州": "常州",
    }

    INDUSTRY_TERMS = (
        "工业自动化设备",
        "自动化设备",
        "工业自动化",
        "工业机器人",
        "智能制造",
        "机械设备",
        "机器人",
        "电子设备",
        "医疗器械",
        "新能源设备",
        "环保设备",
        "物流设备",
        "汽车零部件",
        "半导体设备",
        "软件服务",
        "信息技术",
    )

    SIGNAL_ALIASES = (
        ("tender", ("招投标", "招标", "投标", "中标")),
        ("recruitment", ("招聘", "招工")),
        ("icp", ("ICP备案", "ICP", "网站备案", "备案信息")),
        ("website", ("官方网站", "官网", "企业网站", "网站")),
        ("contact", ("联系人", "联系方式", "联系电话", "邮箱", "手机", "微信")),
    )
    SIGNAL_TYPES = frozenset(signal_type for signal_type, _ in SIGNAL_ALIASES)
    CONTACT_CHANNEL_ALIASES = (
        ("phone", ("联系电话", "电话", "手机")),
        ("email", ("邮箱", "邮件", "电子邮件")),
        ("wechat", ("微信",)),
        ("website", ("官网", "网站")),
    )
    CONTACT_CHANNELS = frozenset(
        channel for channel, _ in CONTACT_CHANNEL_ALIASES
    )

    EMPLOYEE_PATTERNS = (
        re.compile(r"(?:员工|职工|人员|参保人数|企业规模)\s*([0-9]+)\s*(?:人|名)?\s*(?:及以上|以上|起|或以上|\+)", re.I),
        re.compile(r"(?:员工|职工|人员|参保人数|企业规模)\s*(?:不少于|至少|不低于|大于等于)\s*([0-9]+)\s*(?:人|名)?", re.I),
        re.compile(r"(?:不少于|至少|不低于|大于等于)\s*([0-9]+)\s*(?:人|名)\s*(?:员工|职工|人员)?", re.I),
        re.compile(r"([0-9]+)\s*(?:人|名)\s*(?:及以上|以上|起|或以上|\+)", re.I),
    )
    RECENT_YEARS_PATTERN = re.compile(
        r"(?:近|最近)\s*([一二两三四五六七八九十0-9]+)\s*年"
    )
    CLAUSE_SEPARATOR_PATTERN = re.compile(r"[，,。；;、\r\n]+")
    DIRECT_NEGATION_PREFIXES = (
        "不需要",
        "不要求",
        "无需",
        "不要",
        "不含",
        "排除",
        "没有",
        "无",
    )
    NEGATION_BRIDGE_WORDS = (
        "有",
        "提供",
        "包含",
        "具备",
        "任何",
        "相关",
    )
    MAX_NEGATION_BRIDGE_WORDS = 2
    EMPLOYEE_LABEL_PATTERN = r"(?:员工|职工|人员|参保人数|企业规模)"
    REGION_FALSE_POSITIVE_SUFFIXES = (
        "大道",
        "公路",
        "街道",
        "路",
        "街",
        "道",
        "巷",
        "弄",
    )
    REGION_COMPOUND_ROAD_PATTERN = re.compile(
        r"^[\u4e00-\u9fff]{0,4}(?:大道|公路|街道|路|街|道|巷|弄)(?:企业|公司|$)"
    )
    SENSITIVE_TEXT_MARKERS = (
        "api_key",
        "api-key",
        "apikey",
        "sk-",
        "token",
        "secret",
        "password",
        "authorization",
        "access_key",
        "access-key",
        "client_secret",
        "client-secret",
        "credential",
        "bearer ",
    )
    CREDENTIAL_ASSIGNMENT_PATTERN = re.compile(
        r"(?:^|[\s;&?])(?:key|client[_-]?id|private[_-]?key)\s*[:=]",
        re.I,
    )
    CHINESE_DIGITS = {
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }

    def __init__(self, ai_enricher=None):
        self.ai_enricher = ai_enricher

    def parse(self, target):
        if not isinstance(target, str) or not target.strip():
            raise ValidationError("目标客户描述不能为空。")

        normalized_target = target.strip()
        spec = self._validate_spec(self._parse_rules(normalized_target))
        if self.ai_enricher is None:
            return spec

        try:
            raw_result = self.ai_enricher(normalized_target, deepcopy(spec))
            ai_values = self._validate_ai_result(raw_result)
            if ai_values:
                self._merge_ai_values(spec, ai_values)
                spec["ai_enriched"] = True
        except Exception:
            return spec
        return self._validate_spec(spec)

    def _parse_rules(self, target):
        signals = []
        signal_types = set()
        contact_channels = []
        clauses = [
            clause.strip()
            for clause in self.CLAUSE_SEPARATOR_PATTERN.split(target)
            if clause.strip()
        ]
        for clause in clauses:
            for signal_type, aliases in self.SIGNAL_ALIASES:
                for start, _ in self._find_positive_alias_spans(
                    clause,
                    aliases,
                ):
                    signal = {"type": signal_type}
                    recent_years = self._extract_recent_years_before(
                        clause,
                        start,
                    )
                    if recent_years is not None:
                        signal["within_years"] = recent_years
                    signals.append(signal)
                    signal_types.add(signal_type)
                    if signal_type == "contact":
                        for channel, channel_aliases in self.CONTACT_CHANNEL_ALIASES:
                            if (
                                channel not in contact_channels
                                and self._contains_positive_alias(
                                    clause, channel_aliases
                                )
                            ):
                                contact_channels.append(channel)

        return {
            "version": self.VERSION,
            "regions": self._extract_regions(target),
            "industry_terms": [
                term for term in self.INDUSTRY_TERMS if term in target
            ],
            "employee_min": self._extract_employee_min(target),
            "signals": signals,
            "contact_requirement": {
                "required": "contact" in signal_types,
                "channels": contact_channels,
            },
            "ai_enriched": False,
        }

    def _extract_regions(self, target):
        candidates = []
        for alias, canonical in self.REGION_ALIASES.items():
            for match in re.finditer(re.escape(alias), target):
                candidates.append(
                    (match.start(), match.end(), canonical)
                )

        matches = []
        consumed_spans = []
        for start, end, canonical in sorted(
            candidates,
            key=lambda item: (item[0], -(item[1] - item[0])),
        ):
            if any(
                consumed_start <= start and end <= consumed_end
                for consumed_start, consumed_end in consumed_spans
            ):
                continue
            consumed_spans.append((start, end))
            suffix = target[end:]
            if (
                suffix.startswith(self.REGION_FALSE_POSITIVE_SUFFIXES)
                or self.REGION_COMPOUND_ROAD_PATTERN.match(suffix)
            ):
                continue
            matches.append((start, canonical))

        regions = []
        for _, canonical in sorted(matches):
            if canonical not in regions:
                regions.append(canonical)
        return regions

    def _extract_employee_min(self, target):
        matches = []
        for pattern in self.EMPLOYEE_PATTERNS:
            for match in pattern.finditer(target):
                if self._is_employee_candidate_negated(
                    target,
                    match.start(),
                ):
                    continue
                value = match.group(1)
                employee_min = self._safe_bounded_int(
                    value,
                    self.MAX_EMPLOYEE_MIN,
                )
                if employee_min is not None:
                    matches.append(employee_min)
        return max(matches) if matches else None

    def _is_employee_candidate_negated(self, target, candidate_start):
        clause_prefix = self.CLAUSE_SEPARATOR_PATTERN.split(
            target[:candidate_start]
        )[-1]
        pattern = self._negation_prefix_pattern(
            optional_suffix=self.EMPLOYEE_LABEL_PATTERN,
        )
        return pattern.search(clause_prefix) is not None

    def _extract_recent_years(self, target):
        match = self.RECENT_YEARS_PATTERN.search(target)
        if match is None:
            return None
        value = match.group(1)
        if value.isdigit():
            years = self._safe_bounded_int(value, self.MAX_WITHIN_YEARS)
        else:
            years = self._parse_chinese_number(value)
        return self._validate_bounded_int(years, self.MAX_WITHIN_YEARS)

    def _extract_recent_years_before(self, clause, signal_start):
        years = None
        for match in self.RECENT_YEARS_PATTERN.finditer(clause):
            if match.end() > signal_start:
                break
            value = match.group(1)
            if value.isdigit():
                candidate = self._safe_bounded_int(
                    value,
                    self.MAX_WITHIN_YEARS,
                )
            else:
                candidate = self._validate_bounded_int(
                    self._parse_chinese_number(value),
                    self.MAX_WITHIN_YEARS,
                )
            if candidate is not None:
                years = candidate
        return years

    @classmethod
    def _safe_bounded_int(cls, value, maximum):
        if not isinstance(value, str) or not value.isascii() or not value.isdigit():
            return None
        if len(value) > len(str(maximum)):
            return None
        return cls._validate_bounded_int(int(value), maximum)

    @staticmethod
    def _validate_bounded_int(value, maximum):
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or not 0 < value <= maximum
        ):
            return None
        return value

    def _contains_positive_alias(self, clause, aliases):
        return bool(self._find_positive_alias_spans(clause, aliases))

    def _find_positive_alias_spans(self, clause, aliases):
        lowered_clause = clause.lower()
        negated_spans = []
        for prefix in self.DIRECT_NEGATION_PREFIXES:
            for alias in aliases:
                pattern = self._negation_prefix_pattern(
                    prefix=prefix,
                    capture_suffix=re.escape(alias),
                )
                negated_spans.extend(
                    match.span(1) for match in pattern.finditer(clause)
                )

        candidates = []
        for alias in aliases:
            lowered_alias = alias.lower()
            start = 0
            while True:
                index = lowered_clause.find(lowered_alias, start)
                if index < 0:
                    break
                span = (index, index + len(alias))
                if not any(
                    negated_start <= span[0] and span[1] <= negated_end
                    for negated_start, negated_end in negated_spans
                ):
                    candidates.append(span)
                start = index + len(lowered_alias)

        spans = []
        for span in sorted(
            candidates,
            key=lambda item: (item[0], -(item[1] - item[0])),
        ):
            if not any(
                existing[0] <= span[0] and span[1] <= existing[1]
                for existing in spans
            ):
                spans.append(span)
        return spans

    def _negation_prefix_pattern(
        self,
        prefix=None,
        capture_suffix=None,
        optional_suffix=None,
    ):
        prefixes = (prefix,) if prefix else self.DIRECT_NEGATION_PREFIXES
        prefix_pattern = "(?:" + "|".join(
            re.escape(item) for item in prefixes
        ) + ")"
        bridge_pattern = "(?:(?:" + "|".join(
            re.escape(item) for item in self.NEGATION_BRIDGE_WORDS
        ) + r")\s*){0," + str(self.MAX_NEGATION_BRIDGE_WORDS) + "}"
        if capture_suffix is not None:
            suffix_pattern = "(" + capture_suffix + ")"
            ending_pattern = ""
        else:
            suffix_pattern = "(?:" + optional_suffix + ")?" if optional_suffix else ""
            ending_pattern = r"\s*$"
        return re.compile(
            prefix_pattern + r"\s*" + bridge_pattern + suffix_pattern + ending_pattern,
            re.I,
        )

    def _parse_chinese_number(self, value):
        if value in self.CHINESE_DIGITS:
            return self.CHINESE_DIGITS[value]
        if "十" not in value:
            return None
        tens, ones = value.split("十", 1)
        tens_value = self.CHINESE_DIGITS.get(tens, 1) if tens else 1
        ones_value = self.CHINESE_DIGITS.get(ones, 0) if ones else 0
        return tens_value * 10 + ones_value

    def _validate_ai_result(self, raw_result):
        payload = self._decode_ai_result(raw_result)
        validated = {}

        regions = self._validate_regions(payload.get("regions"))
        if regions:
            validated["regions"] = regions

        industry_terms = self._validate_industry_terms(
            payload.get("industry_terms")
        )
        if industry_terms:
            validated["industry_terms"] = industry_terms

        employee_min = self._validate_bounded_int(
            payload.get("employee_min"),
            self.MAX_EMPLOYEE_MIN,
        )
        if employee_min is not None:
            validated["employee_min"] = employee_min

        signals = self._validate_signals(payload.get("signals"))
        if signals:
            validated["signals"] = signals

        contact_requirement = self._validate_contact_requirement(
            payload.get("contact_requirement")
        )
        if contact_requirement:
            validated["contact_requirement"] = contact_requirement

        return validated

    def _decode_ai_result(self, raw_result):
        if isinstance(raw_result, dict) and "content" in raw_result:
            raw_result = raw_result["content"]
        if isinstance(raw_result, bytes):
            raw_result = raw_result.decode("utf-8")
        if isinstance(raw_result, str):
            raw_result = json.loads(raw_result)
        if not isinstance(raw_result, dict):
            raise ValueError("AI enrichment must be a JSON object")
        return raw_result

    def _validate_spec(self, value):
        if not isinstance(value, dict):
            value = {}

        signals = self._validate_signals(value.get("signals"))
        contact = self._validate_contact_requirement(
            value.get("contact_requirement")
        )
        channels = contact.get("channels", [])
        requires_contact = (
            contact.get("required") is True
            or bool(channels)
            or any(signal["type"] == "contact" for signal in signals)
        )
        return {
            "version": self.VERSION,
            "regions": self._validate_regions(value.get("regions")),
            "industry_terms": self._validate_industry_terms(
                value.get("industry_terms")
            ),
            "employee_min": self._validate_bounded_int(
                value.get("employee_min"),
                self.MAX_EMPLOYEE_MIN,
            ),
            "signals": signals,
            "contact_requirement": {
                "required": requires_contact,
                "channels": channels,
            },
            "ai_enriched": value.get("ai_enriched") is True,
        }

    def _validate_regions(self, value):
        regions = self._validate_string_list(value, max_length=32)
        canonical_regions = []
        for region in regions:
            canonical = self.REGION_ALIASES.get(region)
            if canonical and canonical not in canonical_regions:
                canonical_regions.append(canonical)
        return canonical_regions

    def _validate_industry_terms(self, value):
        if not isinstance(value, list):
            return []
        terms = []
        for item in value:
            if len(terms) >= self.MAX_LIST_ITEMS:
                break
            if not isinstance(item, str):
                continue
            item = item.strip()
            if (
                not item
                or len(item) > self.MAX_INDUSTRY_TERM_LENGTH
                or item in terms
                or not self._is_safe_industry_term(item)
            ):
                continue
            terms.append(item)
        return terms

    def _is_safe_industry_term(self, value):
        lowered = value.casefold()
        return (
            not any(
                marker in lowered for marker in self.SENSITIVE_TEXT_MARKERS
            )
            and self.CREDENTIAL_ASSIGNMENT_PATTERN.search(value) is None
        )

    def _validate_string_list(self, value, max_length):
        if not isinstance(value, list):
            return []
        validated = []
        for item in value:
            if len(validated) >= self.MAX_LIST_ITEMS:
                break
            if not isinstance(item, str):
                continue
            item = item.strip()
            if not item or len(item) > max_length or item in validated:
                continue
            validated.append(item)
        return validated

    def _validate_signals(self, value):
        if not isinstance(value, list):
            return []
        signals = []
        signals_by_type = {}
        for item in value:
            if len(signals) >= self.MAX_LIST_ITEMS:
                break
            if not isinstance(item, dict) or item.get("type") not in self.SIGNAL_TYPES:
                continue
            signal = {"type": item["type"]}
            within_years = item.get("within_years")
            if "within_years" in item:
                if (
                    not isinstance(within_years, int)
                    or isinstance(within_years, bool)
                    or not 0 < within_years <= self.MAX_WITHIN_YEARS
                ):
                    continue
                signal["within_years"] = within_years
            existing = signals_by_type.get(signal["type"])
            if existing is None:
                signals.append(signal)
                signals_by_type[signal["type"]] = signal
                continue
            if "within_years" in signal and (
                "within_years" not in existing
                or signal["within_years"] < existing["within_years"]
            ):
                existing["within_years"] = signal["within_years"]
        return signals

    def _validate_contact_requirement(self, value):
        if not isinstance(value, dict):
            return {}
        validated = {}
        if isinstance(value.get("required"), bool):
            validated["required"] = value["required"]
        if isinstance(value.get("channels"), list):
            channels = []
            for channel in value["channels"]:
                if len(channels) >= self.MAX_LIST_ITEMS:
                    break
                if (
                    isinstance(channel, str)
                    and channel in self.CONTACT_CHANNELS
                    and channel not in channels
                ):
                    channels.append(channel)
            validated["channels"] = channels
        return validated

    @staticmethod
    def _merge_unique(existing, additions):
        for value in additions:
            if value not in existing:
                existing.append(value)

    def _merge_ai_values(self, spec, ai_values):
        self._merge_unique(spec["regions"], ai_values.get("regions", []))
        self._merge_unique(
            spec["industry_terms"], ai_values.get("industry_terms", [])
        )
        if spec["employee_min"] is None and "employee_min" in ai_values:
            spec["employee_min"] = ai_values["employee_min"]
        signals_by_type = {
            signal["type"]: signal for signal in spec["signals"]
        }
        for signal in ai_values.get("signals", []):
            existing = signals_by_type.get(signal["type"])
            if existing is None:
                spec["signals"].append(signal)
                signals_by_type[signal["type"]] = signal
            elif (
                "within_years" not in existing
                and "within_years" in signal
            ):
                existing["within_years"] = signal["within_years"]

        contact = ai_values.get("contact_requirement", {})
        if contact.get("required") is True:
            spec["contact_requirement"]["required"] = True
        self._merge_unique(
            spec["contact_requirement"]["channels"],
            contact.get("channels", []),
        )
