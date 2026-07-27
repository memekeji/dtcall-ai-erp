# personal Schema Map

## Django Sources

- `WorkRecord`: `apps/personal/models.py:9`
- `WorkReport`: `apps/personal/models.py:59`
- `PersonalNote`: `apps/personal/models.py:113`
- `PersonalTask`: `apps/personal/models.py:151`
- `PersonalContact`: `apps/personal/models.py:214`
- `MeetingMinutes`: `apps/personal/models.py:240`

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
