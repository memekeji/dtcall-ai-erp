import re

from django.db import migrations


INDUSTRY_KEYWORDS = (
    (1, ("互联网", "软件", "信息技术", "数据服务", "云计算", "人工智能", "网络科技")),
    (2, ("金融", "银行", "证券", "保险", "基金", "投资管理")),
    (3, ("制造", "生产", "工业", "装备", "电子制造", "机械")),
    (4, ("零售", "商贸", "销售", "电商", "电子商务")),
    (5, ("医疗", "医药", "生物科技", "健康")),
    (6, ("教育", "培训", "学校")),
    (7, ("房地产", "物业", "置业")),
    (8, ("物流", "运输", "供应链", "仓储")),
    (9, ("餐饮", "食品服务")),
    (10, ("旅游", "旅行", "酒店")),
    (11, ("能源", "电力", "新能源", "石油", "煤炭")),
    (12, ("农业", "林业", "畜牧", "渔业")),
    (13, ("媒体", "传媒", "出版", "广告")),
    (14, ("娱乐", "文化", "影视", "游戏")),
    (15, ("体育", "健身")),
    (16, ("汽车", "车辆")),
    (17, ("建筑", "工程", "施工", "装饰")),
    (18, ("法律", "律师")),
    (19, ("咨询", "企业管理")),
    (20, ("服务业", "商务服务", "居民服务")),
)
MUNICIPALITIES = ("北京市", "上海市", "天津市", "重庆市")


def infer_region(address):
    address = re.sub(r"\s+", "", str(address or ""))
    if not address:
        return "", "", ""

    province_match = re.match(
        r"^(北京市|上海市|天津市|重庆市|香港特别行政区|澳门特别行政区|"
        r".{2,8}?省|.{2,10}?自治区)",
        address,
    )
    province = province_match.group(1) if province_match else ""
    remainder = address[len(province):] if province else address
    if province in MUNICIPALITIES:
        city = province
    else:
        city_match = re.match(r"^(.{2,10}?(?:市|自治州|地区|盟))", remainder)
        city = city_match.group(1) if city_match else ""
        if city:
            remainder = remainder[len(city):]
    district_match = re.match(r"^(.{2,10}?(?:新区|区|县|旗|县级市))", remainder)
    district = district_match.group(1) if district_match else ""
    return province, city, district


def infer_industry_id(industry_name, business_scope):
    text = f"{industry_name or ''} {business_scope or ''}"
    for industry_id, keywords in INDUSTRY_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return industry_id
    return 0


def backfill_public_profile_customers(apps, schema_editor):
    enterprise_profile = apps.get_model("spider", "EnterpriseProfile")
    customer_model = apps.get_model("customer", "Customer")
    profiles = enterprise_profile.objects.filter(customer__isnull=False).iterator(
        chunk_size=500
    )
    for profile in profiles:
        customer = customer_model.objects.get(pk=profile.customer_id)
        address = profile.operating_address or profile.registered_address or ""
        province, city, district = infer_region(address)
        candidates = {
            "address": address[:255],
            "province": province,
            "city": city,
            "district": district,
            "industry_id": infer_industry_id(
                profile.industry_name,
                profile.business_scope,
            ),
            "tax_address": (profile.registered_address or "")[:255],
            "tax_num": (profile.unified_credit_code or "")[:50],
            "content": profile.registration_status or "",
            "market": profile.business_scope or "",
        }
        updates = {
            field_name: value
            for field_name, value in candidates.items()
            if value and not getattr(customer, field_name)
        }
        lines = str(customer.remark or "").lstrip().splitlines()
        if lines and lines[0].strip().startswith("来源任务:"):
            updates["remark"] = ""
        if updates:
            customer_model.objects.filter(pk=customer.pk).update(**updates)


class Migration(migrations.Migration):
    dependencies = [
        ("customer", "0009_contact_public_purpose_and_more"),
        ("spider", "0006_enterprisepublicrecord"),
    ]

    operations = [
        migrations.RunPython(
            backfill_public_profile_customers,
            migrations.RunPython.noop,
        ),
    ]
