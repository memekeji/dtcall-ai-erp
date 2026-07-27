# inventory Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/inventory/urls.py:10` | `path('api/ai/forecast/<int:inventory_id>/', ai_inventory_forecast, name='ai_inventory_forecast'),` | pending | |
| `apps/inventory/urls.py:12` | `path('', views.inventory_dashboard, name='dashboard'),` | pending | |
| `apps/inventory/urls.py:14` | `path('warehouse/', views.warehouse_list, name='warehouse_list'),` | pending | |
| `apps/inventory/urls.py:15` | `path('warehouse/add/', views.warehouse_form, name='warehouse_add'),` | pending | |
| `apps/inventory/urls.py:16` | `path('warehouse/<int:pk>/', views.warehouse_form, name='warehouse_detail'),` | pending | |
| `apps/inventory/urls.py:17` | `path('api/warehouse/',` | pending | |
| `apps/inventory/urls.py:21` | `path('api/warehouse/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:27` | `path('location/', views.location_list, name='location_list'),` | pending | |
| `apps/inventory/urls.py:28` | `path('location/add/', views.location_form, name='location_add'),` | pending | |
| `apps/inventory/urls.py:29` | `path('location/<int:pk>/', views.location_form, name='location_detail'),` | pending | |
| `apps/inventory/urls.py:30` | `path('api/location/',` | pending | |
| `apps/inventory/urls.py:34` | `path('api/location/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:40` | `path('category/', views.category_list, name='category_list'),` | pending | |
| `apps/inventory/urls.py:41` | `path('category/add/', views.category_form, name='category_add'),` | pending | |
| `apps/inventory/urls.py:42` | `path('category/<int:pk>/', views.category_form, name='category_detail'),` | pending | |
| `apps/inventory/urls.py:43` | `path('api/category/',` | pending | |
| `apps/inventory/urls.py:47` | `path('api/category/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:53` | `path('item/', views.item_list, name='item_list'),` | pending | |
| `apps/inventory/urls.py:54` | `path('item/add/', views.item_form, name='item_add'),` | pending | |
| `apps/inventory/urls.py:55` | `path('item/<int:pk>/', views.item_form, name='item_detail'),` | pending | |
| `apps/inventory/urls.py:56` | `path('api/item/',` | pending | |
| `apps/inventory/urls.py:60` | `path('api/item/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:66` | `path('inventory/', views.inventory_list, name='inventory_list'),` | pending | |
| `apps/inventory/urls.py:67` | `path('api/inventory/',` | pending | |
| `apps/inventory/urls.py:71` | `path('transaction/', views.transaction_list, name='transaction_list'),` | pending | |
| `apps/inventory/urls.py:72` | `path('api/transaction/',` | pending | |
| `apps/inventory/urls.py:76` | `path('stockin/', views.stock_in_list, name='stock_in_list'),` | pending | |
| `apps/inventory/urls.py:77` | `path('stockin/add/', views.stock_in_form, name='stock_in_add'),` | pending | |
| `apps/inventory/urls.py:78` | `path('stockin/<int:pk>/', views.stock_in_form, name='stock_in_detail'),` | pending | |
| `apps/inventory/urls.py:79` | `path('api/stockin/',` | pending | |
| `apps/inventory/urls.py:83` | `path('api/stockin/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:86` | `path('api/stockin/<int:pk>/check/',` | pending | |
| `apps/inventory/urls.py:89` | `path('api/stockin/<int:pk>/stock/',` | pending | |
| `apps/inventory/urls.py:93` | `path('stockout/', views.stock_out_list, name='stock_out_list'),` | pending | |
| `apps/inventory/urls.py:94` | `path('stockout/add/', views.stock_out_form, name='stock_out_add'),` | pending | |
| `apps/inventory/urls.py:95` | `path('stockout/<int:pk>/', views.stock_out_form, name='stock_out_detail'),` | pending | |
| `apps/inventory/urls.py:96` | `path('api/stockout/',` | pending | |
| `apps/inventory/urls.py:100` | `path('api/stockout/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:103` | `path('api/stockout/<int:pk>/check/',` | pending | |
| `apps/inventory/urls.py:106` | `path('api/stockout/<int:pk>/stock/',` | pending | |
| `apps/inventory/urls.py:110` | `path('transfer/', views.transfer_list, name='transfer_list'),` | pending | |
| `apps/inventory/urls.py:111` | `path('transfer/add/', views.transfer_form, name='transfer_add'),` | pending | |
| `apps/inventory/urls.py:112` | `path('transfer/<int:pk>/', views.transfer_form, name='transfer_detail'),` | pending | |
| `apps/inventory/urls.py:113` | `path('api/transfer/',` | pending | |
| `apps/inventory/urls.py:117` | `path('api/transfer/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:121` | `path('check/', views.check_list, name='check_list'),` | pending | |
| `apps/inventory/urls.py:122` | `path('check/add/', views.check_form, name='check_add'),` | pending | |
| `apps/inventory/urls.py:123` | `path('check/<int:pk>/', views.check_form, name='check_detail'),` | pending | |
| `apps/inventory/urls.py:124` | `path('api/check/',` | pending | |
| `apps/inventory/urls.py:128` | `path('api/check/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:132` | `path('purchase/', views.purchase_order_list, name='purchase_order_list'),` | pending | |
| `apps/inventory/urls.py:133` | `path(` | pending | |
| `apps/inventory/urls.py:137` | `path(` | pending | |
| `apps/inventory/urls.py:141` | `path('api/purchase/',` | pending | |
| `apps/inventory/urls.py:145` | `path('api/purchase/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:149` | `path('sales/', views.sales_order_list, name='sales_order_list'),` | pending | |
| `apps/inventory/urls.py:150` | `path('sales/add/', views.sales_order_form, name='sales_order_add'),` | pending | |
| `apps/inventory/urls.py:151` | `path('sales/<int:pk>/', views.sales_order_form, name='sales_order_detail'),` | pending | |
| `apps/inventory/urls.py:152` | `path('api/sales/',` | pending | |
| `apps/inventory/urls.py:156` | `path('api/sales/<int:pk>/',` | pending | |
| `apps/inventory/urls.py:160` | `path('alert/', views.alert_list, name='alert_list'),` | pending | |
| `apps/inventory/urls.py:161` | `path('api/alert/',` | pending | |
| `apps/inventory/urls.py:165` | `path('report/summary/', views.report_summary, name='report_summary'),` | pending | |
| `apps/inventory/urls.py:166` | `path('api/report/summary/',` | pending | |
| `apps/inventory/urls.py:170` | `path(` | pending | |
| `apps/inventory/urls.py:174` | `path('api/report/transaction/',` | pending | |
