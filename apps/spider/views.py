from __future__ import annotations

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.http import Http404, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.views import View
from django.views.generic import TemplateView

from apps.customer.access import visible_customer_queryset
from apps.customer.models import Customer, SpiderTask
from apps.spider.forms import AcquisitionTargetForm
from apps.spider.models import (
    AcquisitionRun,
    AcquisitionStep,
    AcquisitionTask,
    EnterpriseContact,
    EnterpriseProfile,
    SourceCircuitState,
)
from apps.spider.serializers import SECTION_CONFIG, serialize_dossier


ACTIVE_TASK_STATUSES = {
    AcquisitionTask.Status.QUEUED,
    AcquisitionTask.Status.PLANNING,
    AcquisitionTask.Status.RUNNING,
    AcquisitionTask.Status.ENRICHING,
    AcquisitionTask.Status.QUALIFYING,
}
RETRYABLE_TASK_STATUSES = {
    AcquisitionTask.Status.FAILED,
    AcquisitionTask.Status.PARTIAL,
    AcquisitionTask.Status.CANCELLED,
}


class EnterpriseDossierView(LoginRequiredMixin, View):
    login_url = "/user/login/"
    redirect_field_name = "next"

    def get(self, request, customer_id):
        customer = visible_customer_queryset(
            request.user,
            Customer.objects.filter(delete_time=0),
            require_detail_permission=True,
        ).filter(pk=customer_id).first()
        if customer is None:
            raise Http404("客户不存在或无权访问")
        try:
            profile = customer.enterprise_profile
        except EnterpriseProfile.DoesNotExist as exc:
            raise Http404("企业档案尚未建立") from exc

        selected_section = request.GET.get("section") or None
        valid_sections = {*SECTION_CONFIG, "evidence"}
        if selected_section and selected_section not in valid_sections:
            return JsonResponse(
                {"code": 1, "msg": "未知的档案分组"},
                status=400,
            )
        try:
            page = max(1, int(request.GET.get("page", 1)))
            limit = max(1, min(int(request.GET.get("limit", 20)), 100))
        except (TypeError, ValueError):
            return JsonResponse(
                {"code": 1, "msg": "分页参数无效"},
                status=400,
            )
        return JsonResponse(
            {
                "code": 0,
                "msg": "",
                "data": serialize_dossier(
                    profile,
                    selected_section=selected_section,
                    page=page,
                    limit=limit,
                ),
            },
            json_dumps_params={"ensure_ascii": False},
        )


def _task_name(target):
    return " ".join(target.split())[:80]


def _latest_run(task):
    return task.runs.order_by("-created_at", "-pk").first()


def _contact_coverage(run):
    if run is None:
        return {"profiles": 0, "verified_profiles": 0, "rate": 0.0}
    profiles = EnterpriseProfile.objects.filter(
        field_evidence__document__step__run=run
    ).distinct()
    profile_count = profiles.count()
    if not profile_count:
        return {"profiles": 0, "verified_profiles": 0, "rate": 0.0}
    verified_profiles = (
        EnterpriseContact.objects.filter(
            profile__in=profiles,
            verification_status=EnterpriseContact.VerificationStatus.VERIFIED,
        )
        .exclude(type=EnterpriseContact.Type.RECRUITMENT)
        .values("profile_id")
        .distinct()
        .count()
    )
    return {
        "profiles": profile_count,
        "verified_profiles": verified_profiles,
        "rate": round(verified_profiles / profile_count, 4),
    }


def _contact_coverages(run_ids):
    profiles_by_run = {run_id: set() for run_id in run_ids}
    evidence_rows = (
        EnterpriseProfile.objects.filter(
            field_evidence__document__step__run_id__in=run_ids
        )
        .values_list("field_evidence__document__step__run_id", "pk")
        .distinct()
    )
    all_profile_ids = set()
    for run_id, profile_id in evidence_rows:
        profiles_by_run[run_id].add(profile_id)
        all_profile_ids.add(profile_id)

    verified_profile_ids = set()
    if all_profile_ids:
        verified_profile_ids = set(
            EnterpriseContact.objects.filter(
                profile_id__in=all_profile_ids,
                verification_status=(EnterpriseContact.VerificationStatus.VERIFIED),
            )
            .exclude(type=EnterpriseContact.Type.RECRUITMENT)
            .values_list("profile_id", flat=True)
            .distinct()
        )

    coverage = {}
    for run_id, profile_ids in profiles_by_run.items():
        profile_count = len(profile_ids)
        verified_count = len(profile_ids & verified_profile_ids)
        coverage[run_id] = {
            "profiles": profile_count,
            "verified_profiles": verified_count,
            "rate": (
                round(verified_count / profile_count, 4) if profile_count else 0.0
            ),
        }
    return coverage


