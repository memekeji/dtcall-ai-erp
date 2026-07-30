# crm Schema Map

## Django Sources

- `CRMAppendOnlyModel`: `apps/crm/models.py:275`
- `CRMFrozenFieldsModel`: `apps/crm/models.py:290`
- `CRMSoftDeleteModel`: `apps/crm/models.py:311`
- `CRMModelVersion`: `apps/crm/models.py:1865`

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
