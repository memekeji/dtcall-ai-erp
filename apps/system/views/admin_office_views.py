"""
行政办公视图模块
包含公告管理、会议室管理、印章管理、公文管理、资产管理、车辆管理等视图函数
"""

import json
from django.utils import timezone

from django.db import models
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, DetailView, View
from django.urls import reverse_lazy
from django.http import JsonResponse
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib import messages
from django.shortcuts import render, redirect

from apps.system.models import (
    Notice, MeetingReservation, Seal, SealApplication,
    Document, DocumentCategory, DocumentReview, Asset, AssetRepair, Vehicle,
    VehicleMaintenance, VehicleFee, VehicleOil, AssetCategory,
    AssetBrand
)
from apps.oa.models import MeetingRoom
from apps.system.forms.admin_office_forms import (
    AssetForm,
    AssetRepairForm,
    DocumentCategoryForm,
    DocumentForm,
    MeetingRoomForm,
    MeetingReservationForm,
    NoticeForm,
    SealForm,
    SealApplicationForm,
    VehicleFeeForm,
    VehicleForm,
    VehicleMaintenanceForm,
    VehicleOilForm,
)
from apps.message.services import NoticeNotificationService


def owned_application_queryset(user, queryset, owner_field):
    return queryset if user.is_superuser else queryset.filter(**{owner_field: user})


class ApplicationOwnerMixin:
    def get_queryset(self):
        return owned_application_queryset(self.request.user, super().get_queryset(), self.owner_field)


class AjaxFormResponseMixin:
    """Return the same native form result to JSON clients."""

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 0, 'msg': '保存成功', 'data': {'id': self.object.pk}})
        return response

    def form_invalid(self, form):
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 400, 'msg': '表单校验失败', 'errors': form.errors}, status=400)
        return super().form_invalid(form)


class AjaxDeleteMixin:
    """让 AJAX 删除请求复用 DeleteView 的删除逻辑并返回 JSON。"""

    def post(self, request, *args, **kwargs):
        is_ajax = (
            request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            or (request.content_type or '').startswith('application/json')
        )
        if not is_ajax:
            return super().post(request, *args, **kwargs)

        response = self.delete(request, *args, **kwargs)
        if isinstance(response, JsonResponse):
            return response
        return JsonResponse({'code': 0, 'success': True, 'message': '删除成功', 'msg': '删除成功'})


class NoticeListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """公告列表视图"""
    model = Notice
    template_name = 'notice/list.html'
    context_object_name = 'notices'
    paginate_by = 20
    permission_required = 'user.view_notice'

    def get_queryset(self):
        queryset = super().get_queryset()
        # 非超级用户只能看到已发布的公告，或者自己创建的公告
        if not self.request.user.is_superuser:
            queryset = queryset.filter(
                models.Q(
                    is_published=True) | models.Q(
                    author=self.request.user)
            )
        return queryset.order_by('-is_top', '-publish_time')


class NoticeCreateView(
        LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    """创建公告视图"""
    model = Notice
    template_name = 'notice/form.html'
    form_class = NoticeForm
    success_url = reverse_lazy('system:admin_office:notice_list')
    permission_required = 'user.add_notice'

    def form_valid(self, form):
        form.instance.author = self.request.user
        response = super().form_valid(form)
        if form.cleaned_data.get('target_departments'):
            form.instance.target_departments.set(
                form.cleaned_data['target_departments'])
        if form.cleaned_data.get('target_users'):
            form.instance.target_users.set(form.cleaned_data['target_users'])

        # 检查是否是 AJAX 请求
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'code': 200,
                'message': '公告创建成功',
                'id': form.instance.id
            })

        messages.success(self.request, '公告创建成功')
        return response


class NoticeUpdateView(
        LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """更新公告视图"""
    model = Notice
    template_name = 'notice/form.html'
    form_class = NoticeForm
    success_url = reverse_lazy('system:admin_office:notice_list')
    permission_required = 'user.change_notice'

    def form_valid(self, form):
        response = super().form_valid(form)
        if form.cleaned_data.get('target_departments'):
            form.instance.target_departments.set(
                form.cleaned_data['target_departments'])
        else:
            form.instance.target_departments.clear()
        if form.cleaned_data.get('target_users'):
            form.instance.target_users.set(form.cleaned_data['target_users'])
        else:
            form.instance.target_users.clear()

        # 检查是否是 AJAX 请求
        if self.request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'code': 200,
                'message': '公告更新成功',
                'id': form.instance.id
            })

        messages.success(self.request, '公告更新成功')
        return response


