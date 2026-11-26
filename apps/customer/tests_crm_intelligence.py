from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.crm.models import OpportunityStage, SalesPipeline
from apps.customer.crm.services import create_opportunity
from apps.customer.models import Customer
from apps.department.models import Department


User = get_user_model()


class CRMIntelligenceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='intel-owner', password='password')
        self.other = User.objects.create_user(username='intel-other', password='password')
        department = Department.objects.create(name='智能销售部')
        customer = Customer.objects.create(name='智能可见客户', belong_uid=self.owner.id)
        hidden = Customer.objects.create(name='智能隐藏客户', belong_uid=self.other.id)
        pipeline = SalesPipeline.objects.create(code='intelligence', name='智能流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='discovery', name='发现', sort_order=1, probability=Decimal('20')
        )
        self.opportunity = create_opportunity(
            customer=customer, pipeline=pipeline, stage=stage, owner=self.owner,
            department=department, name='可见大额商机', amount=Decimal('200000'), actor=self.owner,
        )
        create_opportunity(
            customer=hidden, pipeline=pipeline, stage=stage, owner=self.other,
            department=department, name='隐藏大额商机', amount=Decimal('900000'), actor=self.other,
        )

    def test_opportunity_explanation_separates_fact_inference_and_unknown(self):
        from apps.customer.crm.intelligence import explain_opportunity

        result = explain_opportunity(self.opportunity)
        self.assertTrue(result['facts'])
        self.assertTrue(result['inferences'])
        self.assertTrue(result['unknowns'])
        self.assertTrue(all(item.get('evidence') for item in result['inferences']))
        self.assertTrue(result['next_best_actions'])

    def test_guarded_query_plan_is_scoped_bounded_and_has_no_sql(self):
        from apps.customer.crm.intelligence import compile_query_plan, execute_query_plan

        plan = compile_query_plan('查询金额大于100000的商机')
        result = execute_query_plan(self.owner, plan)
        self.assertEqual(result['count'], 1)
        self.assertEqual(result['rows'][0]['name'], '可见大额商机')
        self.assertLessEqual(plan['limit'], 100)
        self.assertNotIn('sql', plan)

    def test_arbitrary_sql_and_unknown_fields_are_rejected(self):
        from apps.customer.crm.intelligence import IntelligenceQueryError, compile_query_plan, execute_query_plan

        with self.assertRaises(IntelligenceQueryError):
            compile_query_plan('select * from crm_opportunity')
        with self.assertRaises(IntelligenceQueryError):
            execute_query_plan(self.owner, {'resource': 'opportunity', 'filters': {'password': 'x'}})

    def test_malformed_model_output_degrades_to_rule_explanation(self):
        from apps.customer.crm.intelligence import explain_opportunity

        result = explain_opportunity(self.opportunity, model_output='not-json')
        self.assertEqual(result['source'], 'rule_fallback')
