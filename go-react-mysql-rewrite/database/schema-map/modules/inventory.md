# inventory Schema Map

## Django Sources

- `Warehouse`: `apps/inventory/models.py:3`
- `WarehouseLocation`: `apps/inventory/models.py:69`
- `InventoryCategory`: `apps/inventory/models.py:128`
- `InventoryItem`: `apps/inventory/models.py:176`
- `Inventory`: `apps/inventory/models.py:285`
- `StockTransaction`: `apps/inventory/models.py:366`
- `StockIn`: `apps/inventory/models.py:467`
- `StockInItem`: `apps/inventory/models.py:557`
- `StockOut`: `apps/inventory/models.py:604`
- `StockOutItem`: `apps/inventory/models.py:694`
- `StockTransfer`: `apps/inventory/models.py:738`
- `StockTransferItem`: `apps/inventory/models.py:814`
- `StockCheck`: `apps/inventory/models.py:868`
- `StockCheckItem`: `apps/inventory/models.py:939`
- `PurchaseOrder`: `apps/inventory/models.py:1013`
- `PurchaseOrderItem`: `apps/inventory/models.py:1113`
- `PurchasePriceHistory`: `apps/inventory/models.py:1172`
- `SalesOrder`: `apps/inventory/models.py:1212`
- `SalesOrderItem`: `apps/inventory/models.py:1328`
- `InventoryAlert`: `apps/inventory/models.py:1397`
- `InventoryReport`: `apps/inventory/models.py:1463`

## MySQL Target Tables

- [ ] Define table names and primary keys.
- [ ] Preserve legacy IDs where rows already exist.
- [ ] Convert fields using `00-global-mapping-rules.md`.
- [ ] Add indexes and constraints after import order is verified.

## Data Import Order

- [ ] List prerequisite modules.
- [ ] List source tables.
- [ ] List target tables.
- [ ] Document row count parity checks.

## Verification Evidence

- [ ] Schema migration applied to empty MySQL.
- [ ] Data import completed.
- [ ] Row counts match source.
- [ ] API regression passed.
- [ ] React page parity passed.
- [ ] Permission parity passed.
