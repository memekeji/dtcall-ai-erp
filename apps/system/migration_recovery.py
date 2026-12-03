"""Resume verifiable MySQL DDL while keeping Django's normal migration runner."""

import logging
import re
from contextlib import contextmanager
from copy import copy
from uuid import uuid4

import sqlparse
from sqlparse import tokens

from django.db import models
from django.db.backends.ddl_references import Columns, Statement
from django.db.backends.mysql.schema import DatabaseSchemaEditor
from django.db.migrations import (
    AddConstraint, AddField, AddIndex, AlterField, CreateModel,
    RemoveConstraint, RemoveField, RemoveIndex, RenameField,
)
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.utils import field_references


logger = logging.getLogger(__name__)
PLAIN_DDL = (AddConstraint, AddField, AddIndex, AlterField, CreateModel,
             RemoveConstraint, RemoveField, RemoveIndex, RenameField)
ASSET_LINK_STEP = ('finance.0004_alter_fixedasset_options_and_more', 2,
                   'f514f60785c54340cefd841ad4eef338756abafac31b18bb4234df1570b69553')
ASSET_LEGACY_COLUMNS = frozenset({
    'asset_code', 'category', 'department_id', 'name', 'original_value', 'purchase_date', 'responsible_user_id',
})


class MigrationRecoveryError(RuntimeError):
    pass


def _column_type(value):
    value = ' '.join(value.lower().split())
    value = re.sub(r'^(?:decimal|numeric)\(\s*(\d+)\s*,\s*(\d+)\s*\)', r'decimal(\1,\2)', value)
    value = re.sub(r'^(bigint|int|integer|smallint)\(\d+\)', r'\1', value)
    value = re.sub(r'^double precision(?=$|[ (])', 'double', value)
    return {'integer': 'int', 'integer unsigned': 'int unsigned', 'bool': 'tinyint(1)'}.get(value, value)


def _check_tokens(expression):
    # MySQL may wrap the whole expression or keyword groups in parentheses.
    # Ignore outer wrappers only; inner grouping and literal values are significant.
    items = [token.normalized if token.ttype in tokens.Keyword else token.value
             for statement in sqlparse.parse(expression) for token in statement.flatten()
             if not token.is_whitespace]
    while items[:1] == ['('] and items[-1:] == [')']:
        level = 0
        for index, item in enumerate(items):
            level += (item == '(') - (item == ')')
            if level == 0:
                break
        if index != len(items) - 1:
            break
        items = items[1:-1]
    return items


def _check_from_create(ddl, name):
    """Extract one named CHECK from the server's CREATE TABLE output."""
    items = _check_tokens(ddl)
    for index in range(len(items) - 4):
        if (items[index] != 'CONSTRAINT' or items[index + 1].strip('`') != name
                or items[index + 2:index + 4] != ['CHECK', '(']):
            continue
        start = index + 3
        depth = 0
        for end in range(start, len(items)):
            depth += (items[end] == '(') - (items[end] == ')')
            if depth == 0:
                return items[start + 1:end]
    return None