def _serialize_step(step):
    outcome = (step.stats or {}).get("outcome") or ""
    outcome_labels = {
        "success": "有数据",
        "empty": "空结果",
        "no_data": "无有效数据",
        "unavailable": "来源不可用",
        "rate_limited": "已限流",
        "invalid_data": "数据异常",
        "failed": "失败",
    }
    return {
        "id": step.pk,
        "source_key": step.source_key,
        "status": step.status,
        "status_display": step.get_status_display(),
        "attempt": step.attempt,
        "stats": step.stats or {},
        "outcome": outcome,
        "outcome_display": outcome_labels.get(outcome, "处理中"),
        "suggestion": (step.stats or {}).get("suggestion", ""),
        "error": step.error,
        "next_run_at": step.next_run_at.isoformat() if step.next_run_at else None,
    }


def _serialize_task(
    task,
    *,
    include_steps=False,
    run=None,
    run_steps=None,
    contact_coverage=None,
):
    if run is None:
        run = _latest_run(task)
    if run_steps is None:
        run_steps = tuple(run.steps.order_by("pk")) if run else ()
    progress = dict(run.progress or {}) if run else {}
    qualification = dict((run.stats or {}).get("qualification") or {}) if run else {}
    run_stats = dict(run.stats or {}) if run else {}
    progress.setdefault(
        "documents",
        int((run.stats or {}).get("documents", 0)) if run else 0,
    )
    progress.setdefault("qualified", int(qualification.get("qualified", 0)))
    progress.setdefault("imported", int(qualification.get("imported", 0)))
    progress.setdefault("target", task.target_count)
    data = {
        "id": task.pk,
        "legacy": False,
        "name": task.name,
        "task_name": task.name,
        "target_description": task.target_description,
        "target_count": task.target_count,
        "target_spec": task.target_spec or {},
        "status": task.status,
        "status_display": task.get_status_display(),
        "progress": progress,
        "qualified_count": progress["qualified"],
        "imported_count": progress["imported"],
        "contact_coverage": (
            contact_coverage if contact_coverage is not None else _contact_coverage(run)
        ),
        "source_status": {
            "total": len(run_steps),
            "completed": sum(
                step.status == AcquisitionStep.Status.COMPLETED for step in run_steps
            ),
            "failed": sum(
                step.status == AcquisitionStep.Status.FAILED for step in run_steps
            ),
            "outcomes": run_stats.get("outcomes", {}),
        },
        "outcome_counts": run_stats.get("outcomes", {}),
        "fallback_suggestions": run_stats.get("fallback_suggestions", []),
        "readiness_snapshot": run_stats.get("readiness_snapshot", {}),
        "last_error": run.error if run else "",
        "can_cancel": task.status in ACTIVE_TASK_STATUSES,
        "can_retry": task.status in RETRYABLE_TASK_STATUSES,
        "created_at": task.created_at.isoformat(),
        "created_by": task.created_by.username if task.created_by else "",
        "detail_url": reverse("spider:task_detail", kwargs={"pk": task.pk}),
        "cancel_url": reverse("spider:task_cancel", kwargs={"pk": task.pk}),
        "retry_url": reverse("spider:task_retry", kwargs={"pk": task.pk}),
    }
    if include_steps:
        data["run"] = (
            {
                "id": run.pk,
                "status": run.status,
                "attempt": run.attempt,
                "started_at": run.started_at.isoformat() if run.started_at else None,
                "finished_at": (
                    run.finished_at.isoformat() if run.finished_at else None
                ),
            }
            if run
            else None
        )
        data["steps"] = [_serialize_step(step) for step in run_steps]
        source_keys = [step["source_key"] for step in data["steps"]]
        data["source_health"] = [
            {
                "source_key": circuit.source_key,
                "state": circuit.state,
                "failures": circuit.failures,
                "open_until": (
                    circuit.open_until.isoformat() if circuit.open_until else None
                ),
                "last_error": circuit.last_error,
            }
            for circuit in SourceCircuitState.objects.filter(
                source_key__in=source_keys
            ).order_by("source_key")
        ]
    return data


