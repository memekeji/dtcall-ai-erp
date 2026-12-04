from functools import partial

from django.urls import path, include
from django.views.generic import RedirectView
from . import views, ai_views

app_name = 'project'

urlpatterns = [
    # API路由
    path('api/', include('apps.project.api_urls')),
    # 项目管理路由
    path('', views.ProjectListView.as_view(), name='project_list'),
    path('list/', views.ProjectListView.as_view(), name='project_list_page'),
    path('datalist/', views.ProjectListView.as_view(), name='project_datalist'),
    path(
        'detail/<int:project_id>/',
        views.ProjectDetailView.as_view(),
        name='project_detail'),
    path('add/', views.ProjectAddView.as_view(), name='project_add'),
    path(
        'edit/<int:project_id>/',
        views.ProjectEditView.as_view(),
        name='project_edit'),
    path(
        'delete/<int:project_id>/',
        views.ProjectDeleteView.as_view(),
        name='project_delete'),

    # 项目分类管理路由
    path(
        'category/',
        views.ProjectCategoryListView.as_view(),
        name='project_category_list'),
    path(
        'category/datalist/',
        views.ProjectCategoryListView.as_view(),
        name='project_category_datalist'),
    path(
        'category/add/',
        views.ProjectCategoryAddView.as_view(),
        name='project_category_add'),
    path(
        'category/edit/<int:category_id>/',
        views.ProjectCategoryEditView.as_view(),
        name='project_category_edit'),
    path('category/delete/<int:category_id>/',
         views.ProjectCategoryDeleteView.as_view(),
         name='project_category_delete'),

    # 项目阶段管理路由
    path('stage/', views.project_stage_list, name='project_stage_list'),
    path('stage/add/', partial(views.project_stage_form), name='project_stage_add'),
    path(
        'stage/edit/<int:pk>/',
        views.project_stage_form,
        name='project_stage_edit'),

    # 工作类型管理路由
    path('worktype/', views.work_type_list, name='work_type_list'),
    path('worktype/add/', partial(views.work_type_form), name='work_type_add'),
    path(
        'worktype/edit/<int:pk>/',
        views.work_type_form,
        name='work_type_edit'),

    # 项目文档路由
    path(
        'document/',
        views.ProjectDocumentListView.as_view(),
        name='project_document'),
    path(
        'document/datalist/',
        views.ProjectDocumentListView.as_view(),
        name='project_document_datalist'),
    path(
        'document/add/',
        views.ProjectDocumentAddView.as_view(),
        name='project_document_add'),
    path(
        'document/edit/<int:doc_id>/',
        views.ProjectDocumentEditView.as_view(),
        name='project_document_edit'),
    path('document/delete/<int:doc_id>/',
         views.ProjectDocumentDeleteView.as_view(),
         name='project_document_delete'),
    path('document/detail/<int:doc_id>/',
         views.ProjectDocumentDetailView.as_view(),
         name='project_document_detail'),
    path('document/onlyoffice/<int:doc_id>/',
         views.ProjectDocumentOnlyOfficeEditorView.as_view(),
         name='project_document_onlyoffice'),
    path('document/onlyoffice/config/<int:doc_id>/',
         views.ProjectDocumentOnlyOfficeConfigView.as_view(),
         name='project_document_onlyoffice_config'),
    path('document/onlyoffice/file/',
         views.ProjectDocumentOnlyOfficeFileView.as_view(),
         name='project_document_onlyoffice_file'),
    path('document/onlyoffice/callback/<int:doc_id>/',
         views.ProjectDocumentOnlyOfficeCallbackView.as_view(),
         name='project_document_onlyoffice_callback'),
    path('document/onlyoffice/temp/',
         views.ProjectDocumentTempOnlyOfficeEditorView.as_view(),
         name='project_document_temp_onlyoffice'),
    path('document/onlyoffice/temp/config/',
         views.ProjectDocumentTempOnlyOfficeConfigView.as_view(),
         name='project_document_temp_onlyoffice_config'),
    path(
        'document/upload/',
        views.ProjectDocumentUploadView.as_view(),
        name='project_document_upload'),

    # adm前缀的项目文档路由（解决前端POST重定向问题）
    path(
        'adm/project/document/',
        views.ProjectDocumentListView.as_view(),
        name='adm_project_document'),
    path('adm/project/document/datalist/',
         views.ProjectDocumentListView.as_view(),
         name='adm_project_document_datalist'),
    path('adm/project/document/add/',
         views.ProjectDocumentAddView.as_view(),
         name='adm_project_document_add'),
    path('adm/project/document/edit/<int:doc_id>/',
         views.ProjectDocumentEditView.as_view(),
         name='adm_project_document_edit'),
    path('adm/project/document/delete/<int:doc_id>/',
         views.ProjectDocumentDeleteView.as_view(),
         name='adm_project_document_delete'),
    path('adm/project/document/detail/<int:doc_id>/',
         views.ProjectDocumentDetailView.as_view(),
         name='adm_project_document_detail'),
    path('adm/project/document/upload/',
         views.ProjectDocumentUploadView.as_view(),
         name='adm_project_document_upload'),

    # AI分析功能 - 页面视图
    path('ai/progress-analysis/',
         RedirectView.as_view(url='/project/ai/risk-prediction/', permanent=True),
         name='ai_progress_analysis_page_default'),
    path('ai/progress-analysis/<int:project_id>/',
         RedirectView.as_view(url='/project/ai/risk-prediction/%(project_id)s/', permanent=True),
         name='ai_progress_analysis_page'),
    path('ai/risk-prediction/',
         ai_views.AIRiskPredictionView.as_view(),
         name='ai_risk_prediction_page_default'),
    path('ai/risk-prediction/<int:project_id>/',
         ai_views.AIRiskPredictionView.as_view(),
         name='ai_risk_prediction_page'),
    path('ai/risk-prediction/detail/<int:analysis_id>/',
         ai_views.AIRiskPredictionDetailView.as_view(),
         name='ai_risk_prediction_detail'),

    # AI分析功能 - API接口
    path(
        'api/ai/progress-analysis/<int:project_id>/',
        ai_views.ai_project_progress_analysis,
        name='ai_progress_analysis_api'),
    path(
        'api/ai/risk-prediction/<int:project_id>/',
        ai_views.ai_project_risk_prediction,
        name='ai_risk_prediction_api'),
]