class RecoverySchemaEditor(DatabaseSchemaEditor):
    pending_operations = ()
    future_operations = {}
    asset_link_pending = False

    def verified_asset_replacement(self, model, columns, *, restore_fk=False):
        table = model._meta.db_table
        if table != 'finance_fixed_asset' or ASSET_LEGACY_COLUMNS <= columns.keys() or 'asset_id' not in columns:
            return False
        if ASSET_LEGACY_COLUMNS & columns.keys():
            raise MigrationRecoveryError(f'Cannot verify partially removed legacy asset columns: {table}')
        field = self.target_fields.get((table, 'asset_id'))
        if field is None or not field.one_to_one or not field.db_constraint:
            return False
        keys = self._constraints(table)
        self._verify_column(table, field, columns['asset_id'], keys)
        fk = self._create_fk_sql(model, field, '_fk_%(to_table)s_%(to_column)s')
        has_fk = self._verified_statement(fk)
        source, target, target_id = map(self.quote_name, (table, field.target_field.model._meta.db_table,
                                                        field.target_field.column))
        with self.connection.cursor() as cursor:
            cursor.execute(f'SELECT 1 FROM {source} f LEFT JOIN {target} a ON a.{target_id}=f.asset_id '
                           f'WHERE a.{target_id} IS NULL LIMIT 1')
            if cursor.fetchone() is not None:
                raise MigrationRecoveryError(f'Cannot verify legacy asset conversion: {table} contains unlinked assets; '
                                             'compare the pre-migration backup before retrying')
            if restore_fk and not has_fk:
                cursor.execute('SELECT @@SESSION.foreign_key_checks')
                if cursor.fetchone() != (1,):
                    raise MigrationRecoveryError(f'Foreign key checks must be enabled to repair {table}.asset_id')
        if restore_fk and not has_fk:
            # AddField defers its FK until schema editor exit. Restore it before recording the data step.
            self.execute(fk)
            if not self._verified_statement(fk):
                raise MigrationRecoveryError(f'Cannot verify replacement foreign key: {table}.asset_id')
            logger.info('Restored verified replacement foreign key: %s.asset_id', table)
        return True

    def _removed_later(self, model, field):
        meta = model._meta
        label = (meta.app_label, meta.model_name)
        if ((meta.db_table, field.column) in self.target_fields or field.primary_key or field.unique
                or field.db_index or field.is_relation or field.generated
                or meta.indexes or meta.constraints or meta.unique_together or meta.order_with_respect_to):
            return False
        # ponytail: inspect only plain field operations; opaque code and other
        # DDL need a proven dependency analysis before expanding this rule.
        for app, operation in self.pending_operations:
            if type(operation) not in (AddField, AlterField, RemoveField):
                return False
            owner = (app, operation.model_name_lower)
            if owner == label and operation.name == field.name:
                return type(operation) is RemoveField
            if operation.field is not None and (
                operation.field.generated or field_references(owner, operation.field, label, field.name, field)
            ):
                return False
        return False

    def _field_change_later(self, model, field):
        meta = model._meta
        label = (meta.app_label, meta.model_name)
        for app, operation in self.pending_operations:
            kind = type(operation)
            if kind is CreateModel:
                owner = (app, operation.name_lower)
                if owner == label or operation.options.get('db_table') == meta.db_table:
                    return None
                related = [candidate for _, candidate in operation.fields]
            elif kind in (AddField, AlterField, RemoveField, RenameField):
                owner = (app, operation.model_name_lower)
                if owner == label and operation.references_field(meta.model_name, field.name, app):
                    return operation
                related = [operation.field] if operation.field is not None else []
            elif kind in (AddConstraint, RemoveConstraint, AddIndex, RemoveIndex):
                if (app, operation.model_name_lower) == label:
                    obj = getattr(operation, 'constraint', None) or getattr(operation, 'index', None)
                    if type(obj) not in (models.CheckConstraint, models.UniqueConstraint, models.Index):
                        return None
                    fields = {name.lstrip('-') for name in getattr(obj, 'fields', ())}
                    expressions = (*getattr(obj, 'expressions', ()), getattr(obj, 'condition', None))
                    for expression in expressions:
                        if expression is not None:
                            fields.update(reference[0] for reference in model._get_expr_references(expression))
                    if field.name in fields:
                        return None
                continue
            else:
                return None
            if any(candidate.generated or field_references(owner, candidate, label, field.name, field)
                   for candidate in related):
                return None
        return None

    def _renamed_later(self, model, field):
        meta = model._meta
        if ((meta.db_table, field.column) in self.target_fields or field.primary_key or field.unique
                or field.db_index or field.db_column or field.is_relation or field.generated
                or meta.indexes or meta.constraints or meta.unique_together or meta.order_with_respect_to):
            return None
        change = self._field_change_later(model, field)
        if type(change) is RenameField and change.old_name == field.name:
            renamed = self.target_fields.get((meta.db_table, change.new_name))
            if renamed and field.deconstruct()[1:] == renamed.deconstruct()[1:]:
                return renamed
        return None

    def _relaxed_unique_later(self, model, field):
        change = self._field_change_later(model, field)
        final = self.target_fields.get((model._meta.db_table, field.column))
        if type(change) is not AlterField or final is None or change.field.deconstruct()[1:] != final.deconstruct()[1:]:
            return False
        _, old_type, old_args, old_options = field.deconstruct()
        _, new_type, new_args, new_options = change.field.deconstruct()
        return (old_options.pop('unique', False) and not change.field.unique
                and (old_type, old_args, old_options) == (new_type, new_args, new_options))

    def _constraints(self, table):
        with self.connection.cursor() as cursor:
            return self.connection.introspection.get_constraints(cursor, table)

    def _columns(self, table):
        with self.connection.cursor() as cursor:
            cursor.execute(f'SHOW FULL COLUMNS FROM {self.quote_name(table)}')
            columns = {row[0]: row for row in cursor.fetchall()}
            if self.connection.mysql_is_mariadb:
                for column in self.connection.introspection.get_table_description(cursor, table):
                    if column.has_json_constraint:
                        row = columns[column.name]
                        columns[column.name] = (row[0], 'json', *row[2:])
            return columns

    def _matches_column(self, field, row, *, pending_add=False):
        expected = field.db_type(self.connection).lower()
        suffix = ' auto_increment'
        nullable = row[3] == 'YES'
        default_matches = row[5] is None or (self.connection.mysql_is_mariadb and nullable and row[5] == 'NULL')
        extra = (row[6] or '').lower()
        # A new ordinary column can be committed before Django removes its
        # temporary server default or tightens nullability. Never reuse a
        # generated column, key, or relation on the strength of this rule.
        recoverable = (pending_add and not field.primary_key and not field.unique
                       and not field.is_relation and not field.generated
                       and extra in {'', 'default_generated'}
                       and (nullable == field.null or (nullable and self._can_backfill(field))))
        return (
            _column_type(expected.removesuffix(suffix)) == _column_type(row[1])
            and not field.has_db_default()
            and (not getattr(field, 'db_collation', None) or row[2] == field.db_collation)
            and (recoverable or (nullable == field.null and default_matches
                                  and extra == ('auto_increment' if expected.endswith(suffix) else '')))
        )

    @staticmethod
    def _can_backfill(field):
        return field.has_default() and field.default is not None and (
            not callable(field.default) or field.default is dict or field.default is list
        )

    def _verify_column(self, table, field, row, keys, *, allow_wider=False, pending_add=False):
        latest = self.target_fields.get((table, field.column))
        width = re.fullmatch(r'varchar\((\d+)\)', field.db_type(self.connection))
        wider = re.fullmatch(r'varchar\((\d+)\)', row[1]) if width else None
        compatible = self._matches_column(field, row, pending_add=pending_add) or (
            allow_wider and wider and latest and int(wider[1]) > int(width[1])
            and field.null == latest.null and field.db_collation == latest.db_collation
            and self._matches_column(latest, row)
        )
        if not compatible:
            raise MigrationRecoveryError(
                f'Column definition differs: {table}.{field.column} '
                f'(actual type={row[1]}, nullable={row[3]}, default_present={row[5] is not None}, '
                f'extra={row[6] or "none"}; expected type={field.db_type(self.connection)}, nullable={field.null})'
            )
        matching = [key for key in keys.values() if list(key['columns']) == [field.column]]
        if field.primary_key and not any(key['primary_key'] for key in matching):
            raise MigrationRecoveryError(f'Missing primary key: {table}.{field.column}')
        if field.unique and not any(key['unique'] for key in matching):
            raise MigrationRecoveryError(f'Missing unique key: {table}.{field.column}')
        if field.is_relation and field.db_constraint:
            expected = (field.target_field.model._meta.db_table, field.target_field.column)
            if any(key['foreign_key'] not in (None, expected) for key in matching):
                raise MigrationRecoveryError(f'Foreign key target differs: {table}.{field.column}')

    def create_model(self, model):
        table = model._meta.db_table
        if self.collect_sql or table not in self.connection.introspection.table_names():
            return super().create_model(model)
        with self.connection.cursor() as cursor:
            if self.connection.introspection.get_storage_engine(cursor, table) != 'InnoDB':
                raise MigrationRecoveryError(f'Unexpected storage engine: {table}')
        columns, keys = self._columns(table), self._constraints(table)
        fields = {field.column: field for field in model._meta.local_fields if field.column}
        absent = fields.keys() - columns.keys()
        obsolete = {name for name in absent if self._removed_later(model, fields[name])}
        if self.asset_link_pending and absent == ASSET_LEGACY_COLUMNS and self.verified_asset_replacement(model, columns):
            obsolete.update(absent)
        renamed = set()
        for name in absent - obsolete:
            field = self._renamed_later(model, fields[name])
            if field is not None and field.column in columns and field.column not in fields:
                renamed.add(field.column)
                obsolete.add(name)
                logger.info('Keeping verified future rename on %s: %s -> %s', table, name, field.column)
        missing = absent - obsolete
        if missing:
            raise MigrationRecoveryError(f'Missing columns on existing table {table}: {", ".join(sorted(missing))}')
        if obsolete:
            logger.info('Keeping historical columns absent on %s: %s', table, ', '.join(sorted(obsolete)))
        for name, row in columns.items():
            field = fields.get(name) or self.target_fields.get((table, name))
            if field is None:
                raise MigrationRecoveryError(f'Unrecognized column on existing table: {table}.{name}')
            if (field.unique and not field.primary_key and not field.is_relation
                    and not any(key['unique'] and list(key['columns']) == [name] for key in keys.values())
                    and self._relaxed_unique_later(model, field)):
                # Validate the unchanged column definition without demanding the superseded single-column key.
                field = self.target_fields[table, name]
            self._verify_column(table, field, row, keys, allow_wider=True, pending_add=name not in fields and name not in renamed)
        for constraint in model._meta.constraints:
            sql = constraint.create_sql(model, self)
            if sql is not None and not self._verified_statement(sql):
                # CREATE TABLE would have created inline constraints atomically.
                raise MigrationRecoveryError(f'Cannot verify existing table constraint: {table}.{constraint.name}')
        self.table_sql(model)  # Collect Django's deferred FKs and unique_together statements.
        self.deferred_sql.extend(self._model_indexes_sql(model))
        if not hasattr(self, 'reused_tables'):
            self.reused_tables = set()
        self.reused_tables.add(table)
        for field in model._meta.local_many_to_many:
            through = field.remote_field.through
            if through._meta.auto_created:
                self.create_model(through)
        logger.info('Reusing verified migration table: %s', table)

    def add_field(self, model, field):
        table = model._meta.db_table
        if self.collect_sql or field.many_to_many or not field.column:
            return super().add_field(model, field)
        column = self._columns(table).get(field.column)
        if column is None:
            return super().add_field(model, field)
        self._verify_column(table, field, column, self._constraints(table), allow_wider=True, pending_add=True)
        if not self._matches_column(field, column) and self._matches_column(field, column, pending_add=True):
            self._finish_added_column(model, field, column)
            self._verify_column(table, field, self._columns(table)[field.column], self._constraints(table))
        if field.is_relation and field.db_constraint:
            self.deferred_sql.append(self._create_fk_sql(model, field, '_fk_%(to_table)s_%(to_column)s'))
        self.deferred_sql.extend(self._field_indexes_sql(model, field))
        logger.info('Reusing verified migration column: %s.%s', table, field.column)

    def _finish_added_column(self, model, field, current):
        table = self.quote_name(model._meta.db_table)
        column = self.quote_name(field.column)
        if current[3] == 'YES' and not field.null:
            if not {'STRICT_TRANS_TABLES', 'STRICT_ALL_TABLES'} & self.connection.sql_mode:
                raise MigrationRecoveryError(f'Strict SQL mode is required to tighten nullability: {table}.{column}')
            default = self.effective_default(field)
            if default is None:
                raise MigrationRecoveryError(f'No safe default for NULL rows: {table}.{column}')
            # Preserve physical metadata that MODIFY would otherwise reset.
            definition_field = copy(field)
            definition_field.db_collation = current[2]
            definition_field.db_comment = current[8]
            definition, params = self.column_sql(model, definition_field)
            self.execute(f'UPDATE {table} SET {column} = %s WHERE {column} IS NULL', [default])
            self.execute(f'ALTER TABLE {table} MODIFY COLUMN {column} {definition}', params or None)
        else:
            self.execute(f'ALTER TABLE {table} ALTER COLUMN {column} DROP DEFAULT')
        logger.info('Completed interrupted column definition: %s.%s', model._meta.db_table, field.column)

    def remove_field(self, model, field):
        if (not self.collect_sql and not field.many_to_many and field.column
                and field.column not in self._columns(model._meta.db_table)):
            return
        return super().remove_field(model, field)

    def alter_db_table(self, model, old_db_table, new_db_table):
        if (self.collect_sql or old_db_table == new_db_table
                or new_db_table not in self.connection.introspection.table_names()):
            return super().alter_db_table(model, old_db_table, new_db_table)

        if model._meta.local_many_to_many:
            raise MigrationRecoveryError(f'Cannot verify table rename with join tables: {old_db_table} -> {new_db_table}')
        with self.connection.cursor() as cursor:
            cursor.execute(f'SELECT 1 FROM {self.quote_name(old_db_table)} LIMIT 1')
            if cursor.fetchone() is not None:
                raise MigrationRecoveryError(f'Table rename would hide existing rows: {old_db_table} -> {new_db_table}')
            cursor.execute('''SELECT 1 FROM information_schema.KEY_COLUMN_USAGE
                              WHERE REFERENCED_TABLE_SCHEMA=DATABASE() AND REFERENCED_TABLE_NAME=%s
                                AND NOT (TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s) LIMIT 1''',
                           [old_db_table, old_db_table])
            if cursor.fetchone() is not None:
                raise MigrationRecoveryError(f'Table rename has references to the old table: {old_db_table}')
            cursor.execute('SELECT @@SESSION.foreign_key_checks')
            if cursor.fetchone() != (1,):
                raise MigrationRecoveryError(f'Foreign key checks must be enabled to adopt {new_db_table}')

        expected = {field.column for field in model._meta.local_fields if field.column}
        if self._columns(new_db_table).keys() != expected:
            raise MigrationRecoveryError(f'Table rename target has unexpected columns: {new_db_table}')
        self.create_model(model)
        logger.info('Reusing verified table rename target %s; retaining empty %s', new_db_table, old_db_table)

    def alter_field(self, model, old_field, new_field, strict=False):
        if not self.collect_sql and old_field.column and new_field.column and old_field.column != new_field.column:
            table = model._meta.db_table
            columns = self._columns(table)
            if new_field.column in columns:
                if (old_field.column in columns or old_field.is_relation or new_field.is_relation
                        or old_field.deconstruct()[1:] != new_field.deconstruct()[1:]):
                    raise MigrationRecoveryError(f'Ambiguous column rename: {table}.{old_field.column} -> {new_field.column}')
                self._verify_column(table, new_field, columns[new_field.column], self._constraints(table))
                return
        return super().alter_field(model, old_field, new_field, strict)

    def _future_objects(self, model, name):
        label = (model._meta.app_label, model._meta.model_name)
        for app, operation in self.pending_operations:
            if type(operation) not in PLAIN_DDL:
                return
            if (app, getattr(operation, 'model_name_lower', '')) == label:
                obj = getattr(operation, 'constraint', None) or getattr(operation, 'index', None)
                if getattr(obj or operation, 'name', None) == name:
                    yield operation

    def _matches_replacement_constraint(self, model, constraint, operation):
        if type(operation) is not AddConstraint or operation.constraint == constraint:
            return False
        future = self.target_models.get(model._meta.db_table)
        if future is None or operation.constraint not in future._meta.constraints:
            return False
        sql = operation.constraint.create_sql(future, self)
        return sql is not None and self._verified_statement(sql)

    def add_constraint(self, model, constraint):
        if (not self.collect_sql and type(constraint) in (models.CheckConstraint, models.UniqueConstraint)
                and model._meta.db_table in getattr(self, 'reused_tables', ())):
            future = self._future_objects(model, constraint.name)
            if type(next(future, None)) is RemoveConstraint:
                if (constraint.name not in self._constraints(model._meta.db_table)
                        and (type(constraint) is models.CheckConstraint or len(constraint.fields) > 1)):
                    return
                sql = constraint.create_sql(model, self)
                try:
                    if sql is not None and self._verified_statement(sql):
                        return
                except MigrationRecoveryError:
                    if self._matches_replacement_constraint(model, constraint, next(future, None)):
                        return
                    raise
        return super().add_constraint(model, constraint)

    def add_index(self, model, index):
        if (not self.collect_sql and type(index) is models.Index
                and model._meta.db_table in getattr(self, 'reused_tables', ())
                and type(next(self._future_objects(model, index.name), None)) is RemoveIndex
                and index.name not in self._constraints(model._meta.db_table)):
            return
        return super().add_index(model, index)

    def remove_constraint(self, model, constraint):
        if not self.collect_sql:
            if constraint.name not in self._constraints(model._meta.db_table):
                return
            future = next(self._future_objects(model, constraint.name), None)
            if type(future) is AddConstraint and future.constraint != constraint:
                sql = constraint.create_sql(model, self)
                try:
                    if sql is not None:
                        self._verified_statement(sql)
                except MigrationRecoveryError:
                    if self._matches_replacement_constraint(model, constraint, future):
                        return
                    raise
        return super().remove_constraint(model, constraint)

    def remove_index(self, model, index):
        if not self.collect_sql and index.name not in self._constraints(model._meta.db_table):
            return
        return super().remove_index(model, index)

    def execute(self, sql, params=()):
        if not self.collect_sql and self._verified_statement(sql):
            return
        return super().execute(sql, params)

    def _verified_statement(self, sql):
        if not isinstance(sql, Statement):
            return False
        if sql.template == self.sql_create_fk:
            return self._verified_foreign_key(sql.parts)
        if sql.template in (self.sql_create_index, self.sql_create_unique):
            return self._verified_index(sql.parts, unique=sql.template == self.sql_create_unique)
        if sql.template == self.sql_create_check:
            return self._verified_check(sql.parts)
        return False

    def _verified_check(self, parts):
        table, name = parts['table'].table, str(parts['name']).strip('`')
        enabled = "'YES'" if self.connection.mysql_is_mariadb else 't.ENFORCED'
        with self.connection.cursor() as cursor:
            cursor.execute(f'''SELECT c.CHECK_CLAUSE, {enabled}
                               FROM information_schema.TABLE_CONSTRAINTS t JOIN information_schema.CHECK_CONSTRAINTS c
                                 ON c.CONSTRAINT_SCHEMA=t.CONSTRAINT_SCHEMA AND c.CONSTRAINT_NAME=t.CONSTRAINT_NAME
                               WHERE t.TABLE_SCHEMA=DATABASE() AND t.TABLE_NAME=%s AND t.CONSTRAINT_TYPE='CHECK'
                                 AND t.CONSTRAINT_NAME=%s''', [table, name])
            rows = cursor.fetchall()
        if not rows:
            return False
        if len(rows) == 1 and rows[0][1] == 'YES' and (
            _check_tokens(rows[0][0]) == _check_tokens(parts['check'])
            or self._canonical_check_matches(table, name, parts['check'])
        ):
            return True
        raise MigrationRecoveryError(f'Check constraint definition differs: {table}.{name}')

    def _canonical_check_matches(self, table, name, check):
        # ALTER TABLE can commit implicitly, even for a temporary table.
        if self.connection.in_atomic_block or not self.connection.get_autocommit():
            return False
        source = self.quote_name(table)
        probe = self.quote_name(f'dtcall_check_{uuid4().hex}')
        expected_name = 'dtcall_check_expected'
        with self.connection.cursor() as cursor:
            cursor.execute(f'SHOW CREATE TABLE {source}')
            actual = _check_from_create(cursor.fetchone()[1], name)
            if actual is None:
                return False
            # Same column types and collations, no business data or durable DDL.
            cursor.execute(f'CREATE TEMPORARY TABLE {probe} LIKE {source}')
            try:
                cursor.execute(f'ALTER TABLE {probe} ADD CONSTRAINT {self.quote_name(expected_name)} CHECK ({check})')
                cursor.execute(f'SHOW CREATE TABLE {probe}')
                return actual == _check_from_create(cursor.fetchone()[1], expected_name)
            finally:
                cursor.execute(f'DROP TEMPORARY TABLE {probe}')

    def _verified_foreign_key(self, parts):
        table, columns = parts['table'].table, parts['column'].columns
        expected = (parts['to_table'].table, parts['to_column'].columns[0])
        with self.connection.cursor() as cursor:
            cursor.execute('''SELECT k.CONSTRAINT_NAME, k.COLUMN_NAME, k.REFERENCED_TABLE_SCHEMA = DATABASE(),
                                    k.REFERENCED_TABLE_NAME, k.REFERENCED_COLUMN_NAME, r.DELETE_RULE, r.UPDATE_RULE
                             FROM information_schema.KEY_COLUMN_USAGE k JOIN information_schema.REFERENTIAL_CONSTRAINTS r
                               ON r.CONSTRAINT_SCHEMA=k.CONSTRAINT_SCHEMA AND r.CONSTRAINT_NAME=k.CONSTRAINT_NAME
                              AND r.TABLE_NAME=k.TABLE_NAME
                             WHERE k.TABLE_SCHEMA=DATABASE() AND k.TABLE_NAME=%s
                             ORDER BY k.ORDINAL_POSITION''', [table])
            rows = cursor.fetchall()
        name = str(parts['name']).strip('`')
        matched = False
        for key, column, local, ref_table, ref_column, delete, update in rows:
            if key.casefold() != name.casefold() and column not in columns:
                continue
            if (sum(row[0] == key for row in rows) != 1 or column not in columns or not local
                    or (ref_table, ref_column) != expected
                    or not {delete, update} <= {'RESTRICT', 'NO ACTION'}):
                raise MigrationRecoveryError(f'Foreign key definition differs: {table}.{key}')
            matched = True
        return matched

    def _verified_index(self, parts, *, unique):
        columns = parts.get('columns')
        if (not isinstance(columns, Columns) or parts.get('extra') or parts.get('condition')
                or getattr(columns, 'opclasses', None)):
            return False
        table = parts['table'].table
        name = str(parts['name']).strip('`')
        with self.connection.cursor() as cursor:
            cursor.execute(f'SHOW INDEX FROM {self.quote_name(table)}')
            names = [col[0].lower() for col in cursor.description]
            matching = [dict(zip(names, row)) for row in cursor.fetchall() if row[2].casefold() == name.casefold()]
        if not matching:
            return False
        suffixes = columns.col_suffixes
        expected = [(column, 'D' if i < len(suffixes) and suffixes[i] == 'DESC' else 'A')
                    for i, column in enumerate(columns.columns)]
        matching.sort(key=lambda row: row['seq_in_index'])
        if ([(row['column_name'], row['collation']) for row in matching] == expected
                and all(row['non_unique'] == int(not unique) and row['sub_part'] is None
                        and row['index_type'] == 'BTREE' and row.get('visible', 'YES') == 'YES'
                        and row.get('ignored', 'NO') == 'NO' for row in matching)):
            return True
        raise MigrationRecoveryError(f'Index definition differs: {table}.{name}')


