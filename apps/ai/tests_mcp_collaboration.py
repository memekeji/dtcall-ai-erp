import json
from datetime import date, timedelta

from django.test import RequestFactory, TestCase, SimpleTestCase
from django.urls import resolve, reverse
from django.utils import timezone

from apps.disk.models import DiskFile, DiskFolder
from apps.department.models import Department
from apps.disk.views import FileShareCreateView, FolderCreateView, FolderDeleteView, FolderMoveView, FolderRenameView, FolderRestoreView, PersonalDiskView
from apps.project.models import Project
from apps.project.views import ProjectEditView
from apps.customer.models import Customer


class NativeCollaborationCatalogueTests(SimpleTestCase):
    def test_declared_operations_use_real_routes_and_strict_input(self):
        from apps.ai.services.native_collaboration import OPERATIONS

        for name, spec in OPERATIONS.items():
            with self.subTest(operation=name):
                path = reverse(spec['route'], kwargs={key: 1 for key in spec['path_schema']['properties']})
                match = resolve(path)
                view_class = getattr(match.func, 'view_class', None)
                self.assertIsNotNone(view_class)
                self.assertTrue(callable(getattr(view_class, spec['method'].lower(), None)))
                self.assertFalse(spec['input_schema']['additionalProperties'])
                self.assertFalse(spec['path_schema']['additionalProperties'])

    def test_unsafe_content_operations_are_explicitly_excluded(self):
        from apps.ai.services.native_collaboration import UNSUPPORTED_OPERATIONS

        self.assertIn('disk.file.upload', UNSUPPORTED_OPERATIONS)
        self.assertIn('disk.file.download', UNSUPPORTED_OPERATIONS)
        self.assertIn('project.document.write', UNSUPPORTED_OPERATIONS)


class NativeCollaborationEndpointTests(TestCase):
    def setUp(self):
        user_model = __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model()
        self.user = user_model.objects.create_user(username='collab-owner', password='test')
        self.other = user_model.objects.create_user(username='collab-other', password='test')
        self.department = Department.objects.create(name='AI协作测试部门', code='AI-COLLAB', status=1)
        self.user.did = self.department.pk
        self.user.save(update_fields=['did'])
        self.factory = RequestFactory()

    def ajax_post(self, path, data, user=None):
        request = self.factory.post(path, data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = user or self.user
        request.session = {}
        return request

    def test_personal_metadata_response_does_not_expose_file_path_or_content(self):
        DiskFile.objects.create(name='secret.txt', original_name='secret.txt', file_path='private/secret.txt',
                                file_size=9, owner=self.user, ai_content_text='do not expose')
        request = self.factory.get('/disk/personal/', {'page': 1, 'limit': 20}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = self.user
        response = PersonalDiskView.as_view()(request)
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertNotIn('file_path', payload['data']['files'][0])
        self.assertNotIn('ai_content_text', payload['data']['files'][0])

    def test_folder_move_rejects_descendant_and_foreign_target(self):
        parent = DiskFolder.objects.create(name='parent', owner=self.user)
        child = DiskFolder.objects.create(name='child', owner=self.user, parent=parent)
        foreign = DiskFolder.objects.create(name='foreign', owner=self.other)

        response = FolderMoveView.as_view()(self.ajax_post('/disk/folder/move/', {'target_folder_id': child.pk}), parent.pk)
        self.assertEqual(json.loads(response.content)['code'], 1)
        parent.refresh_from_db()
        self.assertIsNone(parent.parent_id)

        response = FolderMoveView.as_view()(self.ajax_post('/disk/folder/move/', {'target_folder_id': foreign.pk}), parent.pk)
        self.assertEqual(json.loads(response.content)['code'], 1)

    def test_folder_lifecycle_and_share_response_never_return_secret(self):
        response = FolderCreateView.as_view()(self.ajax_post('/disk/folder/create/', {'name': 'AI folder'}))
        self.assertEqual(json.loads(response.content)['code'], 0)
        folder_id = json.loads(response.content)['data']['id']

        response = FolderRenameView.as_view()(self.ajax_post('/disk/folder/rename/', {'name': 'renamed'}), folder_id)
        self.assertEqual(json.loads(response.content)['code'], 0)
        response = FolderDeleteView.as_view()(self.ajax_post('/disk/folder/delete/', {}), folder_id)
        self.assertEqual(json.loads(response.content)['code'], 0)
        response = FolderRestoreView.as_view()(self.ajax_post('/disk/folder/restore/', {}), folder_id)
        self.assertEqual(json.loads(response.content)['code'], 0)

        response = FileShareCreateView.as_view()(self.ajax_post('/disk/share/create/', {
            'type': 'folder', 'id': folder_id, 'expire_days': 7,
            'permission_type': 'view', 'allow_download': 'on', 'allow_preview': 'on',
            'allow_copy': 'on', 'allow_screenshot': 'on', 'access_limit': 0, 'download_limit': 0,
        }))
        payload = json.loads(response.content)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['data']['password'], '')

    def test_project_edit_keeps_omitted_fields_and_enforces_owner(self):
        customer = Customer.objects.create(name='项目客户', belong_uid=self.user.pk, admin_id=self.user.pk, delete_time=0)
        project = Project.objects.create(name='Original', code='COLLAB-1', creator=self.user, manager=self.user, customer=customer,
                                         start_date=date.today(), end_date=date.today() + timedelta(days=1), budget=12)
        request = self.ajax_post('/project/edit/', {'description': 'updated'}, self.user)
        response = ProjectEditView.as_view()(request, project_id=project.pk)
        self.assertEqual(json.loads(response.content)['code'], 0)
        project.refresh_from_db()
        self.assertEqual(project.name, 'Original')
        self.assertEqual(project.description, 'updated')

        request = self.ajax_post('/project/edit/', {'description': 'forbidden'}, self.other)
        response = ProjectEditView.as_view()(request, project_id=project.pk)
        self.assertEqual(json.loads(response.content)['code'], 1)
        project.refresh_from_db()
        self.assertEqual(project.description, 'updated')
