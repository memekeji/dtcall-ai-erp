from django.conf import settings
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.urls import reverse
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.contract.models import Contract, ProductCategory
from apps.message.models import Message, MessageCategory, MessageUserRelation
from apps.project.models import Comment, Project, Task
from apps.user.models import Admin, SystemModule


@override_settings(MIDDLEWARE=[m for m in settings.MIDDLEWARE if m not in {
    'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    'apps.system.middleware.deployment_license.DeploymentLicenseMiddleware',
}])
class BusinessAPIPermissionsTests(TestCase):
    client_class = APIClient

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = Admin.objects.create_user(username='route-permission-user')
        self.other = Admin.objects.create_user(username='route-permission-other')
        self.client.force_login(self.user)
        self.own = Project.objects.create(name='Own project', code='RP1', creator=self.user)
        self.foreign = Project.objects.create(name='Other project', code='RP2', creator=self.other)

    def grant(self, *codes):
        self.user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='user', content_type__model='permission', codename__in=codes,
        ))

    def test_project_list_scope_and_view_only_access_are_equal_on_both_routes(self):
        self.grant('view_project')
        for root in ('/api/project/', '/project/api/'):
            with self.subTest(root=root):
                result = self.client.get(root + 'projects/')
                self.assertEqual(result.status_code, 200)
                self.assertEqual([row['id'] for row in result.json()['results']], [self.own.pk])
                self.assertEqual(self.client.patch(f'{root}projects/{self.own.pk}/', {'name': 'Forbidden'}).status_code, 403)

    def test_task_write_grant_does_not_authorize_another_projects_tasks(self):
        own = Task.objects.create(title='Own task', project=self.own, creator=self.user)
        foreign = Task.objects.create(title='Other task', project=self.foreign, creator=self.other)
        self.grant('change_task')
        self.assertEqual(self.client.patch(f'/api/project/tasks/{own.pk}/', {'title': 'Updated'}).status_code, 200)
        self.assertEqual(self.client.patch(f'/api/project/tasks/{foreign.pk}/', {'title': 'Forbidden'}).status_code, 404)
        self.assertEqual(self.client.patch(f'/api/project/tasks/{own.pk}/', {'project_id': self.foreign.pk}).status_code, 400)

    def test_catalog_grant_controls_reads_without_allowing_writes(self):
        self.grant('view_product')
        self.assertEqual(self.client.get('/api/products/').status_code, 200)
        self.assertEqual(self.client.post('/api/products/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.get('/api/suppliers/').status_code, 403)

    def test_project_api_does_not_bypass_a_disabled_project_module(self):
        self.grant('view_project')
        SystemModule.objects.filter(code='project').update(is_active=False)
        self.assertEqual(self.client.get('/api/project/projects/').status_code, 403)

    def test_jwt_and_session_apply_same_role_requirements(self):
        client = APIClient()
        self.assertEqual(client.get('/api/project/projects/').status_code, 401)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {AccessToken.for_user(self.user)}')
        self.assertEqual(client.get('/api/project/projects/').status_code, 403)
        self.grant('view_project')
        self.assertEqual(client.get('/api/project/projects/').status_code, 200)
        Admin.objects.filter(pk=self.user.pk).update(status=0)
        self.assertEqual(client.get('/api/project/projects/').status_code, 403)

    def test_cached_project_stats_recheck_scope(self):
        self.grant('view_project', 'view_project_detail', 'view_workhour')
        self.foreign.members.add(self.user)
        url = f'/api/project/projects/{self.foreign.pk}/stats/'
        self.assertEqual(self.client.get(url).status_code, 200)
        self.foreign.members.remove(self.user)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_comment_grant_does_not_bypass_parent_or_project_scope(self):
        self.grant('view_project_detail', 'add_project_comment')
        content_type = ContentType.objects.get_for_model(Project)
        comment = Comment.objects.create(user=self.other, content_type=content_type,
                                         object_id=self.foreign.pk, content='Outside scope')
        for root in ('/api/project/', '/project/api/'):
            with self.subTest(root=root):
                url = root + 'comments/'
                self.assertEqual(self.client.get(url + 'by_object/', {
                    'object_id': self.foreign.pk, 'content_type': 'project',
                }).status_code, 404)
                self.assertEqual(self.client.post(url, {'object_id': self.own.pk,
                    'content_type_id': content_type.pk, 'parent_id': comment.pk, 'content': 'Reply'},
                    format='json').status_code, 400)
        self.assertEqual(Comment.objects.count(), 1)

    def test_contract_review_grant_checks_contract_scope(self):
        self.grant('view_contract_ai_review')
        own = Contract.objects.create(code='API-OWN', name='Own', admin_id=self.user.pk)
        foreign = Contract.objects.create(code='API-OTHER', name='Other', admin_id=self.other.pk)
        route = 'contract:ai_contract_review_history'
        self.assertEqual(self.client.get(reverse(route, args=[own.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse(route, args=[foreign.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('contract:ai_contract_file_parse'),
                         {'contract_id': own.pk}).status_code, 403)

    def test_catalog_web_delete_requires_matching_action_grant(self):
        item = ProductCategory.objects.create(name='Category', code='ACL-CAT')
        url = reverse('contract:basic_data_delete', args=['product_category', item.pk])
        self.grant('view_product')
        self.assertEqual(self.client.post(url).status_code, 403)
        self.grant('delete_product')
        self.assertEqual(self.client.post(url).json()['code'], 0)
        item.refresh_from_db()
        self.assertFalse(item.is_active)

    def test_message_view_and_batch_grants_do_not_grant_individual_actions(self):
        category = MessageCategory.objects.create(name='Test', code='acl-test', type='system')
        message = Message.objects.create(category=category, title='Test message', content='Body')
        relation = MessageUserRelation.objects.create(message=message, user=self.user)
        self.grant('view_message', 'batch_message_operation', 'view_message_preference')
        self.assertEqual(self.client.patch(f'/message/messages/{message.pk}/', {'title': 'Denied'}).status_code, 405)
        self.assertEqual(self.client.post(f'/message/messages/{message.pk}/read/').status_code, 403)
        self.assertEqual(self.client.post('/message/messages/batch_operation/', {
            'message_ids': [message.pk], 'operation': 'star',
        }, format='json').status_code, 403)
        self.assertEqual(self.client.post('/message/preferences/update_settings/', {}, format='json').status_code, 403)
        relation.refresh_from_db()
        self.assertFalse(relation.is_read or relation.is_starred)