def _serialize_task_page(task_ids, restrict_actions):
    if not task_ids:
        return {}
    tasks = {
        task.pk: task
        for task in AcquisitionTask.objects.filter(pk__in=task_ids).select_related(
            "created_by"
        )
    }
    latest_runs = {}
    for run in AcquisitionRun.objects.filter(task_id__in=task_ids).order_by(
        "task_id", "-created_at", "-pk"
    ):
        latest_runs.setdefault(run.task_id, run)

    steps_by_run = {run.pk: [] for run in latest_runs.values()}
    for step in AcquisitionStep.objects.filter(run_id__in=steps_by_run).order_by("pk"):
        steps_by_run[step.run_id].append(step)
    coverages = _contact_coverages(list(steps_by_run))

    serialized = {}
    for task_id, task in tasks.items():
        run = latest_runs.get(task_id)
        data = _serialize_task(
            task,
            run=run,
            run_steps=steps_by_run.get(run.pk, ()) if run else (),
            contact_coverage=(coverages.get(run.pk) if run else None),
        )
        serialized[task_id] = restrict_actions(data, task.created_by_id)
    return serialized


def _serialize_legacy_task(task):
    return {
        "id": f"legacy-{task.pk}",
        "legacy": True,
        "name": task.task_name,
        "task_name": task.task_name,
        "target_description": task.spider_keywords,
        "target_count": None,
        "status": "legacy",
        "status_display": task.get_status_display(),
        "progress": {},
        "qualified_count": 0,
        "imported_count": 0,
        "contact_coverage": {
            "profiles": 0,
            "verified_profiles": 0,
            "rate": 0.0,
        },
        "source_status": {"total": 0, "completed": 0, "failed": 0},
        "outcome_counts": {},
        "fallback_suggestions": [],
        "readiness_snapshot": {},
        "last_error": "",
        "can_cancel": False,
        "can_retry": False,
        "created_at": task.create_time.isoformat(),
        "created_by": task.create_user.username if task.create_user else "",
        "detail_url": "",
        "cancel_url": "",
        "retry_url": "",
    }


class OwnedTaskMixin(LoginRequiredMixin):
    login_url = "/user/login/"
    redirect_field_name = "next"

    @cached_property
    def task_grants(self):
        return self.request.user.get_all_permissions()

    def restrict_actions(self, data, owner_id):
        grants = self.task_grants
        admin = '*' in grants
        in_scope = admin or owner_id == self.request.user.pk or 'spider.change_acquisitiontask' in grants
        data['can_cancel'] = data['can_cancel'] and in_scope and (admin or 'user.delete_spider_task' in grants)
        data['can_retry'] = data['can_retry'] and in_scope and (admin or 'user.change_spider_task' in grants)
        return data

    def task_queryset(self, *, change=False):
        permission = (
            "spider.change_acquisitiontask" if change else "spider.view_acquisitiontask"
        )
        queryset = AcquisitionTask.objects.select_related("created_by")
        if '*' in self.task_grants or permission in self.task_grants:
            return queryset
        return queryset.filter(created_by=self.request.user)

    def get_task(self, pk, *, change=False):
        try:
            return self.task_queryset(change=change).get(pk=pk)
        except AcquisitionTask.DoesNotExist as exc:
            raise Http404("采集任务不存在") from exc


class AcquisitionTaskListView(OwnedTaskMixin, TemplateView):
    template_name = "customer/spider_task_list.html"


class AcquisitionTaskCreateView(OwnedTaskMixin, TemplateView):
    template_name = "customer/spider_task_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = AcquisitionTargetForm()
        return context

    def post(self, request):
        form = AcquisitionTargetForm(request.POST)
        if not form.is_valid():
            return JsonResponse(
                {"code": 1, "msg": "目标配置无效", "errors": form.errors},
                status=400,
            )
        with transaction.atomic():
            task = AcquisitionTask.objects.create(
                name=_task_name(form.cleaned_data["target_description"]),
                target_description=form.cleaned_data["target_description"],
                target_count=form.cleaned_data["target_count"],
                target_spec=form.parsed_spec,
                source_config={},
                status=AcquisitionTask.Status.QUEUED,
                next_run_at=timezone.now(),
                created_by=request.user,
            )
        return JsonResponse(
            {
                "code": 0,
                "msg": "采集任务已进入队列",
                "data": _serialize_task(task),
            },
            status=201,
        )


