# Global Django To MySQL Mapping Rules

## Field Mapping

| Django field | MySQL target |
| --- | --- |
| `AutoField` / `BigAutoField` | `BIGINT UNSIGNED AUTO_INCREMENT` unless legacy table requires `INT` |
| `CharField` | `VARCHAR(length)` |
| `TextField` | `LONGTEXT` for unbounded rich text, `TEXT` for normal notes |
| `BooleanField` | `TINYINT(1)` |
| `IntegerField` | `INT` |
| `BigIntegerField` | `BIGINT` |
| `DecimalField` | `DECIMAL(max_digits, decimal_places)` |
| `DateField` | `DATE` |
| `DateTimeField` | `DATETIME(6)` |
| `JSONField` | `JSON` |
| `FileField` / `ImageField` | `VARCHAR(500)` path plus file metadata tables where currently implied |
| `ForeignKey` | indexed `BIGINT` plus explicit constraint after import order is validated |
| `ManyToManyField` | explicit join table preserving legacy relation table names where possible |

## Import Order

1. System configuration and base dictionaries
2. Users, departments, positions, roles, permissions, menus
3. Shared entities and file metadata
4. Business master data
5. Transactional records
6. Workflow, approval, messages, logs
7. AI workflow, knowledge, vector metadata, and execution history

## Compatibility

- Keep old route references and IDs stable during cutover.
- Preserve nullability exactly unless a data repair migration has been explicitly verified.
- Preserve `choices` values as database data or Go constants before changing display text.
- Preserve operation logs and audit trails even if old rows contain invalid foreign keys.

