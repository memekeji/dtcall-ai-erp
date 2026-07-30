# system Schema Map

## Django Sources

- `AssetCategory`: `apps/system/models.py:15`
- `AssetBrand`: `apps/system/models.py:40`
- `SystemAttachment`: `apps/system/models.py:59`
- `SystemBackup`: `apps/system/models.py:88`
- `BackupPolicy`: `apps/system/models.py:162`
- `SystemTask`: `apps/system/models.py:226`
- `Asset`: `apps/system/models.py:272`
- `AssetRepair`: `apps/system/models.py:334`
- `Vehicle`: `apps/system/models.py:391`
- `VehicleMaintenance`: `apps/system/models.py:438`
- `VehicleFee`: `apps/system/models.py:479`
- `VehicleOil`: `apps/system/models.py:521`
- `Notice`: `apps/system/models.py:554`
- `NoticeRead`: `apps/system/models.py:603`
- `Seal`: `apps/system/models.py:622`
- `SealApplication`: `apps/system/models.py:661`
- `DocumentCategory`: `apps/system/models.py:709`
- `Document`: `apps/system/models.py:727`
- `DocumentReview`: `apps/system/models.py:841`
- `DocumentRead`: `apps/system/models.py:880`
- `NoticeTargetDepartment`: `apps/system/models.py:902`
- `NoticeTargetUser`: `apps/system/models.py:923`
- `DocumentTargetDepartment`: `apps/system/models.py:944`
- `DocumentTargetUser`: `apps/system/models.py:965`
- `MeetingReservation`: `apps/system/models.py:986`
- `StorageConfiguration`: `apps/system/models.py:1065`
- `ServiceConfiguration`: `apps/system/models.py:1262`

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
