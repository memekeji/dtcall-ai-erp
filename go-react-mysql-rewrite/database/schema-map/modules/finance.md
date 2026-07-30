# finance Schema Map

## Django Sources

- `Expense`: `apps/finance/models.py:95`
- `Income`: `apps/finance/models.py:153`
- `InvoiceVerifyRecord`: `apps/finance/models.py:175`
- `Invoice`: `apps/finance/models.py:200`
- `Payment`: `apps/finance/models.py:287`
- `InvoiceRequest`: `apps/finance/models.py:316`
- `TaxRecord`: `apps/finance/models.py:365`
- `FixedAsset`: `apps/finance/models.py:420`
- `CostAllocation`: `apps/finance/models.py:502`
- `FinancialPeriodClose`: `apps/finance/models.py:546`
- `FinancialReport`: `apps/finance/models.py:587`
- `ChartOfAccount`: `apps/finance/models.py:649`
- `LedgerVoucherLine`: `apps/finance/models.py:713`
- `CashFlowPlan`: `apps/finance/models.py:766`
- `FinancialRatio`: `apps/finance/models.py:828`
- `ExpenseAccrual`: `apps/finance/models.py:881`
- `OrderFinanceRecord`: `apps/finance/models.py:927`
- `FinanceAccount`: `apps/finance/models.py:970`
- `FinanceBudget`: `apps/finance/models.py:1026`
- `AccountsReceivable`: `apps/finance/models.py:1089`
- `AccountsPayable`: `apps/finance/models.py:1134`
- `BankTransaction`: `apps/finance/models.py:1177`
- `BankReconciliation`: `apps/finance/models.py:1240`
- `LedgerVoucher`: `apps/finance/models.py:1287`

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
