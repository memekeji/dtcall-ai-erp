import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.http import Http404
from django.test import RequestFactory, TestCase, SimpleTestCase
from django.urls import reverse, resolve
from django.utils import timezone

from apps.system.models import AssetRepair, DocumentCategory, MeetingReservation, Seal, SealApplication, Vehicle, VehicleMaintenance
from apps.oa.models import MeetingRoom
from apps.system.views.admin_office_views import (
    DocumentCategoryCreateView, MeetingReservationUpdateView,
    MeetingReservationApproveView, MeetingReservationRejectView,
    SealApplicationApproveView, SealApplicationRejectView,
    AssetRepairCompleteView, VehicleMaintenanceCreateView,
)


class NativeSystemEndpointTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='system-native-user', password='test')
        self.other = get_user_model().objects.create_user(username='system-native-other', password='test')
        self.factory = RequestFactory()

    def request(self, route, data):
        request = self.factory.post(reverse(route), data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = self.user
        request.session = {}
        request._messages = FallbackStorage(request)
        return request

    def test_original_form_creation_returns_json_and_uses_form_validation(self):
        route = 'system:admin_office:document_category_create'
        response = DocumentCategoryCreateView.as_view()(self.request(route, {'name': '测试分类', 'code': 'MCPTEST'}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)['code'], 0)
        self.assertTrue(DocumentCategory.objects.filter(code='MCPTEST').exists())
        invalid = DocumentCategoryCreateView.as_view()(self.request(route, {'name': '无效分类', 'code': 'BAD-!'}))
        self.assertEqual(json.loads(invalid.content)['code'], 400)
        self.assertFalse(DocumentCategory.objects.filter(code='BAD-!').exists())

    def test_reservation_update_reuses_owner_scope(self):
        room = MeetingRoom.objects.create(name='会议室', code='MCPROOM', capacity=10)
        reservation = MeetingReservation.objects.create(
            meeting_room=room, title='其他用户预约', organizer=self.other,
            start_time=timezone.now() + timedelta(days=1), end_time=timezone.now() + timedelta(days=1, hours=1),
        )
        request = self.factory.post('/system/admin_office/meeting_reservation/update/', {}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = self.user
        with self.assertRaises(Http404):
            MeetingReservationUpdateView.as_view()(request, pk=reservation.pk)

    def test_approval_checks_permission_and_preserves_final_state(self):
        from django.core.exceptions import PermissionDenied
        seal = Seal.objects.create(name='公章', seal_type='company', keeper=self.user)
        application = SealApplication.objects.create(
            seal=seal, applicant=self.other, purpose='测试用印权限与终态校验',
            document_title='合同', use_date=timezone.now().date(), status='used',
        )
        request = self.factory.post('/system/admin_office/seal_application/approve/', {}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = self.user
        with self.assertRaises(PermissionDenied):
            SealApplicationApproveView.as_view()(request, pk=application.pk)
        self.user.is_superuser = True
        result = SealApplicationApproveView.as_view()(request, pk=application.pk)
        self.assertEqual(result.status_code, 400)
        application.refresh_from_db()
        self.assertEqual(application.status, 'used')

    def test_vehicle_maintenance_binds_logged_in_operator(self):
        vehicle = Vehicle.objects.create(
            license_plate='MCP123', brand='Test', model='Test', color='white', engine_number='MCPENG',
            frame_number='MCPFRAME', purchase_date='2026-01-01', purchase_price=100,
        )
        route = 'system:admin_office:vehicle_maintenance_create'
        response = VehicleMaintenanceCreateView.as_view()(self.request(route, {
            'vehicle': vehicle.pk, 'maintenance_type': 'maintain', 'maintenance_date': '2026-11-16',
            'mileage': 100, 'cost': 20, 'service_provider': '服务商', 'description': '例行保养',
        }))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(VehicleMaintenance.objects.get().operator_id, self.user.pk)

    def test_workflow_actions_return_persisted_native_results(self):
        self.user.is_superuser = True
        room = MeetingRoom.objects.create(name='审批会议室', code='MCPAPPROVAL', capacity=10)
        seal = Seal.objects.create(name='审批公章', seal_type='company', keeper=self.user)
        for view, model, fields, expected in [
            (MeetingReservationApproveView, MeetingReservation, {'meeting_room': room, 'title': '批准预约',
             'organizer': self.other, 'start_time': timezone.now(), 'end_time': timezone.now() + timedelta(hours=1)}, 'approved'),
            (MeetingReservationRejectView, MeetingReservation, {'meeting_room': room, 'title': '拒绝预约',
             'organizer': self.other, 'start_time': timezone.now(), 'end_time': timezone.now() + timedelta(hours=1)}, 'rejected'),
            (SealApplicationApproveView, SealApplication, {'seal': seal, 'applicant': self.other, 'purpose': '批准用印',
             'document_title': '合同', 'use_date': timezone.now().date()}, 'approved'),
            (SealApplicationRejectView, SealApplication, {'seal': seal, 'applicant': self.other, 'purpose': '拒绝用印',
             'document_title': '合同', 'use_date': timezone.now().date()}, 'rejected'),
            (AssetRepairCompleteView, AssetRepair, {'fault_description': '测试报修', 'reporter': self.other}, 'completed'),
        ]:
            with self.subTest(view=view.__name__):
                instance = model.objects.create(**fields)
                request = self.request('system:admin_office:document_category_create', {})
                response = view.as_view()(request, pk=instance.pk)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(json.loads(response.content)['code'], 0)
                instance.refresh_from_db()
                self.assertEqual(instance.status, expected)
                if isinstance(instance, SealApplication):
                    self.assertEqual(instance.approver_id, self.user.pk)
                    self.assertIsNotNone(instance.approve_time)
                if isinstance(instance, AssetRepair):
                    self.assertIsNotNone(instance.complete_time)


class NativeSystemCatalogueTests(SimpleTestCase):
    def test_operations_resolve_to_the_original_controller_and_strict_forms(self):
        from apps.ai.services.native_system import OPERATIONS
        for name, spec in OPERATIONS.items():
            with self.subTest(operation=name):
                kwargs = {'pk': 1} if spec['path_schema']['properties'] else {}
                match = resolve(reverse(spec['route'], kwargs=kwargs))
                view_class = match.func.view_class
                self.assertTrue(callable(getattr(view_class, spec['method'].lower(), None)))
                self.assertFalse(spec['input_schema']['additionalProperties'])
                self.assertFalse(spec['path_schema']['additionalProperties'])
                if spec.get('form_class'):
                    self.assertEqual(set(spec['input_schema']['properties']), set(spec['form_class'].base_fields))
                if name.endswith('.update'):
                    self.assertEqual(spec['input_schema']['required'], [])
