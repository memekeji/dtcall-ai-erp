"""Durable receipts for opaque operations during MySQL forward migration."""

import hashlib
import inspect
import logging
import re
from contextlib import nullcontext
from copy import copy
from functools import partial

from django.core.management.commands.migrate import Command as MigrateCommand
from django.db import router, transaction
from django.db.migrations import AddConstraint, AddIndex, CreateModel, RemoveConstraint, RunPython, RunSQL, SeparateDatabaseAndState

from apps.system.migration_recovery import ASSET_LINK_STEP, MigrationRecoveryError


logger = logging.getLogger(__name__)
TABLE = 'dtcall_migration_checkpoint'
NESTED_TRANSACTION = re.compile(r'^(?:SAVEPOINT|RELEASE SAVEPOINT|ROLLBACK TO SAVEPOINT) [`\w]+$', re.I)
OPAQUE_OPERATIONS = (RunPython, RunSQL, SeparateDatabaseAndState)


def _backfill_evidence_hash(editor, state):
    evidence = state.apps.get_model('spider', 'FieldEvidence')
    table = editor.quote_name(evidence._meta.db_table)
    # Match Python sha256(str(value).encode('utf-8')), including Unicode and trailing spaces.
    digest = "SHA2(CONVERT(COALESCE(field_value, '') USING utf8mb4), 256)"
    with editor.connection.cursor() as cursor:
        cursor.execute(f'UPDATE {table} SET field_value_hash={digest} '
                       f'WHERE NOT (BINARY field_value_hash <=> {digest})')


# Only the exact, audited historical forward operation can resume an old receipt.
REPLAYABLE_DATA = {
    ('spider.0003_remove_fieldevidence_spider_evidence_field_uniq_and_more', 2,
     'bc12cada826815cb86d9b386501cfba3ed68067a97b3aaaf8c88e2f95df46ef5'): _backfill_evidence_hash,
}


def _fingerprint(migration):
    try:
        source = inspect.getsource(inspect.getmodule(type(migration)))
    except (OSError, TypeError) as error:
        raise MigrationRecoveryError(f'Cannot identify migration source: {migration}') from error
    return hashlib.sha256(source.encode()).hexdigest()


def _data_sql_only(execute, sql, params, many, context):
    sql = sql.strip()
    if not NESTED_TRANSACTION.fullmatch(sql) and (
        not sql or ';' in sql or sql.split(maxsplit=1)[0].upper() not in {'SELECT', 'SHOW', 'INSERT', 'UPDATE', 'DELETE'}
    ):
        raise MigrationRecoveryError('A transactional RunPython migration attempted non-data SQL')
    return execute(sql, params, many, context)


