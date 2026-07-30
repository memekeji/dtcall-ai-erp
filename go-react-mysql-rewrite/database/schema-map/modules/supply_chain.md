# supply_chain Schema Map

## Django Sources

- `SourceTrackedModel`: `apps/supply_chain/models.py:6`
- `DemandForecastSnapshot`: `apps/supply_chain/models.py:82`
- `DemandForecastResult`: `apps/supply_chain/models.py:112`
- `MaterialPreparationReview`: `apps/supply_chain/models.py:134`
- `OutsourceIssueItem`: `apps/supply_chain/models.py:243`
- `OutsourceIssueStatusLog`: `apps/supply_chain/models.py:296`
- `PRReviewRule`: `apps/supply_chain/models.py:322`
- `PRReviewEvidence`: `apps/supply_chain/models.py:410`
- `PriceReviewDocument`: `apps/supply_chain/models.py:502`
- `PriceReviewComponent`: `apps/supply_chain/models.py:521`
- `PriceReviewConclusion`: `apps/supply_chain/models.py:541`
- `SampleReceipt`: `apps/supply_chain/models.py:633`
- `SamplePickupRecord`: `apps/supply_chain/models.py:669`
- `SupplyChainEventLog`: `apps/supply_chain/models.py:702`
- `SupplyChainSequence`: `apps/supply_chain/models.py:724`
- `SupplyChainAIInsight`: `apps/supply_chain/models.py:742`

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
