"""Resume verifiable MySQL DDL while keeping Django's normal migration runner."""

import logging
import re
from contextlib import contextmanager

import sqlparse
from sqlparse import tokens

from django.db.backends.ddl_references import Columns, Statement
from django.db.backends.mysql.schema import DatabaseSchemaEditor
from django.db.migrations.loader import MigrationLoader


logger = logging.getLogger(__name__)


class MigrationRecoveryError(RuntimeError):
    pass


def _column_type(value):
    value = value.lower().strip()
    value = re.sub(r'^(bigint|int|integer|smallint)\(\d+\)', r'\1', value)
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


class RecoverySchemaEditor(DatabaseSchemaEditor):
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

    def _matches_column(self, field, row):
        expected = field.db_type(self.connection).lower()
        suffix = ' auto_increment'
        return (
            _column_type(expected.removesuffix(suffix)) == _column_type(row[1])
            and (row[3] == 'YES') == field.null
            and row[6] == ('auto_increment' if expected.endswith(suffix) else '')
            and (row[5] is None or (self.connection.mysql_is_mariadb and field.null and row[5] == 'NULL'))
            and not field.has_db_default()
            and (not getattr(field, 'db_collation', None) or row[2] == field.db_collation)
        )

    def _verify_column(self, table, field, row, keys, *, allow_wider=False):
        latest = self.target_fields.get((table, field.column))
        width = re.fullmatch(r'varchar\((\d+)\)', field.db_type(self.connection))
        wider = re.fullmatch(r'varchar\((\d+)\)', row[1]) if width else None
        compatible = self._matches_column(field, row) or (
            allow_wider and wider and latest and int(wider[1]) > int(width[1])
            and field.null == latest.null and field.db_collation == latest.db_collation
            and self._matches_column(latest, row)
        )
        if not compatible:
            raise MigrationRecoveryError(f'Column type, nullability or default differs: {table}.{field.column} ({row[1]})')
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
        missing = fields.keys() - columns.keys()
        if missing:
            raise MigrationRecoveryError(f'Missing columns on existing table {table}: {", ".join(sorted(missing))}')
        for name, row in columns.items():
            field = fields.get(name) or self.target_fields.get((table, name))
            if field is None:
                raise MigrationRecoveryError(f'Unrecognized column on existing table: {table}.{name}')
            self._verify_column(table, field, row, keys, allow_wider=True)
        for constraint in model._meta.constraints:
            sql = constraint.create_sql(model, self)
            if sql is not None and not self._verified_statement(sql):
                # CREATE TABLE would have created inline constraints atomically.
                raise MigrationRecoveryError(f'Cannot verify existing table constraint: {table}.{constraint.name}')
        self.table_sql(model)  # Collect Django's deferred FKs and unique_together statements.
        self.deferred_sql.extend(self._model_indexes_sql(model))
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
        self._verify_column(table, field, column, self._constraints(table), allow_wider=True)
        if field.is_relation and field.db_constraint:
            self.deferred_sql.append(self._create_fk_sql(model, field, '_fk_%(to_table)s_%(to_column)s'))
        self.deferred_sql.extend(self._field_indexes_sql(model, field))
        logger.info('Reusing verified migration column: %s.%s', table, field.column)

    def remove_field(self, model, field):
        if (not self.collect_sql and not field.many_to_many and field.column
                and field.column not in self._columns(model._meta.db_table)):
            return
        return super().remove_field(model, field)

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

    def remove_constraint(self, model, constraint):
        if not self.collect_sql and constraint.name not in self._constraints(model._meta.db_table):
            return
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
        if len(rows) == 1 and rows[0][1] == 'YES' and _check_tokens(rows[0][0]) == _check_tokens(parts['check']):
            return True
        raise MigrationRecoveryError(f'Check constraint definition differs: {table}.{name}')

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
    target_fields = {
        (model._meta.db_table, field.column): field
        for model in MigrationLoader(connection).project_state().apps.get_models(include_auto_created=True)
        for field in model._meta.local_fields if field.column
    }
    # The connection wrapper is thread-local. Restore it even on migration failure.
    original = connection.SchemaEditorClass
    editor = type('ConfiguredRecoverySchemaEditor', (RecoverySchemaEditor,), {'target_fields': target_fields})
    connection.SchemaEditorClass = editor
    try:
        yield
    finally:
        connection.SchemaEditorClass = original
