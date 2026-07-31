# customer Schema Map

## Django Sources

- `SpiderTask`: `apps/customer/models.py:7`
- `Contact`: `apps/customer/models.py:71`
- `CallRecord`: `apps/customer/models.py:164`
- `Customer`: `apps/customer/models.py:220`
- `CustomerGrade`: `apps/customer/models.py:432`
- `CustomerSource`: `apps/customer/models.py:453`
- `CustomerField`: `apps/customer/models.py:474`
- `CustomerCustomFieldValue`: `apps/customer/models.py:549`
- `FollowRecord`: `apps/customer/models.py:571`
- `CustomerOrder`: `apps/customer/models.py:618`
- `CustomerContract`: `apps/customer/models.py:709`
- `FollowRecordCustomFieldValue`: `apps/customer/models.py:774`
- `CustomerOrderCustomFieldValue`: `apps/customer/models.py:797`
- `CustomerInvoice`: `apps/customer/models.py:820`
- `CustomerIntent`: `apps/customer/models.py:890`
- `FollowField`: `apps/customer/models.py:910`
- `OrderField`: `apps/customer/models.py:947`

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
