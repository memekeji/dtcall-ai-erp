# user Schema Map

## Django Sources

- `AdminSecondaryDepartment`: `apps/user/models/admin.py:180`
- `AdminLog`: `apps/user/models/admin_log.py:2`
- `Department`: `apps/user/models/department.py:3`
- `EmployeeFile`: `apps/user/models/employee.py:9`
- `EmployeeTransfer`: `apps/user/models/employee.py:79`
- `EmployeeDimission`: `apps/user/models/employee.py:139`
- `RewardPunishment`: `apps/user/models/employee.py:202`
- `EmployeeCare`: `apps/user/models/employee.py:258`
- `EmployeeContract`: `apps/user/models/employee.py:305`
- `Menu`: `apps/user/models/menu.py:44`
- `UserMenuPreference`: `apps/user/models/menu_preference.py:3`
- `GroupExtension`: `apps/user/models/permission.py:3`
- `DepartmentGroup`: `apps/user/models/permission.py:22`
- `Position`: `apps/user/models/position.py:2`
- `SystemLog`: `apps/user/models/system.py:5`
- `SystemOperationLog`: `apps/user/models/system.py:45`
- `SystemConfiguration`: `apps/user/models/system.py:68`
- `SystemModule`: `apps/user/models/system.py:87`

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