class CheckpointedMigrate(MigrateCommand):
    def __init__(self, connection):
        super().__init__()
        self.connection = connection
        self.journal_ready = False

    def migration_progress_callback(self, action, migration=None, fake=False):
        if action == 'apply_start' and not fake:
            self._validate_receipts(migration)
            operations = list(migration.operations)
            future = getattr(self.connection.SchemaEditorClass, 'future_operations', {})
            for index, operation in enumerate(operations):
                offset = future.get((migration.app_label, migration.name, index))
                if type(operation) in (CreateModel, AddConstraint, AddIndex, RemoveConstraint) and offset is not None:
                    wrapped = copy(operation)
                    wrapped.database_forwards = partial(self._run_with_future, operation, offset)
                    operations[index] = wrapped
                    continue
                if not isinstance(operation, OPAQUE_OPERATIONS):
                    continue
                wrapped = copy(operation)
                wrapped.atomic = False
                wrapped.database_forwards = partial(self.run_checkpointed, migration, index, operation)
                operations[index] = wrapped
            migration.operations = operations
        elif action == 'apply_success' and self.journal_ready and any(
            isinstance(operation, OPAQUE_OPERATIONS) for operation in migration.operations
        ):
            # Django invokes this only after recording the completed migration.
            self._query(f'DELETE FROM {TABLE} WHERE migration = %s', [str(migration)])
        super().migration_progress_callback(action, migration, fake)

    @staticmethod
    def _run_with_future(operation, offset, app_label, editor, from_state, to_state):
        editor.pending_operations = editor.forward_operations[offset:]
        try:
            operation.database_forwards(app_label, editor, from_state, to_state)
        finally:
            editor.pending_operations = ()

    def _query(self, sql, parameters=(), *, fetch=False):
        with self.connection.cursor() as cursor:
            cursor.execute(sql, parameters)
            if fetch == 'all':
                return cursor.fetchall()
            if fetch:
                return cursor.fetchone()

    def _ensure_journal(self):
        if self.journal_ready:
            return
        self._query(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
            migration VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
            step INT UNSIGNED NOT NULL,
            fingerprint CHAR(64) CHARACTER SET ascii NOT NULL,
            completed BOOL NOT NULL,
            PRIMARY KEY (migration, step)
        ) ENGINE=InnoDB''')
        self.journal_ready = True

    def _validate_receipts(self, migration):
        self._ensure_journal()
        receipts = self._query(f'''SELECT step, fingerprint, completed FROM {TABLE}
            WHERE migration=%s ORDER BY step''', [str(migration)], fetch='all')
        if not receipts:
            return
        expected = _fingerprint(migration)
        for step, fingerprint, completed in receipts:
            operation = migration.operations[step] if step < len(migration.operations) else None
            key = (str(migration), step, fingerprint)
            if not completed and not (type(operation) is RunPython and fingerprint == expected
                                      and (key in REPLAYABLE_DATA or key == ASSET_LINK_STEP)):
                raise MigrationRecoveryError(f'Cannot prove the result of {migration}, operation {step + 1}; inspect the pre-migration backup')
            if fingerprint != expected or not isinstance(operation, OPAQUE_OPERATIONS):
                raise MigrationRecoveryError(f'Migration definition changed before recovery: {migration}, operation {step + 1}')

    def run_checkpointed(self, migration, index, operation, app_label, editor, from_state, to_state):
        connection = self.connection
        if not connection.get_autocommit() or connection.in_atomic_block:
            raise MigrationRecoveryError('Migration recovery requires an autocommit connection')
        fingerprint = _fingerprint(migration)
        key = [str(migration), index]
        location = f'{migration}, operation {index + 1} ({type(operation).__name__})'
        self._ensure_journal()
        receipt = self._query(f'SELECT fingerprint, completed FROM {TABLE} WHERE migration=%s AND step=%s',
                              key, fetch=True)
        replay = REPLAYABLE_DATA.get((*key, fingerprint)) if type(operation) is RunPython else None
        asset_linked = False
        if (*key, fingerprint) == ASSET_LINK_STEP:
            model = from_state.apps.get_model('finance', 'FixedAsset')
            asset_linked = editor.verified_asset_replacement(model, editor._columns(model._meta.db_table), restore_fk=True)
        if receipt == (fingerprint, 1):
            logger.info('Reusing completed data migration: %s', location)
            return
        if receipt is not None and (not (replay or asset_linked) or receipt != (fingerprint, 0)):
            raise MigrationRecoveryError(f'Cannot prove the result of {location}; inspect the pre-migration backup')

        # Explicit atomic=True is the contract for same-database DML only.
        # Opaque operations retain Django's original transaction behavior, but
        # an interrupted outcome cannot be assumed to be safe to replay.
        transactional = type(operation) is RunPython and (operation.atomic is True or replay is not None or asset_linked)
        if transactional:
            unsafe_engine = self._query("""SELECT TABLE_NAME FROM information_schema.TABLES
                WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE' AND ENGINE<>'InnoDB' LIMIT 1""", fetch=True)
            if unsafe_engine:
                raise MigrationRecoveryError(f'Cannot checkpoint {location}: non-InnoDB table {unsafe_engine[0]}')
        else:
            self._query(f'INSERT INTO {TABLE} (migration, step, fingerprint, completed) VALUES (%s,%s,%s,0)',
                        [*key, fingerprint])

        needs_atomic = transactional or operation.atomic or (migration.atomic and operation.atomic is not False)
        with transaction.atomic(connection.alias) if needs_atomic else nullcontext():
            guard = connection.execute_wrapper(_data_sql_only) if transactional else nullcontext()
            with guard:
                if replay:
                    if router.allow_migrate(connection.alias, app_label, **operation.hints):
                        replay(editor, from_state)
                elif not asset_linked:
                    operation.database_forwards(app_label, editor, from_state, to_state)
            if receipt is not None:
                self._query(f'UPDATE {TABLE} SET completed=1 WHERE migration=%s AND step=%s', key)
            elif transactional:
                self._query(f'INSERT INTO {TABLE} (migration, step, fingerprint, completed) VALUES (%s,%s,%s,1)',
                            [*key, fingerprint])
        if not transactional:
            self._query(f'UPDATE {TABLE} SET completed=1 WHERE migration=%s AND step=%s', key)
        if receipt is not None:
            logger.info('Resumed interrupted data migration: %s', location)
        elif asset_linked:
            logger.info('Reused verified fixed asset links: %s', location)