class NoticeDeleteView(
        AjaxDeleteMixin, LoginRequiredMixin, PermissionRequiredMixin, DeleteView):
    """删除公告视图"""
    model = Notice
    permission_required = 'user.delete_notice'

    def delete(self, request, *args, **kwargs):
        notice = self.get_object()
        title = notice.title

        try:
            notice.delete()
            messages.success(request, f'公告"{title}"已删除')
            return JsonResponse({'code': 200, 'message': f'公告"{title}"已删除'})
        except Exception as e:
            return JsonResponse({'code': 400, 'message': f'删除失败: {str(e)}'})

    def get_success_url(self):
        return reverse_lazy('system:admin_office:notice_list')


class NoticeDetailView(
        LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    """公告详情视图"""
    model = Notice
    template_name = 'notice/detail.html'
    context_object_name = 'notice'
    permission_required = 'user.view_notice'


class NoticePublishView(
        LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """发布公告视图"""
    model = Notice
    fields = []
    permission_required = 'user.change_notice'

    def post(self, request, *args, **kwargs):
        notice = self.get_object()
        notice.is_published = True
        notice.save()

        try:
            NoticeNotificationService.notify_new_notice(notice, request.user)
            message = '公告发布成功，通知已发送'
        except Exception as e:
            message = f'公告发布成功，但发送通知失败: {str(e)}'

        messages.success(request, message)
        return JsonResponse({'code': 200, 'message': message})


class MeetingRoomListView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """会议室列表视图"""
    model = MeetingRoom
    template_name = 'meeting/room.html'
    permission_required = 'user.view_meeting_room'

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name)

    def post(self, request, *args, **kwargs):
        return self.datalist(request)

    def datalist(self, request):
        """会议室数据列表API"""
        try:
            try:
                payload = json.loads(request.body or '{}')
            except (TypeError, ValueError):
                payload = request.POST
            keywords = str(payload.get('keywords', '')).strip()
            rooms = MeetingRoom.objects.all()
            if keywords:
                rooms = rooms.filter(
                    models.Q(name__icontains=keywords) |
                    models.Q(code__icontains=keywords) |
                    models.Q(location__icontains=keywords)
                )
            rooms = rooms.order_by('-id')
            data = [{
                'id': room.id,
                'name': room.name,
                'code': room.code or '',
                'location': room.location or '',
                'capacity': room.capacity,
                'status': room.status,
                'status_display': '可用' if room.status == 'active' else '不可用',
                'equipment_list': room.equipment_list or '',
            } for room in rooms]
            return JsonResponse(
                {'code': 200, 'msg': 'success', 'data': data, 'count': len(data)})
        except Exception as e:
            return JsonResponse({'code': 500, 'msg': str(e)})


class MeetingRoomCreateView(
        AjaxFormResponseMixin, LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    """创建会议室视图"""
    model = MeetingRoom
    template_name = 'meeting/room_form.html'
    form_class = MeetingRoomForm
    success_url = reverse_lazy('system:admin_office:meeting_room_list')
    permission_required = 'user.add_meeting_room'

    def form_valid(self, form):
        messages.success(self.request, '会议室创建成功')
        return super().form_valid(form)


class MeetingRoomUpdateView(
        AjaxFormResponseMixin, LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """更新会议室视图"""
    model = MeetingRoom
    template_name = 'meeting/room_form.html'
    form_class = MeetingRoomForm
    success_url = reverse_lazy('system:admin_office:meeting_room_list')
    permission_required = 'user.change_meeting_room'

    def form_valid(self, form):
        messages.success(self.request, '会议室更新成功')
        return super().form_valid(form)


class MeetingRoomDeleteView(
        AjaxDeleteMixin, LoginRequiredMixin, PermissionRequiredMixin, DeleteView):
    """删除会议室视图"""
    model = MeetingRoom
    template_name = 'meeting/room_form.html'
    success_url = reverse_lazy('system:admin_office:meeting_room_list')
    permission_required = 'user.delete_meeting_room'

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '会议室删除成功')
        response = super().delete(request, *args, **kwargs)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'code': 200, 'msg': '会议室删除成功'})
        return response


class MeetingReservationListView(LoginRequiredMixin, ListView):
    """会议室预订列表视图"""
    model = MeetingReservation
    template_name = 'meeting/reservation_list.html'
    context_object_name = 'page_obj'
    paginate_by = 20

    def get_queryset(self):
        queryset = super().get_queryset()
        # 普通用户只能看到自己的预订
        queryset = owned_application_queryset(self.request.user, queryset, 'organizer')
        return queryset.order_by('-start_time', '-created_at')


class MeetingReservationCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建会议室预订视图"""
    model = MeetingReservation
    template_name = 'meeting/reservation_form.html'
    form_class = MeetingReservationForm
    success_url = reverse_lazy('system:admin_office:meeting_reservation_list')

    def form_valid(self, form):
        form.instance.organizer = self.request.user
        messages.success(self.request, '会议室预订申请已提交')
        return super().form_valid(form)


class MeetingReservationUpdateView(AjaxFormResponseMixin, ApplicationOwnerMixin, LoginRequiredMixin, UpdateView):
    """更新会议室预订视图"""
    model = MeetingReservation
    owner_field = 'organizer'
    template_name = 'meeting/reservation_form.html'
    form_class = MeetingReservationForm
    success_url = reverse_lazy('system:admin_office:meeting_reservation_list')

    def form_valid(self, form):
        messages.success(self.request, '会议室预订更新成功')
        return super().form_valid(form)


class MeetingReservationDeleteView(AjaxDeleteMixin, ApplicationOwnerMixin, LoginRequiredMixin, DeleteView):
    """删除会议室预订视图"""
    model = MeetingReservation
    owner_field = 'organizer'
    template_name = 'meeting/reservation_list.html'
    success_url = reverse_lazy('system:admin_office:meeting_reservation_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '会议室预订删除成功')
        return super().delete(request, *args, **kwargs)


class MeetingReservationApproveView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """审批会议室预订视图"""
    model = MeetingReservation
    fields = []
    permission_required = 'user.change_meeting_room'

    def post(self, request, *args, **kwargs):
        reservation = self.get_object()
        if reservation.status != 'pending':
            return JsonResponse({'code': 400, 'msg': '仅待审核预约可以审批'}, status=400)
        reservation.status = 'approved'
        reservation.save()
        messages.success(request, '会议室预订已批准')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 0, 'msg': '会议室预订已批准', 'data': {'id': reservation.pk}})
        return redirect('system:admin_office:meeting_reservation_list')


class MeetingReservationRejectView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """拒绝会议室预订视图"""
    model = MeetingReservation
    fields = []
    permission_required = 'user.change_meeting_room'

    def post(self, request, *args, **kwargs):
        reservation = self.get_object()
        if reservation.status != 'pending':
            return JsonResponse({'code': 400, 'msg': '仅待审核预约可以审批'}, status=400)
        reservation.status = 'rejected'
        reservation.save()
        messages.success(request, '会议室预订已拒绝')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 0, 'msg': '会议室预订已拒绝', 'data': {'id': reservation.pk}})
        return redirect('system:admin_office:meeting_reservation_list')


class SealListView(LoginRequiredMixin, ListView):
    """印章列表视图"""
    model = Seal
    template_name = 'seal/list.html'
    context_object_name = 'seals'
    paginate_by = 20


class SealCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建印章视图"""
    model = Seal
    template_name = 'seal/form.html'
    form_class = SealForm
    success_url = reverse_lazy('system:admin_office:seal_list')

    def form_valid(self, form):
        messages.success(self.request, '印章创建成功')
        return super().form_valid(form)


class SealUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新印章视图"""
    model = Seal
    template_name = 'seal/form.html'
    form_class = SealForm
    success_url = reverse_lazy('system:admin_office:seal_list')

    def form_valid(self, form):
        messages.success(self.request, '印章更新成功')
        return super().form_valid(form)


class SealDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除印章视图"""
    model = Seal
    template_name = 'seal/list.html'
    success_url = reverse_lazy('system:admin_office:seal_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '印章删除成功')
        return super().delete(request, *args, **kwargs)


class SealApplicationListView(LoginRequiredMixin, ListView):
    """印章申请列表视图"""
    model = SealApplication
    template_name = 'seal/application_list.html'
    context_object_name = 'applications'
    paginate_by = 20

    def get_queryset(self):
        queryset = super().get_queryset()
        # 普通用户只能看到自己的申请
        queryset = owned_application_queryset(self.request.user, queryset, 'applicant')
        return queryset.order_by('-created_at')


class SealApplicationCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建印章申请视图"""
    model = SealApplication
    template_name = 'seal/application_form.html'
    form_class = SealApplicationForm
    success_url = reverse_lazy('system:admin_office:seal_application_list')

    def form_valid(self, form):
        form.instance.applicant = self.request.user
        messages.success(self.request, '印章申请已提交')
        return super().form_valid(form)


class SealApplicationUpdateView(AjaxFormResponseMixin, ApplicationOwnerMixin, LoginRequiredMixin, UpdateView):
    """更新印章申请视图"""
    model = SealApplication
    owner_field = 'applicant'
    template_name = 'seal/application_form.html'
    form_class = SealApplicationForm
    success_url = reverse_lazy('system:admin_office:seal_application_list')

    def form_valid(self, form):
        messages.success(self.request, '印章申请更新成功')
        return super().form_valid(form)


class SealApplicationDeleteView(AjaxDeleteMixin, ApplicationOwnerMixin, LoginRequiredMixin, DeleteView):
    """删除印章申请视图"""
    model = SealApplication
    owner_field = 'applicant'
    template_name = 'seal/application_list.html'
    success_url = reverse_lazy('system:admin_office:seal_application_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '印章申请删除成功')
        return super().delete(request, *args, **kwargs)


class SealApplicationApproveView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """审批印章申请视图"""
    model = SealApplication
    fields = []
    permission_required = 'user.change_seal_application'

    def post(self, request, *args, **kwargs):
        application = self.get_object()
        if application.status != 'pending':
            return JsonResponse({'code': 400, 'msg': '仅待审核用印申请可以审批'}, status=400)
        application.status = 'approved'
        application.approver = request.user
        application.approve_time = timezone.now()
        application.save()
        messages.success(request, '印章申请已批准')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 0, 'msg': '印章申请已批准', 'data': {'id': application.pk}})
        return redirect('system:admin_office:seal_application_list')


class SealApplicationRejectView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """拒绝印章申请视图"""
    model = SealApplication
    fields = []
    permission_required = 'user.change_seal_application'

    def post(self, request, *args, **kwargs):
        application = self.get_object()
        if application.status != 'pending':
            return JsonResponse({'code': 400, 'msg': '仅待审核用印申请可以审批'}, status=400)
        application.status = 'rejected'
        application.approver = request.user
        application.approve_time = timezone.now()
        application.save()
        messages.success(request, '印章申请已拒绝')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 0, 'msg': '印章申请已拒绝', 'data': {'id': application.pk}})
        return redirect('system:admin_office:seal_application_list')


class DocumentListView(LoginRequiredMixin, ListView):
    """公文列表视图"""
    model = Document
    template_name = 'document/list.html'
    context_object_name = 'documents'
    paginate_by = 20

    def get_queryset(self):
        queryset = super().get_queryset()
        # 根据权限过滤数据
        if not self.request.user.is_superuser:
            queryset = queryset.filter(status='published')
        return queryset.order_by('-created_at')


class DocumentCreateView(LoginRequiredMixin, CreateView):
    """创建公文视图"""
    model = Document
    template_name = 'document/form.html'
    form_class = DocumentForm
    success_url = reverse_lazy('system:admin_office:document_list')

    def form_valid(self, form):
        form.instance.author = self.request.user
        messages.success(self.request, '公文创建成功')
        return super().form_valid(form)


class DocumentUpdateView(LoginRequiredMixin, UpdateView):
    """更新公文视图"""
    model = Document
    template_name = 'document/form.html'
    form_class = DocumentForm
    success_url = reverse_lazy('system:admin_office:document_list')

    def form_valid(self, form):
        messages.success(self.request, '公文更新成功')
        return super().form_valid(form)


class DocumentDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除公文视图"""
    model = Document
    template_name = 'document/list.html'
    success_url = reverse_lazy('system:admin_office:document_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '公文删除成功')
        return super().delete(request, *args, **kwargs)


class DocumentDetailView(LoginRequiredMixin, DetailView):
    """公文详情视图"""
    model = Document
    template_name = 'document/detail.html'
    context_object_name = 'document'


class DocumentSubmitView(LoginRequiredMixin, UpdateView):
    """提交公文视图"""
    model = Document
    fields = []

    def post(self, request, *args, **kwargs):
        document = self.get_object()
        document.status = 'pending'
        document.save()
        messages.success(request, '公文已提交审核')
        return redirect('system:admin_office:document_list')


class DocumentApproveView(LoginRequiredMixin, UpdateView):
    """审批公文视图"""
    model = Document
    fields = []

    def post(self, request, *args, **kwargs):
        document = self.get_object()
        document.status = 'approved'
        document.current_reviewer = request.user
        document.save(update_fields=['status', 'current_reviewer', 'updated_at'])
        DocumentReview.objects.update_or_create(
            document=document, reviewer=request.user,
            defaults={
                'review_order': 1,
                'result': 'approved',
                'comment': request.POST.get('comment', ''),
                'review_time': timezone.now(),
            },
        )
        messages.success(request, '公文已批准')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or (request.content_type or '').startswith('application/json'):
            return JsonResponse({'code': 0, 'message': '公文已批准'})
        return redirect('system:admin_office:document_list')


class DocumentRejectView(LoginRequiredMixin, UpdateView):
    """拒绝公文视图"""
    model = Document
    fields = []

    def post(self, request, *args, **kwargs):
        document = self.get_object()
        result = request.POST.get('result', 'rejected')
        if result not in {'rejected', 'returned'}:
            result = 'rejected'
        document.status = 'draft' if result == 'returned' else 'rejected'
        document.current_reviewer = request.user
        document.save(update_fields=['status', 'current_reviewer', 'updated_at'])
        DocumentReview.objects.update_or_create(
            document=document, reviewer=request.user,
            defaults={
                'review_order': 1,
                'result': result,
                'comment': request.POST.get('comment', ''),
                'review_time': timezone.now(),
            },
        )
        messages.success(request, '公文已退回修改' if result == 'returned' else '公文已拒绝')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or (request.content_type or '').startswith('application/json'):
            return JsonResponse({'code': 0, 'message': '公文已退回修改' if result == 'returned' else '公文已拒绝'})
        return redirect('system:admin_office:document_list')


class DocumentPublishView(LoginRequiredMixin, UpdateView):
    """发布公文视图"""
    model = Document
    fields = []

    def post(self, request, *args, **kwargs):
        document = self.get_object()
        document.status = 'published'
        document.save()
        messages.success(request, '公文已发布')
        return redirect('system:admin_office:document_list')


class DocumentCategoryListView(LoginRequiredMixin, ListView):
    """公文分类列表视图"""
    model = DocumentCategory
    template_name = 'document/category_list.html'
    context_object_name = 'categories'
    paginate_by = 20


class DocumentCategoryCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建公文分类视图"""
    model = DocumentCategory
    template_name = 'document/category_list.html'
    form_class = DocumentCategoryForm
    success_url = reverse_lazy('system:admin_office:document_category_list')

    def form_valid(self, form):
        messages.success(self.request, '公文分类创建成功')
        return super().form_valid(form)


class DocumentCategoryUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新公文分类视图"""
    model = DocumentCategory
    template_name = 'document/category_list.html'
    form_class = DocumentCategoryForm
    success_url = reverse_lazy('system:admin_office:document_category_list')

    def form_valid(self, form):
        messages.success(self.request, '公文分类更新成功')
        return super().form_valid(form)


class DocumentCategoryDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除公文分类视图"""
    model = DocumentCategory
    template_name = 'document/category_list.html'
    success_url = reverse_lazy('system:admin_office:document_category_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '公文分类删除成功')
        return super().delete(request, *args, **kwargs)


class AssetListView(LoginRequiredMixin, ListView):
    """资产列表视图"""
    model = Asset
    template_name = 'asset/list.html'
    context_object_name = 'assets'
    paginate_by = 20

    def get_queryset(self):
        return super().get_queryset().select_related('category', 'brand', 'responsible_person', 'department')


class AssetCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建资产视图"""
    model = Asset
    template_name = 'asset/form.html'
    form_class = AssetForm
    success_url = reverse_lazy('system:admin_office:asset_list')

    def form_valid(self, form):
        messages.success(self.request, '资产创建成功')
        return super().form_valid(form)


class AssetUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新资产视图"""
    model = Asset
    template_name = 'asset/form.html'
    form_class = AssetForm
    success_url = reverse_lazy('system:admin_office:asset_list')

    def form_valid(self, form):
        messages.success(self.request, '资产更新成功')
        return super().form_valid(form)


class AssetDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除资产视图"""
    model = Asset
    template_name = 'asset/list.html'
    success_url = reverse_lazy('system:admin_office:asset_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '资产删除成功')
        response = super().delete(request, *args, **kwargs)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 0, 'msg': '资产删除成功'})
        return response


class AssetRepairListView(LoginRequiredMixin, ListView):
    """资产维修记录列表视图"""
    model = AssetRepair
    template_name = 'asset/repair_list.html'
    context_object_name = 'repairs'
    paginate_by = 20


class AssetRepairCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建资产维修记录视图"""
    model = AssetRepair
    template_name = 'asset/repair_form.html'
    form_class = AssetRepairForm
    success_url = reverse_lazy('system:admin_office:asset_repair_list')

    def form_valid(self, form):
        form.instance.reporter = self.request.user
        messages.success(self.request, '资产维修申请已提交')
        return super().form_valid(form)


class AssetRepairUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新资产维修记录视图"""
    model = AssetRepair
    template_name = 'asset/repair_form.html'
    form_class = AssetRepairForm
    success_url = reverse_lazy('system:admin_office:asset_repair_list')

    def form_valid(self, form):
        messages.success(self.request, '资产维修记录更新成功')
        return super().form_valid(form)


class AssetRepairDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除资产维修记录视图"""
    model = AssetRepair
    template_name = 'asset/repair_list.html'
    success_url = reverse_lazy('system:admin_office:asset_repair_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '资产维修删除成功')
        return super().delete(request, *args, **kwargs)


class AssetRepairCompleteView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """完成资产维修视图"""
    model = AssetRepair
    fields = []
    permission_required = 'user.change_asset_repair'

    def post(self, request, *args, **kwargs):
        repair = self.get_object()
        if repair.status not in {'pending', 'processing'}:
            return JsonResponse({'code': 400, 'msg': '当前维修状态不能确认完成'}, status=400)
        repair.status = 'completed'
        repair.complete_time = timezone.now()
        repair.save()
        messages.success(request, '资产维修已完成')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'code': 0, 'msg': '资产维修已完成', 'data': {'id': repair.pk}})
        return redirect('system:admin_office:asset_repair_list')


class VehicleListView(LoginRequiredMixin, ListView):
    """车辆列表视图"""
    model = Vehicle
    template_name = 'vehicle/list.html'
    context_object_name = 'vehicles'
    paginate_by = 20


class VehicleCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建车辆视图"""
    model = Vehicle
    template_name = 'vehicle/form.html'
    form_class = VehicleForm
    success_url = reverse_lazy('system:admin_office:vehicle_list')

    def form_valid(self, form):
        messages.success(self.request, '车辆创建成功')
        return super().form_valid(form)


class VehicleUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新车辆视图"""
    model = Vehicle
    template_name = 'vehicle/form.html'
    form_class = VehicleForm
    success_url = reverse_lazy('system:admin_office:vehicle_list')

    def form_valid(self, form):
        messages.success(self.request, '车辆更新成功')
        return super().form_valid(form)


class VehicleDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除车辆视图"""
    model = Vehicle
    template_name = 'vehicle/list.html'
    success_url = reverse_lazy('system:admin_office:vehicle_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '车辆删除成功')
        return super().delete(request, *args, **kwargs)


class VehicleMaintenanceListView(LoginRequiredMixin, ListView):
    """车辆保养记录列表视图"""
    model = VehicleMaintenance
    template_name = 'vehicle/maintenance_list.html'
    context_object_name = 'maintenances'
    paginate_by = 20


class VehicleMaintenanceCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建车辆保养记录视图"""
    model = VehicleMaintenance
    template_name = 'vehicle/maintenance_form.html'
    form_class = VehicleMaintenanceForm
    success_url = reverse_lazy('system:admin_office:vehicle_maintenance_list')

    def form_valid(self, form):
        form.instance.operator = self.request.user
        messages.success(self.request, '车辆保养记录创建成功')
        return super().form_valid(form)


class VehicleMaintenanceUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新车辆保养记录视图"""
    model = VehicleMaintenance
    template_name = 'vehicle/maintenance_form.html'
    form_class = VehicleMaintenanceForm
    success_url = reverse_lazy('system:admin_office:vehicle_maintenance_list')

    def form_valid(self, form):
        messages.success(self.request, '车辆保养记录更新成功')
        return super().form_valid(form)


class VehicleMaintenanceDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除车辆保养记录视图"""
    model = VehicleMaintenance
    template_name = 'vehicle/maintenance_list.html'
    success_url = reverse_lazy('system:admin_office:vehicle_maintenance_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '车辆保养记录删除成功')
        return super().delete(request, *args, **kwargs)


class VehicleFeeListView(LoginRequiredMixin, ListView):
    """车辆费用记录列表视图"""
    model = VehicleFee
    template_name = 'vehicle/fee_list.html'
    context_object_name = 'fees'
    paginate_by = 20


class VehicleFeeCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建车辆费用视图"""
    model = VehicleFee
    template_name = 'vehicle/fee_form.html'
    form_class = VehicleFeeForm
    success_url = reverse_lazy('system:admin_office:vehicle_fee_list')

    def form_valid(self, form):
        form.instance.operator = self.request.user
        messages.success(self.request, '车辆费用记录已创建')
        return super().form_valid(form)


class VehicleFeeUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新车辆费用视图"""
    model = VehicleFee
    template_name = 'vehicle/fee_form.html'
    form_class = VehicleFeeForm
    success_url = reverse_lazy('system:admin_office:vehicle_fee_list')

    def form_valid(self, form):
        messages.success(self.request, '车辆费用记录更新成功')
        return super().form_valid(form)


class VehicleFeeDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除车辆费用视图"""
    model = VehicleFee
    template_name = 'vehicle/fee_list.html'
    success_url = reverse_lazy('system:admin_office:vehicle_fee_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '车辆费用记录删除成功')
        return super().delete(request, *args, **kwargs)


class VehicleOilListView(LoginRequiredMixin, ListView):
    """车辆加油记录列表视图"""
    model = VehicleOil
    template_name = 'vehicle/oil_list.html'
    context_object_name = 'oils'
    paginate_by = 20


class VehicleOilCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建车辆加油记录视图"""
    model = VehicleOil
    template_name = 'vehicle/oil_form.html'
    form_class = VehicleOilForm
    success_url = reverse_lazy('system:admin_office:vehicle_oil_list')

    def form_valid(self, form):
        form.instance.operator = self.request.user
        messages.success(self.request, '车辆加油记录已创建')
        return super().form_valid(form)


class VehicleOilUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新车辆加油记录视图"""
    model = VehicleOil
    template_name = 'vehicle/oil_form.html'
    form_class = VehicleOilForm
    success_url = reverse_lazy('system:admin_office:vehicle_oil_list')

    def form_valid(self, form):
        messages.success(self.request, '车辆加油记录更新成功')
        return super().form_valid(form)


class VehicleOilDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除车辆加油记录视图"""
    model = VehicleOil
    template_name = 'vehicle/oil_list.html'
    success_url = reverse_lazy('system:admin_office:vehicle_oil_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '车辆加油记录删除成功')
        return super().delete(request, *args, **kwargs)


class GenerateAssetNumberView(LoginRequiredMixin, View):
    """生成资产编号API"""

    def get(self, request):
        from django.utils import timezone

        prefix = 'ZC'
        year = timezone.now().strftime('%Y')

        existing_numbers = Asset.objects.filter(
            asset_number__startswith=f'{prefix}{year}'
        ).values_list('asset_number', flat=True)

        if existing_numbers:
            max_seq = 0
            for num in existing_numbers:
                try:
                    seq_str = num.replace(f'{prefix}{year}', '')
                    if seq_str.isdigit():
                        seq = int(seq_str)
                        if seq > max_seq:
                            max_seq = seq
                except (ValueError, AttributeError):
                    continue
            new_seq = max_seq + 1
        else:
            new_seq = 1

        new_number = f'{prefix}{year}{str(new_seq).zfill(4)}'

        return JsonResponse({
            'code': 200,
            'data': {
                'asset_number': new_number
            }
        })


class AssetCategoryListView(LoginRequiredMixin, ListView):
    """资产分类列表视图"""
    model = AssetCategory
    template_name = 'asset/category_list.html'
    context_object_name = 'categories'
    paginate_by = 20


class AssetCategoryCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建资产分类视图"""
    model = AssetCategory
    template_name = 'asset/category_form.html'
    fields = ['code', 'name', 'description', 'is_active']
    success_url = reverse_lazy('system:admin_office:asset_category_list')

    def form_valid(self, form):
        messages.success(self.request, '资产分类创建成功')
        return super().form_valid(form)


class AssetCategoryUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新资产分类视图"""
    model = AssetCategory
    template_name = 'asset/category_form.html'
    fields = ['code', 'name', 'description', 'is_active']
    success_url = reverse_lazy('system:admin_office:asset_category_list')

    def form_valid(self, form):
        messages.success(self.request, '资产分类更新成功')
        return super().form_valid(form)


class AssetCategoryDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除资产分类视图"""
    model = AssetCategory
    template_name = 'asset/category_list.html'
    success_url = reverse_lazy('system:admin_office:asset_category_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '资产分类删除成功')
        return super().delete(request, *args, **kwargs)


class AssetBrandListView(LoginRequiredMixin, ListView):
    """资产品牌列表视图"""
    model = AssetBrand
    template_name = 'asset/brand_list.html'
    context_object_name = 'brands'
    paginate_by = 20


class AssetBrandCreateView(AjaxFormResponseMixin, LoginRequiredMixin, CreateView):
    """创建资产品牌视图"""
    model = AssetBrand
    template_name = 'asset/brand_form.html'
    fields = ['code', 'name', 'description', 'is_active']
    success_url = reverse_lazy('system:admin_office:asset_brand_list')

    def form_valid(self, form):
        messages.success(self.request, '资产品牌创建成功')
        return super().form_valid(form)


class AssetBrandUpdateView(AjaxFormResponseMixin, LoginRequiredMixin, UpdateView):
    """更新资产品牌视图"""
    model = AssetBrand
    template_name = 'asset/brand_form.html'
    fields = ['code', 'name', 'description', 'is_active']
    success_url = reverse_lazy('system:admin_office:asset_brand_list')

    def form_valid(self, form):
        messages.success(self.request, '资产品牌更新成功')
        return super().form_valid(form)


class AssetBrandDeleteView(AjaxDeleteMixin, LoginRequiredMixin, DeleteView):
    """删除资产品牌视图"""
    model = AssetBrand
    template_name = 'asset/brand_list.html'
    success_url = reverse_lazy('system:admin_office:asset_brand_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, '资产品牌删除成功')
        return super().delete(request, *args, **kwargs)


class AssetCategoryDataAPIView(LoginRequiredMixin, View):
    """资产分类数据API"""

    def get(self, request):
        try:
            keyword = request.GET.get('keyword', '')
            status = request.GET.get('status', '')
            page = int(request.GET.get('page', 1))
            page_size = int(request.GET.get('page_size', 10))

            queryset = AssetCategory.objects.all()

            if keyword:
                queryset = queryset.filter(
                    models.Q(name__icontains=keyword) |
                    models.Q(code__icontains=keyword)
                )

            if status:
                is_active = status == '1'
                queryset = queryset.filter(is_active=is_active)

            total_count = queryset.count()
            start = (page - 1) * page_size
            end = start + page_size
            categories = queryset.order_by('-created_at')[start:end]

            data = [{
                'id': cat.id,
                'code': cat.code,
                'name': cat.name,
                'description': cat.description or '',
                'is_active': cat.is_active,
                'create_time': cat.created_at.strftime('%Y-%m-%d %H:%M') if cat.created_at else '-'
            } for cat in categories]

            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'data': data,
                'count': total_count
            })
        except Exception as e:
            return JsonResponse({
                'code': 500,
                'msg': str(e)
            })


class AssetCategoryDeleteAPIView(LoginRequiredMixin, View):
    """资产分类删除API"""

    def delete(self, request, pk):
        try:
            category = AssetCategory.objects.get(pk=pk)
            category.delete()
            return JsonResponse({'code': 0, 'msg': '删除成功'})
        except AssetCategory.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '分类不存在'})
        except Exception as e:
            return JsonResponse({'code': 500, 'msg': str(e)})

    def post(self, request, pk):
        return self.delete(request, pk)


class AssetBrandDataAPIView(LoginRequiredMixin, View):
    """资产品牌数据API"""

    def get(self, request):
        try:
            keyword = request.GET.get('keyword', '')
            status = request.GET.get('status', '')
            page = int(request.GET.get('page', 1))
            page_size = int(request.GET.get('page_size', 10))

            queryset = AssetBrand.objects.all()

            if keyword:
                queryset = queryset.filter(
                    models.Q(name__icontains=keyword) |
                    models.Q(code__icontains=keyword)
                )

            if status:
                is_active = status == '1'
                queryset = queryset.filter(is_active=is_active)

            total_count = queryset.count()
            start = (page - 1) * page_size
            end = start + page_size
            brands = queryset.order_by('-created_at')[start:end]

            data = [{
                'id': brand.id,
                'code': brand.code,
                'name': brand.name,
                'description': brand.description or '',
                'is_active': brand.is_active,
                'create_time': brand.created_at.strftime('%Y-%m-%d %H:%M') if brand.created_at else '-'
            } for brand in brands]

            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'data': data,
                'count': total_count
            })
        except Exception as e:
            return JsonResponse({
                'code': 500,
                'msg': str(e)
            })


class AssetBrandDeleteAPIView(LoginRequiredMixin, View):
    """资产品牌删除API"""

    def delete(self, request, pk):
        try:
            brand = AssetBrand.objects.get(pk=pk)
            brand.delete()
            return JsonResponse({'code': 0, 'msg': '删除成功'})
        except AssetBrand.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '品牌不存在'})
        except Exception as e:
            return JsonResponse({'code': 500, 'msg': str(e)})

    def post(self, request, pk):
        return self.delete(request, pk)
