from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.customer.credit_control import validate_order_credit
from apps.customer.models import Customer, CustomerCreditProfile
from apps.finance.models import AccountsReceivable


class CustomerCreditControlTests(TestCase):
    def test_overdue_receivable_blocks_fulfillment_without_credit_profile(self):
        customer = Customer.objects.create(name='未配置授信的逾期客户')
        AccountsReceivable.objects.create(
            code='AR-OVERDUE-NO-PROFILE', customer_id=customer.id, order_id=1,
            amount=Decimal('10'), received_amount=Decimal('0'), status='overdue',
        )

        with self.assertRaisesRegex(ValidationError, '存在逾期应收'):
            validate_order_credit(customer, Decimal('1'))

    def test_credit_limit_and_overdue_receivable_block_new_fulfillment(self):
        customer = Customer.objects.create(name='授信客户')
        profile = CustomerCreditProfile.objects.create(customer=customer, credit_limit=Decimal('100'))
        self.assertEqual(profile.remaining_limit(), Decimal('100'))
        AccountsReceivable.objects.create(
            code='AR-CREDIT', customer_id=customer.id, order_id=1,
            amount=Decimal('80'), received_amount=Decimal('20'), status='partial',
        )
        self.assertEqual(profile.remaining_limit(), Decimal('40'))
        with self.assertRaisesRegex(ValidationError, '授信额度不足'):
            validate_order_credit(customer, Decimal('41'))

    def test_overdue_receivable_is_reported_separately(self):
        customer = Customer.objects.create(name='逾期客户')
        CustomerCreditProfile.objects.create(customer=customer, credit_limit=Decimal('1000'))
        AccountsReceivable.objects.create(
            code='AR-OVERDUE', customer_id=customer.id, order_id=1,
            amount=Decimal('10'), received_amount=Decimal('0'), status='overdue',
        )
        with self.assertRaisesRegex(ValidationError, '存在逾期应收'):
            validate_order_credit(customer, Decimal('1'))
