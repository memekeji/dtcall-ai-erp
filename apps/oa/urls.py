from django.urls import path
from django.views.generic import RedirectView
from . import views, ai_views
from .workforce_views import EDITORS, SECTIONS, workforce, workforce_editor

urlpatterns = [
    path(
        'meeting/datalist/',
        views.MeetingView.as_view(),
        name='meeting_datalist'),
    path(
        'meeting/list/',
        views.MeetingListView.as_view(),
        name='meeting_record_list'),
    path(
        'meeting/view/<int:pk>/',
        views.MeetingView.as_view(),
        name='meeting_view'),
    path(
        'meeting/delete/',
        views.MeetingView.as_view(),
        name='meeting_delete'),
    path(
        'meeting/apply/',
        views.MeetingApplyView.as_view(),
        name='meeting_apply'),
    path(
        'meeting/get_info/<int:pk>/',
        views.MeetingView.as_view(),
        name='meeting_get_info'),
    path(
        'meeting/update_summary/',
        views.MeetingView.as_view(),
        name='meeting_update_summary'),
    path(
        'meeting/minutes/',
        views.MeetingMinutesView.as_view(),
        name='meeting_minutes'),
    path('meeting/rooms/', views.get_meeting_rooms, name='meeting_rooms'),

    path('schedule/', views.ScheduleView.as_view(), name='oa_schedule'),
    path(
        'schedule/add/',
        views.ScheduleAddView.as_view(),
        name='oa_schedule_add'),
    path(
        'schedule/calendar/',
        views.ScheduleView.as_view(),
        name='oa_schedule_calendar'),
    path(
        'schedule/view/<int:id>/',
        views.ScheduleView.as_view(),
        name='oa_schedule_view'),
    path(
        'schedule/delete/<int:id>/',
        views.ScheduleView.as_view(),
        name='oa_schedule_delete'),
    path(
        'message/list/',
        RedirectView.as_view(url='/message/page/', permanent=True),
        name='message_list'),
    path(
        'message/view/<int:id>/',
        RedirectView.as_view(url='/message/page/', permanent=True),
        name='message_view'),
    path('approval/list/', views.ApprovalView.as_view(), name='approval_list'),
    path(
        'approval/submit/<int:id>/',
        views.ApprovalView.as_view(),
        name='approval_submit'),

    path(
        'ai/meeting-summary/<int:meeting_id>/',
        ai_views.ai_meeting_summary,
        name='ai_meeting_summary'),
    path(
        'ai/meeting-action-items/<int:meeting_id>/',
        ai_views.ai_meeting_action_items,
        name='ai_meeting_action_items'),

    path('upload/audio/', views.upload_audio, name='upload_audio'),
    path('meeting/save-audio/', views.save_audio, name='save_audio'),
    path(
        'meeting/create-temp/',
        views.create_temp_meeting,
        name='create_temp_meeting'),

    path('user/all/', views.get_all_users, name='all_users'),
]

for route in urlpatterns:
    if route.name in {'meeting_record_list', 'meeting_datalist', 'meeting_view', 'meeting_get_info'}:
        route.callback.permission_required = 'user.view_meeting_record'

for section, (_, permission) in SECTIONS.items():
    def section_view(request, key=section):
        return workforce(request, key)
    section_view.permission_required = f'user.{permission}'
    urlpatterns.append(path(f'{section}/', section_view, name='workforce_' + section.replace('/', '_')))

for section, editors in EDITORS.items():
    for action in editors:
        urlpatterns.append(path(f'{section}/{action}/', workforce_editor, {'section': section, 'action': action},
                                 name='workforce_editor_' + section.replace('/', '_') + '_' + action))

urlpatterns.append(path('attendance/manage/rule/<int:rule_id>/', workforce_editor,
                        {'section': 'attendance/manage', 'action': 'rule'}, name='workforce_rule_edit'))
urlpatterns.append(path('attendance/<int:day_id>/correction/', workforce_editor,
                        {'section': 'attendance', 'action': 'correct'}, name='workforce_correction_create'))
