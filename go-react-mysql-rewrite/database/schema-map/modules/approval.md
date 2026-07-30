# approval Schema Map

## Django Sources

- `Approval`: `apps/approval/models.py:6`
- `ApprovalRecord`: `apps/approval/models.py:59`
- `ApprovalTask`: `apps/approval/models.py:111`
- `ApprovalType`: `apps/approval/models.py:158`
- `ApprovalFlow`: `apps/approval/models.py:178`
- `ApprovalStep`: `apps/approval/models.py:234`
- `ApprovalFlowEdge`: `apps/approval/models.py:380`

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
