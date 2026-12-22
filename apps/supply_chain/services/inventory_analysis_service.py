from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Sum

from apps.inventory.access import inventory_scope, warehouse_scope
from apps.inventory.models import Inventory, InventoryItem, StockTransaction


def _to_decimal(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _inventory_totals(user):
    return {row['item_id']: row for row in inventory_scope(
        user, Inventory.objects.all()).values('item_id').annotate(
        total_quantity=Sum('quantity'), total_available=Sum('available_quantity'),
    )}


def build_inventory_analysis_rows(user):
    rows = []
    visible_inventory = inventory_scope(user, Inventory.objects.all())
    totals = _inventory_totals(user)
    for item in InventoryItem.objects.filter(
            pk__in=visible_inventory.values('item_id')).order_by('code'):
        inventory_total = totals.get(item.pk, {})
        available_quantity = _to_decimal(inventory_total.get('total_available'))
        total_quantity = _to_decimal(inventory_total.get('total_quantity'))
        safety_stock = _to_decimal(item.safety_stock)
        reorder_point = _to_decimal(item.reorder_point)

        if available_quantity <= safety_stock and safety_stock > 0:
            risk_level = 'high'
            status = '低于安全库存'
        elif reorder_point and available_quantity <= reorder_point:
            risk_level = 'medium'
            status = '接近再订货点'
        else:
            risk_level = 'low'
            status = '库存正常'

        rows.append({
            'item': item,
            'total_quantity': total_quantity,
            'available_quantity': available_quantity,
            'safety_stock': safety_stock,
            'reorder_point': reorder_point,
            'risk_level': risk_level,
            'status': status,
            'coverage_gap': (safety_stock - available_quantity) if safety_stock > available_quantity else Decimal('0.00'),
        })
    return rows


def build_inventory_analysis_summary(user):
    rows = build_inventory_analysis_rows(user)
    return {
        'risk_rows': rows,
        'high_risk_count': sum(1 for row in rows if row['risk_level'] == 'high'),
        'medium_risk_count': sum(1 for row in rows if row['risk_level'] == 'medium'),
        'total_items': len(rows),
    }


def build_inventory_deep_analysis(user):
    """Deep inventory analysis: turnover rate, dead stock, ABC classification."""
    from django.utils import timezone
    import datetime

    rows = []
    visible_inventory = inventory_scope(user, Inventory.objects.all())
    items = InventoryItem.objects.filter(
        pk__in=visible_inventory.values('item_id')).order_by("-standard_cost")
    total_value = Decimal("0")
    totals = _inventory_totals(user)

    for item in items:
        inv = totals.get(item.pk, {})
        total_qty = _to_decimal(inv.get('total_quantity'))
        avail_qty = _to_decimal(inv.get('total_available'))
        standard_cost = _to_decimal(getattr(item, "standard_cost", 0) or 0)
        item_value = avail_qty * standard_cost
        total_value += item_value

        rows.append({
            "item": item,
            "total_qty": total_qty,
            "avail_qty": avail_qty,
            "standard_cost": standard_cost,
            "item_value": item_value,
        })

    rows.sort(key=lambda r: r["item_value"], reverse=True)
    cumulative = Decimal("0")
    abc_rows = []
    for r in rows:
        cumulative += r["item_value"]
        prior_pct = (cumulative - r['item_value']) / total_value * 100 if total_value else 100
        pct = float(cumulative / total_value * 100) if total_value else 0
        if prior_pct < 70:
            abc = "A"
        elif prior_pct < 90:
            abc = "B"
        else:
            abc = "C"
        r["abc_class"] = abc
        r["cumulative_pct"] = round(pct, 1)
        abc_rows.append(r)

    ninety_days_ago = timezone.now() - datetime.timedelta(days=90)
    moved_items = set(
        StockTransaction.objects.filter(
            create_time__gte=ninety_days_ago,
            warehouse_id__in=warehouse_scope(user).values('pk'),
        ).values_list("item__code", flat=True)
    )
    for r in abc_rows:
        code = getattr(r["item"], "code", "")
        r["is_dead_stock"] = code not in moved_items and r["avail_qty"] > 0

    dead_stock_count = sum(1 for r in abc_rows if r.get("is_dead_stock"))
    dead_stock_value = sum(r["item_value"] for r in abc_rows if r.get("is_dead_stock"))

    safety_breach = sum(1 for r in abc_rows if 0 < r['item'].safety_stock and r['avail_qty'] <= r['item'].safety_stock)

    return {
        "value_rows": abc_rows,
        "total_value": str(total_value),
        "dead_stock_count": dead_stock_count,
        "dead_stock_value": str(dead_stock_value),
        "safety_breach_count": safety_breach,
        "class_a_count": sum(1 for r in abc_rows if r["abc_class"] == "A"),
        "class_b_count": sum(1 for r in abc_rows if r["abc_class"] == "B"),
        "class_c_count": sum(1 for r in abc_rows if r["abc_class"] == "C"),
    }

