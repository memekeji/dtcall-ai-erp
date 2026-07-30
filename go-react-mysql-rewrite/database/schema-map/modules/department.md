# department Schema Map

## Django Sources

- `Department`: `apps/department/models.py:2`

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