_permissions = {
    'view_project': 'project_list project_list_page project_datalist',
    'view_project_detail': 'project_detail',
    'add_project': 'project_add', 'change_project': 'project_edit', 'delete_project': 'project_delete',
    'view_project_category': 'project_category_list project_category_datalist',
    'add_project_category': 'project_category_add', 'change_project_category': 'project_category_edit',
    'delete_project_category': 'project_category_delete',
    'view_project_stage': 'project_stage_list', 'add_project_stage': 'project_stage_add',
    'change_project_stage': 'project_stage_edit',
    'view_work_type': 'work_type_list', 'add_work_type': 'work_type_add', 'change_work_type': 'work_type_edit',
    'view_project_document': 'project_document project_document_datalist project_document_detail '
                             'project_document_onlyoffice project_document_onlyoffice_config',
    'add_project_document': 'project_document_add project_document_upload project_document_temp_onlyoffice '
                            'project_document_temp_onlyoffice_config',
    'change_project_document': 'project_document_edit', 'delete_project_document': 'project_document_delete',
    'view_risk_prediction': 'ai_risk_prediction_page_default ai_risk_prediction_page ai_risk_prediction_detail '
                            'ai_progress_analysis_api ai_risk_prediction_api',
}
_codes = {name: f'user.{code}' for code, names in _permissions.items() for name in names.split()}
for _route in urlpatterns:
    _code = _codes.get(getattr(_route, 'name', None) or '')
    if _code:
        # Declare class-based grants on the class so historical aliases use the same rule.
        getattr(_route.callback, 'view_class', _route.callback).permission_required = _code
