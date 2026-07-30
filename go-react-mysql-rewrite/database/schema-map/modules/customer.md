# customer Schema Map

## Django Sources

- `SpiderTask`: `apps/customer/models.py:4`
- `Contact`: `apps/customer/models.py:68`
- `CallRecord`: `apps/customer/models.py:120`
- `Customer`: `apps/customer/models.py:176`
- `CustomerGrade`: `apps/customer/models.py:388`
- `CustomerSource`: `apps/customer/models.py:409`
- `CustomerField`: `apps/customer/models.py:430`
- `CustomerCustomFieldValue`: `apps/customer/models.py:505`
- `FollowRecord`: `apps/customer/models.py:527`
- `CustomerOrder`: `apps/customer/models.py:574`
- `CustomerContract`: `apps/customer/models.py:665`
- `FollowRecordCustomFieldValue`: `apps/customer/models.py:730`
- `CustomerOrderCustomFieldValue`: `apps/customer/models.py:753`
- `CustomerInvoice`: `apps/customer/models.py:776`
- `CustomerIntent`: `apps/customer/models.py:846`
- `FollowField`: `apps/customer/models.py:866`
- `OrderField`: `apps/customer/models.py:903`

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
