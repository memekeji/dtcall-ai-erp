# system Schema Map

## Django Sources

- `AssetCategory`: `apps/system/models.py:15`
- `AssetBrand`: `apps/system/models.py:40`
- `SystemAttachment`: `apps/system/models.py:59`
- `SystemBackup`: `apps/system/models.py:88`
- `BackupPolicy`: `apps/system/models.py:121`
- `SystemTask`: `apps/system/models.py:185`
- `Asset`: `apps/system/models.py:231`
- `AssetRepair`: `apps/system/models.py:293`
- `Vehicle`: `apps/system/models.py:350`
- `VehicleMaintenance`: `apps/system/models.py:397`
- `VehicleFee`: `apps/system/models.py:438`
- `VehicleOil`: `apps/system/models.py:480`
- `Notice`: `apps/system/models.py:513`
- `NoticeRead`: `apps/system/models.py:562`
- `Seal`: `apps/system/models.py:581`
- `SealApplication`: `apps/system/models.py:620`
- `DocumentCategory`: `apps/system/models.py:668`
- `Document`: `apps/system/models.py:686`
- `DocumentReview`: `apps/system/models.py:800`
- `DocumentRead`: `apps/system/models.py:839`
- `NoticeTargetDepartment`: `apps/system/models.py:861`
- `NoticeTargetUser`: `apps/system/models.py:882`
- `DocumentTargetDepartment`: `apps/system/models.py:903`
- `DocumentTargetUser`: `apps/system/models.py:924`
- `MeetingReservation`: `apps/system/models.py:945`
- `StorageConfiguration`: `apps/system/models.py:1024`
- `ServiceConfiguration`: `apps/system/models.py:1221`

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
