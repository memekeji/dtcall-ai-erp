# DRF API 路由权限登记表
#
# 格式: {(HTTP_METHOD, normalized_path): permission_code}
# normalized_path: 以 {pk} 替换 URL 中的纯数字段
#
# 来源汇总:
#   dtcall/urls.py L433  path('api/', include('apps.contract.api_urls'))
#   dtcall/urls.py L434  path('api/project/', include('apps.project.api_urls'))
#   apps/contract/api_urls.py  DefaultRouter 注册 (L7-L27)
#   apps/project/api_urls.py   DefaultRouter 注册 (L7-L28)
#   apps/message/urls.py       router + APIView 路由
#
# 覆盖说明:
#   - 超管（is_superuser）直接放行，不查此表
#   - 读方法（GET/HEAD/OPTIONS）不查此表
#   - 此表登记的写路由：用户必须持有对应权限码
#   - 未登记的写路由：放行并记录 WARNING，供后续收紧

RBAC_API_MAP: dict[tuple[str, str], str] = {

    # -------------------------------------------------------------------
    # /api/  →  apps.contract.api_urls (apps/contract/api_urls.py L7-L27)
    # -------------------------------------------------------------------

    # 合同分类  ContractCategoryViewSet
    # source: apps/contract/api_urls.py L10-L13
    ('POST',   '/api/contract/categories/'):           'user.add_contract_category',
    ('PUT',    '/api/contract/categories/{pk}/'):      'user.change_contract_category',
    ('PATCH',  '/api/contract/categories/{pk}/'):      'user.change_contract_category',
    ('DELETE', '/api/contract/categories/{pk}/'):      'user.delete_contract_category',

    # 产品分类  ProductCategoryViewSet
    # source: apps/contract/api_urls.py L14-L17
    ('POST',   '/api/product/categories/'):            'user.add_contract_category',
    ('PUT',    '/api/product/categories/{pk}/'):       'user.change_contract_category',
    ('PATCH',  '/api/product/categories/{pk}/'):       'user.change_contract_category',
    ('DELETE', '/api/product/categories/{pk}/'):       'user.delete_contract_category',

    # 产品  ProductViewSet
    # source: apps/contract/api_urls.py L18  router.register(r'products', ...)
    ('POST',   '/api/products/'):                      'user.add_product',
    ('PUT',    '/api/products/{pk}/'):                 'user.change_product',
    ('PATCH',  '/api/products/{pk}/'):                 'user.change_product',
    ('DELETE', '/api/products/{pk}/'):                 'user.delete_product',

    # 供应商  SupplierViewSet
    # source: apps/contract/api_urls.py L21  router.register(r'suppliers', ...)
    ('POST',   '/api/suppliers/'):                     'user.add_supplier',
    ('PUT',    '/api/suppliers/{pk}/'):                'user.change_supplier',
    ('PATCH',  '/api/suppliers/{pk}/'):                'user.change_supplier',
    ('DELETE', '/api/suppliers/{pk}/'):                'user.delete_supplier',

    # 采购分类  PurchaseCategoryViewSet
    # source: apps/contract/api_urls.py L22-L25
    ('POST',   '/api/purchase/categories/'):           'user.add_purchase_category',
    ('PUT',    '/api/purchase/categories/{pk}/'):      'user.change_purchase_category',
    ('PATCH',  '/api/purchase/categories/{pk}/'):      'user.change_purchase_category',
    ('DELETE', '/api/purchase/categories/{pk}/'):      'user.delete_purchase_category',

    # 采购项  PurchaseItemViewSet
    # source: apps/contract/api_urls.py L26-L29
    ('POST',   '/api/purchase/items/'):                'user.add_purchase_item',
    ('PUT',    '/api/purchase/items/{pk}/'):           'user.change_purchase_item',
    ('PATCH',  '/api/purchase/items/{pk}/'):           'user.change_purchase_item',
    ('DELETE', '/api/purchase/items/{pk}/'):           'user.delete_purchase_item',

    # -------------------------------------------------------------------
    # /api/project/  →  apps.project.api_urls (apps/project/api_urls.py L7-L28)
    # -------------------------------------------------------------------

    # 项目  ProjectViewSet
    # source: apps/project/api_urls.py L11  router.register(r'projects', ...)
    ('POST',   '/api/project/projects/'):              'user.add_project',
    ('PUT',    '/api/project/projects/{pk}/'):         'user.change_project',
    ('PATCH',  '/api/project/projects/{pk}/'):         'user.change_project',
    ('DELETE', '/api/project/projects/{pk}/'):         'user.delete_project',

    # 项目任务  TaskViewSet
    # source: apps/project/api_urls.py L14  router.register(r'tasks', ...)
    ('POST',   '/api/project/tasks/'):                 'user.add_project_task',
    ('PUT',    '/api/project/tasks/{pk}/'):            'user.change_task',
    ('PATCH',  '/api/project/tasks/{pk}/'):            'user.change_task',
    ('DELETE', '/api/project/tasks/{pk}/'):            'user.delete_task',

    # 项目评论  CommentViewSet
    # source: apps/project/api_urls.py L28  router.register(r'comments', ...)
    ('POST',   '/api/project/comments/'):              'user.add_project_comment',
    ('PUT',    '/api/project/comments/{pk}/'):         'user.change_project_comment',
    ('PATCH',  '/api/project/comments/{pk}/'):         'user.change_project_comment',
    ('DELETE', '/api/project/comments/{pk}/'):         'user.delete_project_comment',

    # 项目分类  ProjectCategoryViewSet
    # source: apps/project/api_urls.py L20-L23
    ('POST',   '/api/project/project-categories/'):    'user.add_project_category',
    ('PUT',    '/api/project/project-categories/{pk}/'): 'user.change_project_category',
    ('PATCH',  '/api/project/project-categories/{pk}/'): 'user.change_project_category',
    ('DELETE', '/api/project/project-categories/{pk}/'): 'user.delete_project_category',

    # 项目阶段  ProjectStageViewSet
    # source: apps/project/api_urls.py L24-L27
    ('POST',   '/api/project/project-stages/'):        'user.add_project_stage',
    ('PUT',    '/api/project/project-stages/{pk}/'):   'user.change_project_stage',
    ('PATCH',  '/api/project/project-stages/{pk}/'):   'user.change_project_stage',
    ('DELETE', '/api/project/project-stages/{pk}/'):   'user.delete_project_stage',

    # 项目文档  ProjectDocumentViewSet
    # source: apps/project/api_urls.py L17-L20
    ('POST',   '/api/project/project-documents/'):     'user.add_project_document',
    ('DELETE', '/api/project/project-documents/{pk}/'): 'user.delete_project_document',

    # -------------------------------------------------------------------
    # /message/  →  apps.message.urls (apps/message/urls.py L11-L21)
    # -------------------------------------------------------------------

    # 消息操作  MessageMarkReadView, MessageRecallView
    # source: apps/message/urls.py L27-L30, L72-L78
    ('POST',   '/message/mark-read/'):                 'user.mark_message_read',
    ('POST',   '/message/conversations/{pk}/messages/{pk}/recall/'): 'user.delete_message',

    # 卡片操作  CardActionView
    # source: apps/message/urls.py L70
    ('POST',   '/message/card/action/'):               'user.create_message',

    # 通知偏好  NotificationPreferenceViewSet (ModelViewSet)
    # source: apps/message/urls.py L17-L20
    ('POST',   '/message/preferences/'):               'user.change_message_preference',
    ('PUT',    '/message/preferences/{pk}/'):          'user.change_message_preference',
    ('PATCH',  '/message/preferences/{pk}/'):          'user.change_message_preference',
    ('DELETE', '/message/preferences/{pk}/'):          'user.change_message_preference',
}