class AcquisitionTaskPreviewView(OwnedTaskMixin, View):
    def post(self, request):
        form = AcquisitionTargetForm(request.POST)
        if not form.is_valid():
            return JsonResponse(
                {"code": 1, "msg": "目标配置无效", "errors": form.errors},
                status=400,
            )
        return JsonResponse(
            {
                "code": 0,
                "msg": "目标解析完成",
                "data": {
                    "target_count": form.cleaned_data["target_count"],
                    "spec": form.parsed_spec,
                },
            }
        )


class AcquisitionTaskListDataView(OwnedTaskMixin, View):
    def get(self, request):
        try:
            page_number = max(1, int(request.GET.get("page", 1)))
            page_size = max(1, min(int(request.GET.get("limit", 20)), 100))
        except (TypeError, ValueError):
            return JsonResponse({"code": 1, "msg": "分页参数无效"}, status=400)

        search = request.GET.get("search", "").strip()
        tasks = self.task_queryset().order_by("-created_at", "-pk")
        if search:
            tasks = tasks.filter(name__icontains=search)

        legacy = SpiderTask.objects.filter(delete_time=0)
        can_view_all = bool({'*', 'spider.view_acquisitiontask'} & self.task_grants)
        if not can_view_all:
            legacy = legacy.filter(create_user=request.user)
        if search:
            legacy = legacy.filter(task_name__icontains=search)

        window_end = page_number * page_size
        task_entries = [
            (created_at, 1, pk, "task")
            for pk, created_at in tasks.values_list("pk", "created_at")[:window_end]
        ]
        legacy_entries = [
            (created_at, 0, pk, "legacy")
            for pk, created_at in legacy.order_by("-create_time", "-pk").values_list(
                "pk", "create_time"
            )[:window_end]
        ]
        page_start = (page_number - 1) * page_size
        page_entries = sorted(
            task_entries + legacy_entries,
            reverse=True,
        )[page_start:window_end]

        task_rows = _serialize_task_page(
            [entry[2] for entry in page_entries if entry[3] == "task"], self.restrict_actions,
        )
        legacy_ids = [entry[2] for entry in page_entries if entry[3] == "legacy"]
        legacy_rows = {
            task.pk: _serialize_legacy_task(task)
            for task in legacy.filter(pk__in=legacy_ids).select_related("create_user")
        }
        rows = [
            task_rows[pk] if kind == "task" else legacy_rows[pk]
            for _, _, pk, kind in page_entries
        ]
        return JsonResponse(
            {
                "code": 0,
                "msg": "",
                "count": tasks.count() + legacy.count(),
                "data": rows,
            }
        )


class AcquisitionTaskDetailView(OwnedTaskMixin, TemplateView):
    template_name = "customer/spider_task_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        task = self.get_task(kwargs["pk"])
        context["task"] = task
        context["task_data"] = self.restrict_actions(_serialize_task(task, include_steps=True), task.created_by_id)
        return context


class AcquisitionTaskStatusView(OwnedTaskMixin, View):
    def get(self, request, pk):
        task = self.get_task(pk)
        return JsonResponse(
            {
                "code": 0,
                "msg": "",
                "data": self.restrict_actions(_serialize_task(task, include_steps=True), task.created_by_id),
            }
        )


def _cancel_task(task):
    now = timezone.now()
    active_run = (
        task.runs.filter(
            status__in=(AcquisitionRun.Status.PENDING, AcquisitionRun.Status.RUNNING)
        )
        .order_by("-created_at", "-pk")
        .first()
    )
    if active_run and active_run.status == AcquisitionRun.Status.RUNNING:
        AcquisitionRun.objects.filter(
            pk=active_run.pk,
            cancel_requested_at__isnull=True,
        ).update(cancel_requested_at=now, updated_at=now)
        return 202, "已请求取消，Worker 将在安全边界停止"
    if task.status not in ACTIVE_TASK_STATUSES:
        return 409, "当前状态不能取消"
    task.transition_to(AcquisitionTask.Status.CANCELLED)
    if active_run:
        AcquisitionRun.objects.filter(pk=active_run.pk).update(
            status=AcquisitionRun.Status.CANCELLED,
            finished_at=now,
            updated_at=now,
        )
        active_run.steps.exclude(
            status__in=(
                AcquisitionStep.Status.COMPLETED,
                AcquisitionStep.Status.SKIPPED,
            )
        ).update(
            status=AcquisitionStep.Status.CANCELLED,
            finished_at=now,
            next_run_at=None,
            updated_at=now,
        )
    return 200, "任务已取消"


