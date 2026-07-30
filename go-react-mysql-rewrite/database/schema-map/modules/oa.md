# oa Schema Map

## Django Sources

- `MeetingRecordParticipant`: `apps/oa/models.py:9`
- `MeetingRecordAttendee`: `apps/oa/models.py:27`
- `MeetingRecordSharedUser`: `apps/oa/models.py:45`
- `Approval`: `apps/oa/models.py:676`
- `Schedule`: `apps/oa/models.py:707`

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
