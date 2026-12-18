from django.core.management.base import BaseCommand, CommandError

from apps.system.schema_startup import prepare_schema


class Command(BaseCommand):
    help = '备份已有数据库，执行待应用迁移并记录结构版本'

    def add_arguments(self, parser):
        parser.add_argument('--startup', action='store_true')
        parser.add_argument('--check', action='store_true', help='只检查迁移计划和结构版本，不修改数据库')

    def handle(self, *args, **options):
        if options['check']:
            if options['startup']:
                raise CommandError('--check 不能与 --startup 同时使用')
            prepare_schema(apply=False)
            self.stdout.write(self.style.SUCCESS('数据库迁移与结构版本检查通过'))
            return
        if options['startup']:
            from apps.system.database_setup import initialize_database_on_startup
            initialize_database_on_startup()
        else:
            prepare_schema()
