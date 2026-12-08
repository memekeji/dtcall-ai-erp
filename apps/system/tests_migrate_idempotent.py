from datetime import date
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import MagicMock, call, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.backends.ddl_references import Columns, Statement, Table
from django.db.backends.mysql.schema import DatabaseSchemaEditor
from django.db import connection, models
from django.db.migrations import AddField, AlterField, CreateModel, Migration, RemoveField, RenameField, RunPython
from django.db.migrations.recorder import MigrationRecorder
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone

from apps.system.migration_recovery import MigrationRecoveryError, RecoverySchemaEditor, recovery_schema_editor


class MigrationRecoveryTests(SimpleTestCase):
    def test_data_migrations_use_checkpoint_without_changing_original_operation(self):
        from apps.system.migration_checkpoint import CheckpointedMigrate

        migrate = CheckpointedMigrate(self.connection)
        migrate.verbosity = 0
        migration = Migration('0001_arbitrary', 'future_app')
        operation = RunPython(RunPython.noop, atomic=True)
        migration.operations = [operation]
        with patch.object(migrate, '_validate_receipts'), patch.object(migrate, 'run_checkpointed') as run:
            migrate.migration_progress_callback('apply_start', migration)
            migration.operations[0].database_forwards('future_app', self.editor, None, None)
            run.assert_called_once()
        self.assertTrue(operation.atomic)
        self.assertFalse(migration.operations[0].atomic)

    def test_unknown_checkpoint_stops_before_any_migration_operation(self):
        from apps.system.migration_checkpoint import CheckpointedMigrate

        migrate = CheckpointedMigrate(self.connection)
        migrate.verbosity = 0
        migration = Migration('0001_arbitrary', 'future_app')
        operation = RunPython(RunPython.noop)
        migration.operations = [operation]
        for receipt, message in [((0, 'different', 1), 'definition changed'), ((0, 'different', 0), 'Cannot prove')]:
            with patch.object(migrate, '_ensure_journal'), patch.object(migrate, '_query', return_value=[receipt]):
                with self.assertRaisesMessage(MigrationRecoveryError, message):
                    migrate.migration_progress_callback('apply_start', migration)
            self.assertIs(migration.operations[0], operation)

    def setUp(self):
        self.connection = MagicMock(mysql_is_mariadb=False)
        self.editor = RecoverySchemaEditor(self.connection, atomic=False)
        self.editor.target_fields = {}
        self.cursor = self.connection.cursor.return_value.__enter__.return_value

    def test_missing_historical_column_requires_a_proven_removal(self):
        from django.db.migrations.state import ProjectState

        creation = CreateModel('Schedule', [('id', models.AutoField(primary_key=True)),
                                            ('obsolete', models.BooleanField(default=True))])
        migration = Migration('0001_initial', 'example')
        migration.operations = [creation]
        state = migration.mutate_state(ProjectState())
        model = state.apps.get_model('example', 'Schedule')
        field = model._meta.get_field('obsolete')
        following = [('example', AddField('unrelated', 'value', models.IntegerField(null=True))),
                     ('example', RemoveField('schedule', 'obsolete'))]
        self.editor.pending_operations = following
        self.assertTrue(self.editor._removed_later(model, field))
        for blocker in [('example', RunPython(RunPython.noop)),
                        ('example', AlterField('schedule', 'obsolete', models.BooleanField(null=True))),
                        ('other', AddField('job', 'ref', models.ForeignKey('example.Schedule', to_field='obsolete', on_delete=models.CASCADE)))]:
            self.editor.pending_operations = [blocker, *following]
            self.assertFalse(self.editor._removed_later(model, field))
        self.editor.pending_operations = []
        self.assertFalse(self.editor._removed_later(model, field))
        self.editor.pending_operations = following
        self.editor.target_fields[model._meta.db_table, field.column] = field
        self.assertFalse(self.editor._removed_later(model, field))

    def test_future_nonnull_json_column_can_wait_for_its_add_field(self):
        field = models.JSONField(default=dict)
        field.set_attributes_from_name('summary')
        self.connection.data_types = {'JSONField': 'json'}
        row = ('summary', 'json', None, 'YES', '', "json_object()", 'DEFAULT_GENERATED')
        self.editor._verify_column('sample', field, row, {}, pending_add=True)
        self.connection.cursor.assert_not_called()
        with self.assertRaisesMessage(MigrationRecoveryError, 'sample.summary'):
            self.editor._verify_column('sample', field, row[:1] + ('longtext',) + row[2:], {}, pending_add=True)

    def test_future_rename_requires_equivalent_field_and_no_opaque_operation(self):
        from django.db.migrations.state import ProjectState

        state = ProjectState()
        CreateModel('Sample', [('active', models.BooleanField(default=True))]).state_forwards('example', state)
        model = state.apps.get_model('example', 'Sample')
        original = model._meta.get_field('active')
        rename = RenameField('sample', 'active', 'is_active')
        rename.state_forwards('example', state)
        final = state.apps.get_model('example', 'Sample')._meta.get_field('is_active')
        self.editor.target_fields[model._meta.db_table, final.column] = final
        self.editor.pending_operations = [('example', rename)]
        self.assertIs(self.editor._renamed_later(model, original), final)
        self.editor.pending_operations = [('example', RunPython(RunPython.noop)), ('example', rename)]
        self.assertIsNone(self.editor._renamed_later(model, original))
        self.editor.pending_operations = [('example', rename)]
        final.null = True
        self.assertIsNone(self.editor._renamed_later(model, original))

    def test_decimal_type_alias_allows_recovery_but_not_precision_change(self):
        field = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
        field.set_attributes_from_name('subtotal')
        self.connection.data_types = {'DecimalField': 'numeric(%(max_digits)s, %(decimal_places)s)'}
        row = ('subtotal', 'decimal(15,2)', None, 'NO', '', '0.00', '')
        self.editor._verify_column('sample', field, row, {}, pending_add=True)
        for column_type, extra in [('decimal(15,3)', ''), ('decimal(15,2) unsigned', ''),
                                   ('decimal(15,2)', 'STORED GENERATED')]:
            with self.assertRaisesMessage(MigrationRecoveryError, 'sample.subtotal'):
                self.editor._verify_column('sample', field, row[:1] + (column_type,) + row[2:6] + (extra,), {}, pending_add=True)

    def test_double_precision_alias_does_not_accept_other_float_types(self):
        field = models.FloatField()
        field.set_attributes_from_name('score')
        self.connection.data_types = {'FloatField': 'double precision'}
        row = ('score', 'double', None, 'NO', '', None, '')
        self.editor._verify_column('sample', field, row, {})
        for different in ('float', 'double unsigned', 'double(8,2)'):
            with self.subTest(different=different), self.assertRaises(MigrationRecoveryError):
                self.editor._verify_column('sample', field, row[:1] + (different,) + row[2:], {})

    def test_finishing_interrupted_add_only_backfills_null_rows(self):
        self.connection.ops.quote_name.side_effect = lambda name: f'`{name}`'
        field = models.JSONField(default=dict)
        field.set_attributes_from_name('summary')
        model = SimpleNamespace(_meta=SimpleNamespace(db_table='sample'))
        row = ('summary', 'json', None, 'YES', '', 'json_object()', 'DEFAULT_GENERATED', '', '')
        with patch.object(self.editor, 'execute') as execute, \
                patch.object(self.editor, 'column_sql', return_value=('json NOT NULL', [])), \
                patch.object(self.editor, 'effective_default', return_value='{}'):
            self.connection.sql_mode = set()
            with self.assertRaisesMessage(MigrationRecoveryError, 'Strict SQL mode'):
                self.editor._finish_added_column(model, field, row)
            execute.assert_not_called()
            self.connection.sql_mode = {'STRICT_TRANS_TABLES'}
            self.editor._finish_added_column(model, field, row)
            self.assertEqual(execute.call_args_list, [
                call('UPDATE `sample` SET `summary` = %s WHERE `summary` IS NULL', ['{}']),
                call('ALTER TABLE `sample` MODIFY COLUMN `summary` json NOT NULL', None),
            ])

    @patch.object(DatabaseSchemaEditor, 'execute')
    def test_index_is_reused_only_when_its_definition_matches(self, execute):
        parts = ['table', 'non_unique', 'key_name', 'seq_in_index', 'column_name', 'collation',
                 'cardinality', 'sub_part', 'packed', 'null', 'index_type', 'visible']
        self.cursor.description = [(name,) for name in parts]
        row = ('sample', 1, 'sample_index', 1, 'value', 'A', 0, None, None, 'YES', 'BTREE', 'YES')
        index = Statement(self.editor.sql_create_index, table=Table('sample', self.editor.quote_name),
                          name='`sample_index`', columns=Columns('sample', ['value'], self.editor.quote_name),
                          extra='')
        self.cursor.fetchall.return_value = [row]
        self.editor.execute(index)
        execute.assert_not_called()
        self.cursor.fetchall.return_value = [row[:-1] + ('NO',)]
        with self.assertRaisesMessage(MigrationRecoveryError, 'sample.sample_index'):
            self.editor.execute(index)
        self.cursor.fetchall.return_value = []
        self.editor.execute(index)
        execute.assert_called_once_with(index, ())

    @patch.object(DatabaseSchemaEditor, 'execute')
    def test_raw_operations_are_not_intercepted(self, execute):
        self.editor.execute('UPDATE sample SET value=value+1')
        self.connection.cursor.assert_not_called()
        execute.assert_called_once_with('UPDATE sample SET value=value+1', ())

    @patch.object(DatabaseSchemaEditor, 'execute')
    def test_existing_check_must_be_enforced_and_equivalent(self, execute):
        sql = Statement(self.editor.sql_create_check, table=Table('sample', self.editor.quote_name),
                        name='`positive_value`', check='`value` >= 0')
        self.cursor.fetchall.return_value = [('((`value` >= 0))', 'YES')]
        self.editor.execute(sql)
        with patch.object(self.editor, '_canonical_check_matches', return_value=False) as canonical:
            for row in [('(`value` >= 0)', 'NO'), ('(`value` > 0)', 'YES')]:
                self.cursor.fetchall.return_value = [row]
                with self.assertRaisesMessage(MigrationRecoveryError, 'sample.positive_value'):
                    self.editor.execute(sql)
            canonical.assert_called_once_with('sample', 'positive_value', '`value` >= 0')
        execute.assert_not_called()

    def test_existing_check_uses_database_canonical_form(self):
        self.connection.in_atomic_block = False
        with patch.object(self.editor, 'quote_name', side_effect=lambda name: f'`{name}`'):
            self.cursor.fetchone.side_effect = [
                ('sample', "CREATE TABLE `sample` (`kind` varchar(20), CONSTRAINT `kind_valid` CHECK ((`kind` in (_utf8mb4'a',_utf8mb4'b'))))"),
                ('probe', "CREATE TEMPORARY TABLE `probe` (`kind` varchar(20), CONSTRAINT `dtcall_check_expected` CHECK ((`kind` in (_utf8mb4'a',_utf8mb4'b'))))"),
            ]
            self.assertTrue(self.editor._canonical_check_matches('sample', 'kind_valid', "`kind` IN ('a', 'b')"))
        commands = [args[0] for args, kwargs in self.cursor.execute.call_args_list]
        self.assertTrue(commands[1].startswith('CREATE TEMPORARY TABLE '))
        self.assertTrue(commands[-1].startswith('DROP TEMPORARY TABLE '))
        self.assertNotIn('ALTER TABLE `sample`', '\n'.join(commands))

    def test_wider_column_must_match_later_schema(self):
        def field(width):
            return SimpleNamespace(column='value', null=False, primary_key=False, unique=False,
                                   is_relation=False, db_collation=None, has_db_default=lambda: False,
                                   db_type=lambda connection: f'varchar({width})')

        row = ('value', 'varchar(100)', None, 'NO', '', None, '')
        with self.assertRaisesMessage(MigrationRecoveryError, 'sample.value'):
            self.editor._verify_column('sample', field(50), row, {}, allow_wider=True)
        self.editor.target_fields['sample', 'value'] = field(100)
        self.editor._verify_column('sample', field(50), row, {}, allow_wider=True)
        with self.assertRaisesMessage(MigrationRecoveryError, 'sample.value'):
            self.editor._verify_column('sample', field(50), row[:3] + ('YES',) + row[4:], {}, allow_wider=True)

    @patch('apps.system.migration_recovery.MigrationExecutor')
    def test_editor_scope_is_restored_when_migration_fails(self, executor):
        original = self.connection.SchemaEditorClass
        with self.assertRaises(RuntimeError):
            with recovery_schema_editor(self.connection):
                self.assertTrue(issubclass(self.connection.SchemaEditorClass, RecoverySchemaEditor))
                raise RuntimeError('migration failed')
        self.assertIs(self.connection.SchemaEditorClass, original)


