from importlib import import_module

from django.test import SimpleTestCase


customer_name_migration = import_module(
    'apps.customer.migrations.0011_customer_name_unique'
)


class CustomerNameUniqueMigrationTests(SimpleTestCase):
    def test_duplicate_name_suffix_is_deterministic(self):
        used_names = {'小兵', '小兵（历史重复-14）'}

        result = customer_name_migration._duplicate_customer_name(
            '小兵', 14, used_names
        )

        self.assertEqual(result, '小兵（历史重复-14-1）')

    def test_duplicate_name_suffix_respects_database_length(self):
        result = customer_name_migration._duplicate_customer_name(
            '客户' * 200, 27, set()
        )

        self.assertLessEqual(len(result), 255)
        self.assertTrue(result.endswith('（历史重复-27）'))
