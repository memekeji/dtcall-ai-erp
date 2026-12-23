"""
URL configuration for dtcall project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/

历史兼容重定向已整体迁移至 dtcall/legacy_redirects.py，
本文件末尾以 urlpatterns += legacy_redirectpatterns 挂回，行为不变。
"""
from django.urls import path, include
from django.views.generic import RedirectView
import apps.user.views.captcha_views
from apps.user.views import admin_views
from apps.project import views as project_views
from apps.task.urls import urlpatterns as task_urlpatterns
from apps.system.views.database_setup_views import database_setup_view
from django.conf import settings
from django.conf.urls.static import static
# JWT认证视图
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView, TokenVerifyView

urlpatterns = [
    path('setup/database/', database_setup_view, name='database_setup'),
    path('favicon.ico', RedirectView.as_view(url='/static/img/favicon.ico')),
    # 根路径重定向到登录页面
    path('', RedirectView.as_view(url='/user/login/', permanent=False), name='home'),
    # 第三方应用
    path('captcha/', include('captcha.urls')),
    path('get-new-captcha/',
         apps.user.views.captcha_views.GetNewCaptchaView.as_view(),
         name='get-new-captcha'),

    # 核心应用路由
    path('user/', include('apps.user.urls', namespace='user')),  # 用户相关（登录、注册等）
    path('home/', include('apps.home.urls', namespace='home')),  # 首页相关

    # 业务应用路由
    # 历史兼容挂载，待 task 路由收敛后移除（adm/task/* 三处重复挂载之一）
    *[path('adm/task/' + str(route.pattern), route.callback)
      for route in task_urlpatterns if route.name not in {'ai_task_estimation', 'task_list'}
      and not route.name.endswith('_adm')],
    path('oa/', include('apps.oa.urls')),  # OA系统
    # path('', include('apps.department.urls')),  # 部门管理 - 已迁移到adm应用

    # 云盘模块
    path('disk/', include('apps.disk.urls', namespace='disk')),
    # 客户模块
    path('customer/', include('apps.customer.urls', namespace='customer')),
    path('marketing/', include('apps.marketing.urls', namespace='marketing')),
    # 自动客户采集
    path('spider/', include('apps.spider.urls', namespace='spider')),
    # 财务模块
    path('finance/', include('apps.finance.urls', namespace='finance')),
    # 薪资模块
    path('payroll/', include('apps.payroll.urls', namespace='payroll')),
    # 财务模块 - adm前缀（兼容旧路径）
    path('adm/finance/', include('apps.finance.urls', namespace='adm_finance')),
    # 直接映射报销管理视图，避免URL包含冲突
    path('reimbursement/', include('apps.finance.urls', namespace='reimbursement')),
    # 生产模块
    path('production/', include('apps.production.urls', namespace='production')),
    # 系统模块
    path('system/', include('apps.system.urls')),
    # 个人办公
    path('personal/', include('apps.personal.urls', namespace='personal')),
    path('position/', include('apps.position.urls')),
    # 部门管理API - 配置为system/department前缀
    path('system/department/', include('apps.department.urls')),
    # 合同管理
    path('contract/', include('apps.contract.urls', namespace='contract')),
    # 项目管理
    path('project/', include('apps.project.urls', namespace='project')),
    # 任务管理
    # 历史兼容挂载，待 task 路由收敛后移除（adm/task/* 三处重复挂载之二、之三）
    path('task/', include('apps.task.urls', namespace='task')),
    path('project/task/', include('apps.task.urls', namespace='project_task')),

    # 审批流程模块
    path('approval/', include('apps.approval.urls', namespace='approval')),

    # 消息通知模块
    path('message/', include('apps.message.urls', namespace='message')),

    # 登出
    path('logout/', admin_views.logout_view, name='logout'),

    # AI智能服务
    path('ai/', include('apps.ai.urls', namespace='ai')),
    # 库存模块
    path('inventory/', include('apps.inventory.urls', namespace='inventory')),
    # 公共接口
    path('common/', include('apps.common.urls', namespace='web_common')),
    # AI-HRBP人力资源
    path('hrbp/', include('apps.hrbp.urls', namespace='hrbp')),
    path('supply-chain/', include('apps.supply_chain.urls', namespace='supply_chain')),

    # adm/project 下真实视图路由（原与重定向墙混排，此处保留原相对顺序）
    path('adm/project/delete/<int:project_id>/', project_views.ProjectDeleteView.as_view(), name='adm_project_delete'),
    path('adm/project/document/', project_views.ProjectDocumentListView.as_view(), name='adm_project_document'),
    path('adm/project/document/datalist/', project_views.ProjectDocumentListView.as_view(), name='adm_project_document_datalist'),
    path('adm/project/document/add/', project_views.ProjectDocumentAddView.as_view(), name='adm_project_document_add'),
    path('adm/project/document/upload/', project_views.ProjectDocumentUploadView.as_view(), name='adm_project_document_upload'),
    path('adm/project/document/edit/<int:doc_id>/', project_views.ProjectDocumentEditView.as_view(), name='adm_project_document_edit'),
    path('adm/project/document/delete/<int:doc_id>/', project_views.ProjectDocumentDeleteView.as_view(), name='adm_project_document_delete'),
    path('adm/project/document/detail/<int:doc_id>/', project_views.ProjectDocumentDetailView.as_view(), name='adm_project_document_detail'),

    # API路由
    path('api/', include('apps.contract.api_urls')),
    path('api/project/', include('apps.project.api_urls')),
    # 通用API路由
    path('api/common/', include('apps.common.urls')),
    # JWT认证路由
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/token/verify/', TokenVerifyView.as_view(), name='token_verify'),

] + static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0]) + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT) + static(settings.TEMP_URL, document_root=settings.TEMP_DIR)

from dtcall.legacy_redirects import legacy_redirectpatterns  # noqa: E402

urlpatterns += legacy_redirectpatterns
