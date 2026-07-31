# contract Schema Map

## Django Sources

- `ContractCategory`: `apps/contract/models.py:10`
- `ProductCategory`: `apps/contract/models.py:65`
- `ServiceCategory`: `apps/contract/models.py:90`
- `Service`: `apps/contract/models.py:115`
- `Supplier`: `apps/contract/models.py:148`
- `PurchaseCategory`: `apps/contract/models.py:178`
- `PurchaseItem`: `apps/contract/models.py:203`
- `ContractCate`: `apps/contract/models.py:239`
- `Contract`: `apps/contract/models.py:259`
- `Product`: `apps/contract/models.py:370`
- `ProductCate`: `apps/contract/models.py:405`
- `Services`: `apps/contract/models.py:428`
- `Purchase`: `apps/contract/models.py:457`
- `ContractAIReview`: `apps/contract/models.py:568`
- `ContractDiffRecord`: `apps/contract/models.py:613`
- `ContractLegalConsultRecord`: `apps/contract/models.py:645`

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
