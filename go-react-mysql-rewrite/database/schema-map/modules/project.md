# project Schema Map

## Django Sources

- `ProjectStage`: `apps/project/models.py:11`
- `ProjectCategory`: `apps/project/models.py:30`
- `WorkType`: `apps/project/models.py:50`
- `Project`: `apps/project/models.py:75`
- `ProjectStep`: `apps/project/models.py:209`
- `Task`: `apps/project/models.py:250`
- `WorkHour`: `apps/project/models.py:355`
- `ProjectDocument`: `apps/project/models.py:387`
- `Comment`: `apps/project/models.py:422`
- `ProjectRiskAnalysis`: `apps/project/models.py:464`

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
