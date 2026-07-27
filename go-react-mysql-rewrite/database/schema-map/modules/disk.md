# disk Schema Map

## Django Sources

- `DiskFolder`: `apps/disk/models.py:7`
- `DiskFile`: `apps/disk/models.py:81`
- `DiskShare`: `apps/disk/models.py:247`
- `DiskOperation`: `apps/disk/models.py:416`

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
