from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.customer.models import SpiderTask
from apps.system.decorators.module_check import get_module_from_request
from apps.spider.models import (
    AcquisitionRun,
    AcquisitionStep,
    AcquisitionTask,
    EnterpriseContact,
    EnterpriseProfile,
    FieldEvidence,
    SourceDocument,
)


TEST_MIDDLEWARE = [
    middleware
    for middleware in settings.MIDDLEWARE
    if middleware
    not in {
        "apps.system.middleware.permission_middleware.PermissionMiddleware",
        "apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware",
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class AcquisitionViewTests(TestCase):
    def setUp(self):
        cache.clear()
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username="acquisition-owner",
            password="password",
        )
        self.other = user_model.objects.create_user(
            username="acquisition-other",
            password="password",
        )
        self.client.force_login(self.owner)

    def create_task(self, *, owner=None, status=AcquisitionTask.Status.QUEUED):
        return AcquisitionTask.objects.create(
            name="上海自动化企业",
            target_description="采集上海员工50人以上的自动化设备企业",
            target_count=50,
            target_spec={"regions": ["上海"]},
            status=status,
            next_run_at=timezone.now(),
            created_by=owner or self.owner,
        )

    @patch("apps.spider.spiders.tianyancha_spider." "TianyanchaSpider.search_companies")
    def test_create_parses_one_target_and_queues_without_sync_spider(
        self,
        search_companies,
    ):
        response = self.client.post(
            reverse("spider:task_create"),
            {
                "target_description": (
                    "采集上海近三年有招标记录、员工50人以上的自动化设备企业"
                ),
                "target_count": 80,
            },
        )

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["code"], 0)
        task = AcquisitionTask.objects.get(pk=payload["data"]["id"])
        self.assertEqual(task.created_by, self.owner)
        self.assertEqual(task.status, AcquisitionTask.Status.QUEUED)
        self.assertEqual(task.target_count, 80)
        self.assertEqual(task.target_spec["regions"], ["上海"])
        self.assertEqual(task.target_spec["employee_min"], 50)
        self.assertEqual(task.target_spec["signals"][0]["type"], "tender")
        self.assertIsNotNone(task.next_run_at)
        search_companies.assert_not_called()

    def test_preview_returns_parsed_spec_without_creating_task(self):
        response = self.client.post(
            reverse("spider:task_preview"),
            {
                "target_description": "采集深圳有官网和联系邮箱的软件服务企业",
                "target_count": 20,
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["code"], 0)
        self.assertEqual(payload["data"]["spec"]["regions"], ["深圳"])
        self.assertTrue(payload["data"]["spec"]["contact_requirement"]["required"])
        self.assertEqual(AcquisitionTask.objects.count(), 0)

    def test_create_rejects_invalid_target_and_quantity(self):
        response = self.client.post(
            reverse("spider:task_create"),
            {"target_description": "", "target_count": 0},
        )

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertEqual(payload["code"], 1)
        self.assertIn("target_description", payload["errors"])
        self.assertIn("target_count", payload["errors"])

    def test_list_data_only_returns_owned_tasks_for_normal_user(self):
        owned = self.create_task()
        self.create_task(owner=self.other)

        response = self.client.get(reverse("spider:task_list_data"))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["data"][0]["id"], owned.pk)
        self.assertFalse(payload["data"][0]["legacy"])

    def test_list_data_bulk_loads_current_page_metrics(self):
        for index in range(25):
            task = self.create_task()
            run = AcquisitionRun.objects.create(
                task=task,
                status=AcquisitionRun.Status.RUNNING,
                progress={"documents": index},
            )
            AcquisitionStep.objects.create(
                run=run,
                source_key="website",
                status=AcquisitionStep.Status.COMPLETED,
            )

        get_module_from_request(
            RequestFactory().get(reverse("spider:task_list_data"))
        )
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse("spider:task_list_data"),
                {"page": 2, "limit": 10},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["data"]), 10)
        self.assertLessEqual(len(queries), 15)

    def test_list_data_returns_consistent_source_and_action_metadata(self):
        task = self.create_task(status=AcquisitionTask.Status.FAILED)
        legacy = SpiderTask.objects.create(
            task_name="旧任务",
            spider_keywords="旧关键词",
            insured_count="不限",
            contact_phone="不限",
            status=2,
            create_user=self.owner,
        )

        response = self.client.get(reverse("spider:task_list_data"))

        rows = {str(row["id"]): row for row in response.json()["data"]}
        current = rows[str(task.pk)]
        self.assertEqual(
            current["retry_url"],
            reverse("spider:task_retry", kwargs={"pk": task.pk}),
        )
        self.assertEqual(
            current["cancel_url"],
            reverse("spider:task_cancel", kwargs={"pk": task.pk}),
        )
        self.assertEqual(
            current["source_status"],
            {"total": 0, "completed": 0, "failed": 0, "outcomes": {}},
        )
        self.assertEqual(
            rows[f"legacy-{legacy.pk}"]["source_status"],
            {"total": 0, "completed": 0, "failed": 0},
        )

    def test_user_with_view_permission_can_list_all_tasks(self):
        permission = Permission.objects.get(
            content_type__app_label="spider",
            codename="view_acquisitiontask",
        )
        self.owner.user_permissions.add(permission)
        cache.clear()
        self.owner = get_user_model().objects.get(pk=self.owner.pk)
        self.client.force_login(self.owner)
        self.create_task()
        self.create_task(owner=self.other)

        response = self.client.get(reverse("spider:task_list_data"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)

    def test_legacy_tasks_are_visible_as_read_only_history(self):
        legacy = SpiderTask.objects.create(
            task_name="旧爬虫任务",
            spider_keywords="旧关键词",
            insured_count="不限",
            contact_phone="不限",
            status=2,
            create_user=self.owner,
        )

        response = self.client.get(reverse("spider:task_list_data"))

        rows = response.json()["data"]
        legacy_row = next(row for row in rows if row["legacy"])
        self.assertEqual(legacy_row["id"], f"legacy-{legacy.pk}")
        self.assertFalse(legacy_row["can_cancel"])
        self.assertFalse(legacy_row["can_retry"])

    def test_detail_hides_another_users_task(self):
        task = self.create_task(owner=self.other)

        response = self.client.get(
            reverse("spider:task_detail", kwargs={"pk": task.pk})
        )

        self.assertEqual(response.status_code, 404)

    def test_status_returns_run_steps_progress_and_errors(self):
        task = self.create_task(status=AcquisitionTask.Status.RUNNING)
        run = AcquisitionRun.objects.create(
            task=task,
            status=AcquisitionRun.Status.RUNNING,
            progress={"documents": 12, "qualified": 4, "imported": 3},
            stats={"qualification": {"unqualified": 2}},
            error="官网来源暂时不可用",
        )
        AcquisitionStep.objects.create(
            run=run,
            source_key="website",
            status=AcquisitionStep.Status.PENDING,
            stats={"processed": 12},
            error="等待重试",
        )

        response = self.client.get(
            reverse("spider:task_status", kwargs={"pk": task.pk})
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertEqual(data["progress"]["documents"], 12)
        self.assertEqual(data["progress"]["qualified"], 4)
        self.assertEqual(data["steps"][0]["source_key"], "website")
        self.assertEqual(data["steps"][0]["error"], "等待重试")
        self.assertEqual(data["last_error"], "官网来源暂时不可用")

    def test_status_calculates_verified_public_contact_coverage(self):
        task = self.create_task(status=AcquisitionTask.Status.RUNNING)
        run = AcquisitionRun.objects.create(
            task=task,
            status=AcquisitionRun.Status.RUNNING,
        )
        step = AcquisitionStep.objects.create(
            run=run,
            source_key="website",
            status=AcquisitionStep.Status.COMPLETED,
        )
        document = SourceDocument.objects.create(
            step=step,
            source_key="website",
            source_url="https://example.com/contact",
            source_record_key="contact-page",
            observed_at=timezone.now(),
            content_hash="a" * 64,
        )
        profile = EnterpriseProfile.objects.create(name="覆盖率测试企业")
        FieldEvidence.objects.create(
            profile=profile,
            document=document,
            field_name="enterprise_name",
            field_value="覆盖率测试企业",
            confidence="0.9900",
            observed_at=timezone.now(),
        )
        EnterpriseContact.objects.create(
            profile=profile,
            name="公开联系人",
            phone="021-55555555",
            type=EnterpriseContact.Type.BUSINESS,
            public_purpose="官网业务咨询",
            verification_status=EnterpriseContact.VerificationStatus.VERIFIED,
            source_url="https://example.com/contact",
            observed_at=timezone.now(),
        )

        response = self.client.get(
            reverse("spider:task_status", kwargs={"pk": task.pk})
        )

        self.assertEqual(response.status_code, 200)
        coverage = response.json()["data"]["contact_coverage"]
        self.assertEqual(coverage["profiles"], 1)
        self.assertEqual(coverage["verified_profiles"], 1)
        self.assertEqual(coverage["rate"], 1.0)

    def test_cancel_queued_task_immediately_reaches_cancelled(self):
        task = self.create_task()

        response = self.client.post(
            reverse("spider:task_cancel", kwargs={"pk": task.pk})
        )

        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.status, AcquisitionTask.Status.CANCELLED)

    def test_cancel_running_task_sets_run_cancel_flag(self):
        task = self.create_task(status=AcquisitionTask.Status.RUNNING)
        run = AcquisitionRun.objects.create(
            task=task,
            status=AcquisitionRun.Status.RUNNING,
        )

        response = self.client.post(
            reverse("spider:task_cancel", kwargs={"pk": task.pk})
        )

        self.assertEqual(response.status_code, 202)
        task.refresh_from_db()
        run.refresh_from_db()
        self.assertEqual(task.status, AcquisitionTask.Status.RUNNING)
        self.assertIsNotNone(run.cancel_requested_at)

    def test_retry_resets_only_incomplete_steps_and_preserves_cursor(self):
        task = self.create_task(status=AcquisitionTask.Status.FAILED)
        run = AcquisitionRun.objects.create(
            task=task,
            status=AcquisitionRun.Status.FAILED,
            finished_at=timezone.now(),
            error="source failed",
        )
        completed = AcquisitionStep.objects.create(
            run=run,
            source_key="registry-public",
            status=AcquisitionStep.Status.COMPLETED,
            cursor={"page": 2},
        )
        failed = AcquisitionStep.objects.create(
            run=run,
            source_key="website",
            status=AcquisitionStep.Status.FAILED,
            cursor={"page": 4},
            error="timeout",
            finished_at=timezone.now(),
        )

        response = self.client.post(
            reverse("spider:task_retry", kwargs={"pk": task.pk})
        )

        self.assertEqual(response.status_code, 202)
        task.refresh_from_db()
        run.refresh_from_db()
        completed.refresh_from_db()
        failed.refresh_from_db()
        self.assertEqual(task.status, AcquisitionTask.Status.QUEUED)
        self.assertEqual(run.status, AcquisitionRun.Status.PENDING)
        self.assertEqual(completed.status, AcquisitionStep.Status.COMPLETED)
        self.assertEqual(failed.status, AcquisitionStep.Status.PENDING)
        self.assertEqual(failed.cursor, {"page": 4})
        self.assertEqual(failed.error, "")

    @patch("apps.spider.spiders.tianyancha_spider." "TianyanchaSpider.search_companies")
    def test_legacy_action_url_queues_new_task_without_sync_spider(
        self,
        search_companies,
    ):
        task = self.create_task(status=AcquisitionTask.Status.FAILED)

        response = self.client.post(
            reverse("customer:spider_task_action", kwargs={"pk": task.pk}),
            {"action": "start"},
        )

        self.assertEqual(response.status_code, 202)
        task.refresh_from_db()
        self.assertEqual(task.status, AcquisitionTask.Status.QUEUED)
        search_companies.assert_not_called()

    def test_unauthenticated_requests_redirect_to_login(self):
        self.client.logout()

        response = self.client.get(reverse("spider:task_list"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/user/login/", response.url)

    def test_create_page_only_exposes_target_and_quantity(self):
        response = self.client.get(reverse("spider:task_create"))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('name="target_description"', content)
        self.assertIn('name="target_count"', content)
        self.assertNotIn('name="spider_keywords"', content)
        self.assertNotIn('name="industry_limit"', content)
        self.assertIn(reverse("spider:task_preview"), content)

    def test_create_page_redirects_current_frame_to_task_list_after_success(self):
        response = self.client.get(reverse("spider:task_create"))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('window.location.assign(listUrl);', content)
        self.assertNotIn("window.parent.layui.table.reload('spiderTaskTable')", content)
        self.assertNotIn('window.parent.layer.closeAll()', content)

    def test_list_page_exposes_real_progress_columns(self):
        response = self.client.get(reverse("spider:task_list"))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        for label in (
            "采集进度",
            "达标企业",
            "入池企业",
            "联系人覆盖率",
            "来源状态",
            "最近错误",
        ):
            with self.subTest(label=label):
                self.assertIn(label, content)
        self.assertIn(reverse("spider:task_list_data"), content)

    def test_detail_page_renders_steps_and_polls_status_without_layout_copy(self):
        task = self.create_task(status=AcquisitionTask.Status.RUNNING)
        run = AcquisitionRun.objects.create(
            task=task,
            status=AcquisitionRun.Status.RUNNING,
        )
        AcquisitionStep.objects.create(
            run=run,
            source_key="website",
            status=AcquisitionStep.Status.PENDING,
        )

        response = self.client.get(
            reverse("spider:task_detail", kwargs={"pk": task.pk})
        )

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("website", content)
        self.assertIn(
            reverse("spider:task_status", kwargs={"pk": task.pk}),
            content,
        )
        self.assertIn(
            reverse("spider:task_cancel", kwargs={"pk": task.pk}),
            content,
        )
        self.assertIn('id="task-detail-root"', content)
        self.assertIn(".header-actions .is-hidden { display: none !important; }", content)
        self.assertIn('class="layui-btn is-hidden" id="retry-button"', content)
        self.assertIn('style="display: none !important;"', content)
        self.assertIn(
            "classList.toggle('is-hidden', !data.can_retry)",
            content,
        )
        self.assertIn("style.setProperty('display', 'none', 'important')", content)
