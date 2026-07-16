import json
import re
from copy import deepcopy

from django.core.exceptions import ValidationError


class AcquisitionSpecParser:
    VERSION = 1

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
        ("recruitment", ("招聘", "招工", "岗位")),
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
        re.compile(r"(?:员工|职工|人员|参保人数|企业规模)\s*(\d+)\s*(?:人|名)?\s*(?:及以上|以上|起|或以上|\+)", re.I),
        re.compile(r"(?:员工|职工|人员|参保人数|企业规模)\s*(?:不少于|至少|不低于|大于等于)\s*(\d+)\s*(?:人|名)?", re.I),
        re.compile(r"(?:不少于|至少|不低于|大于等于)\s*(\d+)\s*(?:人|名)\s*(?:员工|职工|人员)?", re.I),
        re.compile(r"(\d+)\s*(?:人|名)\s*(?:及以上|以上|起|或以上|\+)", re.I),
    )
    RECENT_YEARS_PATTERN = re.compile(
        r"(?:近|最近)\s*([一二两三四五六七八九十\d]+)\s*年"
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
        spec = self._parse_rules(normalized_target)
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
        return spec

    def _parse_rules(self, target):
        recent_years = self._extract_recent_years(target)
        signals = []
        for signal_type, aliases in self.SIGNAL_ALIASES:
            if any(alias.lower() in target.lower() for alias in aliases):
                signal = {"type": signal_type}
                if recent_years is not None:
                    signal["within_years"] = recent_years
                signals.append(signal)

        contact_channels = [
            channel
            for channel, aliases in self.CONTACT_CHANNEL_ALIASES
            if any(alias in target for alias in aliases)
        ]
        requires_contact = any(
            signal["type"] == "contact" for signal in signals
        )

        return {
            "version": self.VERSION,
            "regions": self._extract_regions(target),
            "industry_terms": [
                term for term in self.INDUSTRY_TERMS if term in target
            ],
            "employee_min": self._extract_employee_min(target),
            "signals": signals,
            "contact_requirement": {
                "required": requires_contact,
                "channels": contact_channels,
            },
            "ai_enriched": False,
        }

    def _extract_regions(self, target):
        matches = []
        for alias, canonical in self.REGION_ALIASES.items():
            start = target.find(alias)
            if start >= 0:
                matches.append((start, -len(alias), canonical))

        regions = []
        for _, _, canonical in sorted(matches):
            if canonical not in regions:
                regions.append(canonical)
        return regions

    def _extract_employee_min(self, target):
        matches = []
        for pattern in self.EMPLOYEE_PATTERNS:
            matches.extend(int(value) for value in pattern.findall(target))
        return max(matches) if matches else None

    def _extract_recent_years(self, target):
        match = self.RECENT_YEARS_PATTERN.search(target)
        if match is None:
            return None
        value = match.group(1)
        if value.isdigit():
            years = int(value)
        else:
            years = self._parse_chinese_number(value)
        return years if years and years > 0 else None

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

        industry_terms = self._validate_string_list(
            payload.get("industry_terms"),
            max_length=100,
        )
        if industry_terms:
            validated["industry_terms"] = industry_terms

        employee_min = payload.get("employee_min")
        if (
            isinstance(employee_min, int)
            and not isinstance(employee_min, bool)
            and 0 < employee_min <= 10_000_000
        ):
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

    def _validate_regions(self, value):
        regions = self._validate_string_list(value, max_length=32)
        canonical_regions = []
        for region in regions:
            canonical = self.REGION_ALIASES.get(region)
            if canonical and canonical not in canonical_regions:
                canonical_regions.append(canonical)
        return canonical_regions

    @staticmethod
    def _validate_string_list(value, max_length):
        if not isinstance(value, list):
            return []
        validated = []
        for item in value:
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
        for item in value:
            if not isinstance(item, dict) or item.get("type") not in self.SIGNAL_TYPES:
                continue
            signal = {"type": item["type"]}
            within_years = item.get("within_years")
            if "within_years" in item:
                if (
                    not isinstance(within_years, int)
                    or isinstance(within_years, bool)
                    or not 0 < within_years <= 100
                ):
                    continue
                signal["within_years"] = within_years
            if signal not in signals:
                signals.append(signal)
        return signals

    def _validate_contact_requirement(self, value):
        if not isinstance(value, dict):
            return {}
        validated = {}
        if isinstance(value.get("required"), bool):
            validated["required"] = value["required"]
        if isinstance(value.get("channels"), list):
            channels = [
                channel
                for channel in value["channels"]
                if isinstance(channel, str)
                and channel in self.CONTACT_CHANNELS
            ]
            validated["channels"] = list(dict.fromkeys(channels))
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
        self._merge_unique(spec["signals"], ai_values.get("signals", []))

        contact = ai_values.get("contact_requirement", {})
        if contact.get("required") is True:
            spec["contact_requirement"]["required"] = True
        self._merge_unique(
            spec["contact_requirement"]["channels"],
            contact.get("channels", []),
        )
