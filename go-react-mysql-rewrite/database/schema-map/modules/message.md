# message Schema Map

## Django Sources

- `MessageCategory`: `apps/message/models.py:5`
- `Message`: `apps/message/models.py:41`
- `MessageUserRelation`: `apps/message/models.py:133`
- `NotificationPreference`: `apps/message/models.py:167`
- `Conversation`: `apps/message/models.py:199`
- `ConversationMember`: `apps/message/models.py:293`
- `ConversationMessage`: `apps/message/models.py:354`
- `ConversationMessageReceipt`: `apps/message/models.py:420`
- `ConversationTaskLink`: `apps/message/models.py:470`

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
