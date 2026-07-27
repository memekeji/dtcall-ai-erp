# production Schema Map

## Django Sources

- `ProductionProcedure`: `apps/production/models.py:34`
- `ProcedureSet`: `apps/production/models.py:77`
- `ProcedureSetItem`: `apps/production/models.py:117`
- `ProcessRoute`: `apps/production/models.py:139`
- `ProcessRouteItem`: `apps/production/models.py:207`
- `BOM`: `apps/production/models.py:244`
- `BOMItem`: `apps/production/models.py:280`
- `Equipment`: `apps/production/models.py:318`
- `ProductionPlan`: `apps/production/models.py:385`
- `ProductionTask`: `apps/production/models.py:495`
- `QualityCheck`: `apps/production/models.py:605`
- `DataCollection`: `apps/production/models.py:659`
- `SOP`: `apps/production/models.py:706`
- `DataSource`: `apps/production/models.py:747`
- `DataMapping`: `apps/production/models.py:829`
- `DataCollectionRecord`: `apps/production/models.py:897`
- `ProductionDataPoint`: `apps/production/models.py:944`
- `DataCollectionTask`: `apps/production/models.py:1005`
- `ProductionOrderChange`: `apps/production/models.py:1067`
- `ProductionLineDayPlan`: `apps/production/models.py:1118`
- `MaterialRequest`: `apps/production/models.py:1181`
- `MaterialRequestItem`: `apps/production/models.py:1241`
- `MaterialIssue`: `apps/production/models.py:1287`
- `MaterialIssueItem`: `apps/production/models.py:1346`
- `MaterialReturn`: `apps/production/models.py:1388`
- `MaterialReturnItem`: `apps/production/models.py:1447`
- `WorkCompletionReport`: `apps/production/models.py:1489`
- `WorkCompletionRedFlush`: `apps/production/models.py:1550`
- `ProductReceipt`: `apps/production/models.py:1603`
- `MaterialScrap`: `apps/production/models.py:1660`
- `MaterialScrapItem`: `apps/production/models.py:1719`
- `OrderMaterialConfirmation`: `apps/production/models.py:1761`
- `ResourceConsumption`: `apps/production/models.py:1794`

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
