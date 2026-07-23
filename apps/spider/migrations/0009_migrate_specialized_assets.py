from django.db import migrations


def _record_base(source):
    return {
        "profile_id": source.profile_id,
        "source_document_id": source.source_document_id,
        "source_record_key": source.source_record_key,
        "source_url": source.source_url,
        "observed_at": source.observed_at,
    }


def _create_once(model, source, identity, defaults):
    lookup = {
        "profile_id": source.profile_id,
        "source_url": source.source_url,
        **identity,
    }
    model.objects.get_or_create(**lookup, defaults={**_record_base(source), **defaults})


def migrate_specialized_assets(apps, schema_editor):
    ip_asset = apps.get_model("spider", "EnterpriseIPAsset")
    digital_product = apps.get_model("spider", "EnterpriseDigitalProduct")
    software_copyright = apps.get_model("spider", "EnterpriseSoftwareCopyright")
    patent = apps.get_model("spider", "EnterprisePatent")
    trademark = apps.get_model("spider", "EnterpriseTrademark")
    app_listing = apps.get_model("spider", "EnterpriseAppStoreListing")

    for source in ip_asset.objects.all().iterator():
        asset_type = str(source.asset_type or "").casefold()
        base = {
            "name": source.name,
            "status": source.status,
            "extra_fields": {"原始资产类型": source.asset_type},
        }
        if "软著" in asset_type or "软件著作权" in asset_type:
            _create_once(
                software_copyright,
                source,
                {"registration_number": source.registration_number, "name": source.name},
                base,
            )
        elif "专利" in asset_type:
            _create_once(
                patent,
                source,
                {"application_number": source.registration_number, "name": source.name},
                {
                    "name": source.name,
                    "legal_status": source.status,
                    "extra_fields": {"原始资产类型": source.asset_type},
                },
            )
        elif "商标" in asset_type:
            _create_once(
                trademark,
                source,
                {"registration_number": source.registration_number, "name": source.name},
                {
                    "name": source.name,
                    "status": source.status,
                    "extra_fields": {"原始资产类型": source.asset_type},
                },
            )

    for source in digital_product.objects.all().iterator():
        product_type = str(source.product_type or "").casefold()
        if "小程序" in product_type or not any(
            token in product_type for token in ("app", "应用", "android", "ios")
        ):
            continue
        _create_once(
            app_listing,
            source,
            {
                "marketplace": "",
                "package_id": source.public_account,
                "name": source.name,
            },
            {
                "name": source.name,
                "package_id": source.public_account,
                "detail_url": source.public_url,
                "status": source.status,
                "extra_fields": {"原始产品类型": source.product_type},
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("spider", "0008_enterpriseappstorelisting_enterprisepatent_and_more"),
    ]

    operations = [
        migrations.RunPython(
            migrate_specialized_assets,
            migrations.RunPython.noop,
        ),
    ]