class WorkforceMenuMigrationTests(TestCase):
    def test_moves_and_restores_menu_on_renamed_table(self):
        from apps.user.models import Menu, SystemModule

        migration = import_module('apps.system.migrations.0010_workforce_hr_menus')
        old_module = SystemModule.objects.create(name='旧菜单模块', code='audit-old-menu')
        new_module = SystemModule.objects.create(name='新菜单模块', code='audit-new-menu')
        source, _ = Menu.objects.update_or_create(pk=1162, defaults={'module': old_module})
        target, _ = Menu.objects.update_or_create(pk=1107, defaults={'module': new_module})
        child, _ = Menu.objects.update_or_create(pk=12571, defaults={'pid': source, 'module': old_module})
        unrelated = Menu.objects.create(pid=source, module=old_module)
        editor = connection.schema_editor()

        migration.forward(None, editor)
        child.refresh_from_db()
        unrelated.refresh_from_db()
        self.assertEqual((child.pid_id, child.module_id), (target.pk, new_module.pk))
        self.assertEqual((unrelated.pid_id, unrelated.module_id), (source.pk, old_module.pk))

        migration.backward(None, editor)
        child.refresh_from_db()
        self.assertEqual((child.pid_id, child.module_id), (source.pk, old_module.pk))


@skipUnless(connection.vendor == 'mysql', 'Requires a MySQL test database')
class MySQLMigrationHistoryRecoveryTests(TransactionTestCase):
    def test_table_rename_reuses_verified_target_only_when_old_table_is_unused(self):
        from django.db.migrations.state import ProjectState

        state = ProjectState()
        CreateModel('RenameProbe', [('id', models.AutoField(primary_key=True))],
                    options={'db_table': 'dtcall_rename_target'}).state_forwards('test', state)
        model = state.apps.get_model('test', 'RenameProbe')
        old, target, child = 'dtcall_rename_old', 'dtcall_rename_target', 'dtcall_rename_child'
        with connection.cursor() as cursor:
            for table in (old, target):
                cursor.execute(f'CREATE TABLE {table} (id INT NOT NULL AUTO_INCREMENT PRIMARY KEY) ENGINE=InnoDB')
            cursor.execute(f'INSERT INTO {target} (id) VALUES (17)')
            try:
                cursor.execute(f'INSERT INTO {old} (id) VALUES (27)')
                with self.assertRaisesMessage(MigrationRecoveryError, 'hide existing rows'), RecoverySchemaEditor(connection) as editor:
                    editor.alter_db_table(model, old, target)
                cursor.execute(f'DELETE FROM {old} WHERE id=27')
                cursor.execute(f'CREATE TABLE {child} (id INT PRIMARY KEY, old_id INT, FOREIGN KEY (old_id) REFERENCES {old}(id)) ENGINE=InnoDB')
                try:
                    with self.assertRaisesMessage(MigrationRecoveryError, 'references to the old table'), RecoverySchemaEditor(connection) as editor:
                        editor.alter_db_table(model, old, target)
                finally:
                    cursor.execute(f'DROP TABLE {child}')
                with RecoverySchemaEditor(connection) as editor:
                    editor.target_fields = {}
                    editor.alter_db_table(model, old, target)
                cursor.execute(f'SELECT id FROM {target}')
                self.assertEqual(cursor.fetchall(), ((17,),))
                cursor.execute(f'SELECT count(*) FROM {old}')
                self.assertEqual(cursor.fetchone(), (0,))
            finally:
                for table in (old, target):
                    cursor.execute(f'DROP TABLE {table}')

    def test_finance_history_replay_requires_existing_links_and_preserves_asset_values(self):
        from django.db.migrations.executor import MigrationExecutor

        from apps.finance.models import FixedAsset
        from apps.system.migration_checkpoint import CheckpointedMigrate, TABLE
        from apps.system.migration_recovery import ASSET_LEGACY_COLUMNS, ASSET_LINK_STEP
        from apps.system.models import Asset
        from apps.system.schema_startup import migration_state

        asset = Asset.objects.create(asset_number='FA-test', name='Asset', purchase_date=date(2020, 1, 1),
                                     purchase_price=Decimal('783.45'))
        record = FixedAsset.objects.create(status='paused', accumulated_depreciation=Decimal('18.35'),
                                           remark='Keep finance evidence')
        editor = RecoverySchemaEditor(connection)
        table = FixedAsset._meta.db_table
        target = Asset._meta.db_table
        [fk] = [name for name, key in editor._constraints(table).items()
                if key['columns'] == ['asset_id'] and key['foreign_key'] == (target, 'id')]
        quoted_fk = editor.quote_name(fk)
        drop_fk = f'ALTER TABLE {table} DROP FOREIGN KEY {quoted_fk}'
        add_fk = f'ALTER TABLE {table} ADD CONSTRAINT {quoted_fk} FOREIGN KEY (asset_id) REFERENCES {target} (id)'
        editor.execute(drop_fk)

        def restore_test_schema():
            if not any(key['foreign_key'] == (target, 'id') and key['columns'] == ['asset_id']
                       for key in editor._constraints(table).values()):
                FixedAsset.objects.filter(pk=record.pk).update(asset=None)
                editor.execute(add_fk)

        self.addCleanup(restore_test_schema)
        recorder = MigrationRecorder(connection)
        origin = ('finance', '0003_costallocation_financialperiodclose_financialreport_and_more')
        affected = MigrationExecutor(connection).loader.graph.backwards_plan(origin)
        self.addCleanup(lambda: [recorder.migration_qs.get_or_create(app=app, name=name) for app, name in affected])
        for app, name in affected:
            recorder.record_unapplied(app, name)

        runner = CheckpointedMigrate(connection)
        runner._ensure_journal()
        self.addCleanup(runner._query, f'DELETE FROM {TABLE} WHERE migration=%s', [ASSET_LINK_STEP[0]])
        runner._query(f'INSERT INTO {TABLE} (migration, step, fingerprint, completed) VALUES (%s,%s,%s,0)',
                      ASSET_LINK_STEP)
        with self.assertRaisesMessage(CommandError, 'contains unlinked assets'):
            call_command('migrate_idempotent', interactive=False, verbosity=0)
        self.assertFalse(recorder.migration_qs.filter(app=origin[0], name=origin[1]).exists())
        record.refresh_from_db()
        self.assertIsNone(record.asset_id)
        self.assertEqual(record.accumulated_depreciation, Decimal('18.35'))
        self.assertEqual(runner._query(f'SELECT completed FROM {TABLE} WHERE migration=%s',
                                       [ASSET_LINK_STEP[0]], fetch=True), (0,))

        FixedAsset.objects.filter(pk=record.pk).update(asset_id=asset.pk + 1)
        with self.assertRaisesMessage(CommandError, 'contains unlinked assets'):
            call_command('migrate_idempotent', interactive=False, verbosity=0)
        record.refresh_from_db()
        self.assertEqual(record.asset_id, asset.pk + 1)
        self.assertFalse(recorder.migration_qs.filter(app=origin[0], name=origin[1]).exists())

        FixedAsset.objects.filter(pk=record.pk).update(asset=asset)
        editor.execute(add_fk + ' ON DELETE CASCADE')
        try:
            with self.assertRaisesMessage(CommandError, 'Foreign key definition differs'):
                call_command('migrate_idempotent', interactive=False, verbosity=0)
            self.assertFalse(recorder.migration_qs.filter(app=origin[0], name=origin[1]).exists())
        finally:
            editor.execute(drop_fk)

        call_command('migrate_idempotent', interactive=False, verbosity=0)
        self.assertFalse(migration_state()[1])
        self.assertIsNone(runner._query(f'SELECT completed FROM {TABLE} WHERE migration=%s',
                                        [ASSET_LINK_STEP[0]], fetch=True))
        record.refresh_from_db()
        self.assertEqual((record.asset_id, record.status, record.accumulated_depreciation, record.remark),
                         (asset.pk, 'paused', Decimal('18.35'), 'Keep finance evidence'))
        self.assertFalse(ASSET_LEGACY_COLUMNS & editor._columns(table).keys())
        self.assertTrue(editor._verified_statement(editor._create_fk_sql(
            FixedAsset, FixedAsset._meta.get_field('asset'), '_fk_%(to_table)s_%(to_column)s',
        )))

    def test_crm_history_replay_preserves_renamed_fields_and_current_constraints(self):
        from django.db.migrations.executor import MigrationExecutor

        from apps.crm.models import AutomationRule, Competitor, QuoteLine
        from apps.system.schema_startup import migration_state

        rows = [Competitor.objects.create(name=f'History {value}', is_active=value) for value in (False, True)]
        AutomationRule.objects.bulk_create([
            AutomationRule(code='shared-rule', name='Rule', trigger_type='test', version=version)
            for version in (1, 2)
        ])
        recorder = MigrationRecorder(connection)
        affected = MigrationExecutor(connection).loader.graph.backwards_plan(('crm', '0001_initial'))
        self.addCleanup(lambda: [recorder.migration_qs.get_or_create(app=app, name=name) for app, name in affected])
        for app, name in affected:
            recorder.record_unapplied(app, name)

        call_command('migrate_idempotent', interactive=False, verbosity=0)

        self.assertFalse(migration_state()[1])
        self.assertEqual(list(Competitor.objects.filter(pk__in=[row.pk for row in rows]).order_by('pk')
                              .values_list('is_active', flat=True)), [False, True])
        self.assertEqual(list(AutomationRule.objects.filter(code='shared-rule').order_by('version')
                              .values_list('version', flat=True)), [1, 2])
        editor = RecoverySchemaEditor(connection)
        self.assertNotIn('active', editor._columns(Competitor._meta.db_table))
        constraint = next(obj for obj in QuoteLine._meta.constraints if obj.name == 'crm_quote_line_money_nonnegative')
        self.assertTrue(editor._verified_statement(constraint.create_sql(QuoteLine, editor)))

    def test_interrupted_evidence_hash_backfill_resumes_without_deleting_evidence(self):
        from django.db.migrations.executor import MigrationExecutor

        from apps.spider.models import EnterpriseProfile, FieldEvidence, SourceDocument
        from apps.system.migration_checkpoint import TABLE, CheckpointedMigrate, _fingerprint

        profile = EnterpriseProfile.objects.create(name='Resume evidence')
        document = SourceDocument.objects.create(source_key='test', source_url='https://example.com/test',
                                                 content_hash='resume-document', observed_at=timezone.now())
        rows = [FieldEvidence.objects.create(profile=profile, document=document, field_name='history',
                                             field_value=value, observed_at=timezone.now())
                for value in ('already hashed', '\u5f85\u6062\u590d\U0001f4dd ')]
        FieldEvidence.objects.filter(pk=rows[1].pk).update(field_value_hash='')

        name = '0003_remove_fieldevidence_spider_evidence_field_uniq_and_more'
        recorder = MigrationRecorder(connection)
        self.addCleanup(recorder.migration_qs.get_or_create, app='spider', name=name)
        recorder.record_unapplied('spider', name)
        with recovery_schema_editor(connection):
            runner = CheckpointedMigrate(connection)
            runner.verbosity = 0
            executor = MigrationExecutor(connection, runner.migration_progress_callback)
            migration = executor.loader.get_migration('spider', name)
            state = executor.loader.project_state([('spider', name)], at_end=False)
            runner._ensure_journal()
            self.addCleanup(runner._query, f'DELETE FROM {TABLE} WHERE migration=%s', [str(migration)])
            for step, completed in ((0, 1), (1, 1), (2, 0)):
                runner._query(f'INSERT INTO {TABLE} (migration, step, fingerprint, completed) VALUES (%s,%s,%s,%s)',
                              [str(migration), step, _fingerprint(migration), completed])

            def interrupt_on_receipt(execute, sql, params, many, context):
                result = execute(sql, params, many, context)
                if sql.startswith(f'UPDATE {TABLE}'):
                    raise RuntimeError('interrupted before commit')
                return result

            with connection.execute_wrapper(interrupt_on_receipt), self.assertRaisesMessage(RuntimeError, 'interrupted before commit'):
                executor.apply_migration(state, migration)
            self.assertEqual(FieldEvidence.objects.get(pk=rows[1].pk).field_value_hash, '')
            self.assertEqual(runner._query(f'SELECT completed FROM {TABLE} WHERE migration=%s AND step=2',
                                           [str(migration)], fetch=True), (0,))

            executor = MigrationExecutor(connection, runner.migration_progress_callback)
            migration = executor.loader.get_migration('spider', name)
            state = executor.loader.project_state([('spider', name)], at_end=False)
            executor.apply_migration(state, migration)
            self.assertIsNone(runner._query(f'SELECT step FROM {TABLE} WHERE migration=%s', [str(migration)], fetch=True))

        for row in rows:
            restored = FieldEvidence.objects.get(pk=row.pk)
            self.assertEqual(restored.field_value, row.field_value)
            self.assertEqual(restored.field_value_hash, row.field_value_hash)
        self.assertTrue(recorder.migration_qs.filter(app='spider', name=name).exists())

    def test_database_round_trips_django_column_type_map(self):
        fields = []
        for name in connection.data_types:
            field_class = getattr(models, name)
            if name == 'OneToOneField':
                field = field_class(get_user_model(), on_delete=models.CASCADE)
            elif name.endswith('AutoField'):
                field = field_class(primary_key=True)
            elif name == 'DecimalField':
                field = field_class(max_digits=15, decimal_places=2)
            elif name in ('CharField', 'FileField', 'FilePathField', 'SlugField'):
                field = field_class(max_length=48)
            else:
                field = field_class()
            field.set_attributes_from_name('sample')
            fields.append((name, field))

        editor = RecoverySchemaEditor(connection)
        with connection.cursor() as cursor:
            for name, field in fields:
                with self.subTest(field=name):
                    definition = field.db_type(connection)
                    key = ' PRIMARY KEY' if field.primary_key else ''
                    cursor.execute(f'CREATE TABLE dtcall_type_probe (sample {definition} NOT NULL{key})')
                    try:
                        row = editor._columns('dtcall_type_probe')['sample']
                        self.assertTrue(editor._matches_column(field, row), (definition, row[1:7]))
                    finally:
                        cursor.execute('DROP TABLE dtcall_type_probe')

    def test_clocked_schedule_survives_replay_of_historical_schema(self):
        from django_celery_beat.models import ClockedSchedule, PeriodicTask

        from apps.system.schema_startup import migration_state

        schedule = ClockedSchedule.objects.create(clocked_time=timezone.now())
        task = PeriodicTask.objects.create(name='history-recovery', task='tests.history_recovery',
                                           clocked=schedule, one_off=True, enabled=False)
        recorder = MigrationRecorder(connection)
        records = recorder.migration_qs.filter(app='django_celery_beat', name__gte='0011')
        original = list(records.order_by('name').values_list('name', flat=True))
        self.assertIn('0014_remove_clockedschedule_enabled', original)
        self.addCleanup(lambda: [recorder.migration_qs.get_or_create(app='django_celery_beat', name=name)
                                 for name in original])
        records.delete()
        self.assertTrue(migration_state()[1])

        call_command('migrate_idempotent', interactive=False, verbosity=0)
        self.assertFalse(migration_state()[1])
        self.assertEqual(list(records.order_by('name').values_list('name', flat=True)), original)
        task.refresh_from_db()
        schedule.refresh_from_db()
        self.assertEqual(task.clocked_id, schedule.pk)
        self.assertTrue(task.one_off)
        self.assertFalse(task.enabled)
        with connection.cursor() as cursor:
            columns = connection.introspection.get_table_description(cursor, ClockedSchedule._meta.db_table)
        self.assertNotIn('enabled', {column.name for column in columns})