def _retry_task(task):
    if task.status not in RETRYABLE_TASK_STATUSES:
        return 409, "当前状态不能重试"
    now = timezone.now()
    latest_run = task.runs.select_for_update().order_by("-created_at", "-pk").first()
    updated = AcquisitionTask.objects.filter(
        pk=task.pk,
        status=task.status,
    ).update(
        status=AcquisitionTask.Status.QUEUED,
        next_run_at=now,
        updated_at=now,
    )
    if not updated:
        return 409, "任务状态已变化，请刷新后重试"
    if latest_run:
        AcquisitionRun.objects.filter(pk=latest_run.pk).update(
            status=AcquisitionRun.Status.PENDING,
            attempt=latest_run.attempt + 1,
            lease_owner="",
            lease_expires_at=None,
            heartbeat_at=None,
            cancel_requested_at=None,
            error="",
            finished_at=None,
            updated_at=now,
        )
        latest_run.steps.filter(
            status__in=(
                AcquisitionStep.Status.PENDING,
                AcquisitionStep.Status.RUNNING,
                AcquisitionStep.Status.FAILED,
                AcquisitionStep.Status.CANCELLED,
            )
        ).update(
            status=AcquisitionStep.Status.PENDING,
            error="",
            next_run_at=now,
            finished_at=None,
            updated_at=now,
        )
    return 202, "任务已重新进入队列"


class AcquisitionTaskCancelView(OwnedTaskMixin, View):
    def post(self, request, pk):
        with transaction.atomic():
            task = (
                self.task_queryset(change=True)
                .select_for_update()
                .filter(pk=pk)
                .first()
            )
            if task is None:
                raise Http404("采集任务不存在")
            status_code, message = _cancel_task(task)
        return JsonResponse(
            {"code": 0 if status_code < 400 else 1, "msg": message},
            status=status_code,
        )


class AcquisitionTaskRetryView(OwnedTaskMixin, View):
    def post(self, request, pk):
        with transaction.atomic():
            task = (
                self.task_queryset(change=True)
                .select_for_update()
                .filter(pk=pk)
                .first()
            )
            if task is None:
                raise Http404("采集任务不存在")
            status_code, message = _retry_task(task)
        return JsonResponse(
            {"code": 0 if status_code < 400 else 1, "msg": message},
            status=status_code,
        )


class AcquisitionTaskCompatibilityActionView(OwnedTaskMixin, View):
    def post(self, request, pk):
        action = request.POST.get("action")
        if action == "stop":
            return AcquisitionTaskCancelView.as_view()(request, pk=pk)
        if action != "start":
            return JsonResponse({"code": 1, "msg": "无效的操作"}, status=400)
        with transaction.atomic():
            task = (
                self.task_queryset(change=True)
                .select_for_update()
                .filter(pk=pk)
                .first()
            )
            if task is None:
                raise Http404("采集任务不存在")
            if task.status == AcquisitionTask.Status.DRAFT:
                task.transition_to(AcquisitionTask.Status.QUEUED)
                AcquisitionTask.objects.filter(pk=task.pk).update(
                    next_run_at=timezone.now()
                )
                status_code, message = 202, "任务已进入队列"
            elif task.status == AcquisitionTask.Status.QUEUED:
                status_code, message = 202, "任务已在队列中"
            else:
                status_code, message = _retry_task(task)
        return JsonResponse(
            {"code": 0 if status_code < 400 else 1, "msg": message},
            status=status_code,
        )


TaskListView = AcquisitionTaskListView
TaskListDataView = AcquisitionTaskListDataView
TaskCreateView = AcquisitionTaskCreateView
TaskPreviewView = AcquisitionTaskPreviewView
TaskDetailView = AcquisitionTaskDetailView
TaskStatusView = AcquisitionTaskStatusView
TaskCancelView = AcquisitionTaskCancelView
TaskRetryView = AcquisitionTaskRetryView
TaskCompatibilityActionView = AcquisitionTaskCompatibilityActionView