@contextmanager
def recovery_schema_editor(connection):
    from apps.system.migration_checkpoint import _fingerprint

    executor = MigrationExecutor(connection)
    loader = executor.loader
    targets = loader.graph.leaf_nodes()
    pending = {migration for migration, backwards in executor.migration_plan(targets) if not backwards}
    operations = [(migration, index, operation)
                  for migration, _ in executor.migration_plan(targets, clean_start=True) if migration in pending
                  for index, operation in enumerate(migration.operations)]
    forward = [(migration.app_label, operation) for migration, _, operation in operations]
    asset_link_pending = any(
        str(migration) == ASSET_LINK_STEP[0] and index == ASSET_LINK_STEP[1]
        and _fingerprint(migration) == ASSET_LINK_STEP[2]
        for migration, index, _ in operations
    )
    future = {(migration.app_label, migration.name, index): position + 1
              for position, (migration, index, operation) in enumerate(operations)}
    target_models = {model._meta.db_table: model for model in loader.project_state().apps.get_models(include_auto_created=True)}
    target_fields = {
        (model._meta.db_table, field.column): field
        for model in target_models.values()
        for field in model._meta.local_fields if field.column
    }
    # The connection wrapper is thread-local. Restore it even on migration failure.
    original = connection.SchemaEditorClass
    editor = type('ConfiguredRecoverySchemaEditor', (RecoverySchemaEditor,), {
        'target_fields': target_fields, 'target_models': target_models,
        'future_operations': future, 'forward_operations': forward, 'asset_link_pending': asset_link_pending,
    })
    connection.SchemaEditorClass = editor
    try:
        yield
    finally:
        connection.SchemaEditorClass = original
