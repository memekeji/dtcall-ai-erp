# finance Schema Map

## Django Sources

- `Expense`: `apps/finance/models.py:95`
- `Income`: `apps/finance/models.py:157`
- `InvoiceVerifyRecord`: `apps/finance/models.py:179`
- `Invoice`: `apps/finance/models.py:204`
- `Payment`: `apps/finance/models.py:291`
- `InvoiceRequest`: `apps/finance/models.py:320`
- `TaxRecord`: `apps/finance/models.py:369`
- `FixedAsset`: `apps/finance/models.py:424`
- `CostAllocation`: `apps/finance/models.py:506`
- `FinancialPeriodClose`: `apps/finance/models.py:550`
- `FinancialReport`: `apps/finance/models.py:591`
- `ChartOfAccount`: `apps/finance/models.py:653`
- `LedgerVoucherLine`: `apps/finance/models.py:717`
- `CashFlowPlan`: `apps/finance/models.py:770`
- `FinancialRatio`: `apps/finance/models.py:832`
- `ExpenseAccrual`: `apps/finance/models.py:885`
- `OrderFinanceRecord`: `apps/finance/models.py:931`
- `FinanceAccount`: `apps/finance/models.py:974`
- `FinanceBudget`: `apps/finance/models.py:1030`
- `AccountsReceivable`: `apps/finance/models.py:1093`
- `AccountsPayable`: `apps/finance/models.py:1138`
- `BankTransaction`: `apps/finance/models.py:1181`
- `BankReconciliation`: `apps/finance/models.py:1244`
- `LedgerVoucher`: `apps/finance/models.py:1291`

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
