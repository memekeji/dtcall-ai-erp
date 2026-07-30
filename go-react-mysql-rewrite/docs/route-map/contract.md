# contract Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/contract/urls.py:68` | `path('api/ai/risk-analysis/<int:contract_id>/', ai_contract_risk_analysis, name='ai_contract_risk_analysis'),` | pending | |
| `apps/contract/urls.py:69` | `path('api/ai/term-extraction/<int:contract_id>/', ai_contract_term_extraction, name='ai_contract_term_extraction'),` | pending | |
| `apps/contract/urls.py:72` | `path('ai/review/preview/<int:contract_id>/', ai_contract_review_preview_api, name='ai_contract_review_preview'),` | pending | |
| `apps/contract/urls.py:73` | `path('ai/review/<int:contract_id>/', ai_contract_review_api, name='ai_contract_review'),` | pending | |
| `apps/contract/urls.py:74` | `path('ai/review/status/<int:review_id>/', ai_contract_review_status_api, name='ai_contract_review_status'),` | pending | |
| `apps/contract/urls.py:75` | `path('ai/review/history/<int:contract_id>/', ai_contract_review_history_api, name='ai_contract_review_history'),` | pending | |
| `apps/contract/urls.py:76` | `path('ai/review/detail/<int:review_id>/', ai_contract_review_detail_api, name='ai_contract_review_detail'),` | pending | |
| `apps/contract/urls.py:77` | `path('ai/file-parse/', ai_contract_file_parse_api, name='ai_contract_file_parse'),` | pending | |
| `apps/contract/urls.py:78` | `path('ai/diff/<int:contract_id>/', ai_contract_diff_api, name='ai_contract_diff'),` | pending | |
| `apps/contract/urls.py:79` | `path('ai/legal-consultation/', ai_legal_consultation_api, name='ai_legal_consultation'),` | pending | |
| `apps/contract/urls.py:80` | `path('ai/legal-knowledge/', ai_legal_knowledge_api, name='ai_legal_knowledge'),` | pending | |
| `apps/contract/urls.py:81` | `path('ai/legal-history/', ai_legal_consultation_history_api, name='ai_legal_consultation_history'),` | pending | |
| `apps/contract/urls.py:82` | `path('ai/quick-review/', ai_contract_quick_review_api, name='ai_contract_quick_review'),` | pending | |
| `apps/contract/urls.py:83` | `path('ai/review/list/', ai_review_list_page, name='ai_review_list_page'),` | pending | |
| `apps/contract/urls.py:84` | `path('ai/review/page/<int:contract_id>/', ai_review_page, name='ai_review_page'),` | pending | |
| `apps/contract/urls.py:85` | `path('ai/review/history/page/<int:contract_id>/', ai_review_history_page, name='ai_review_history_page'),` | pending | |
| `apps/contract/urls.py:89` | `path('product/', ProductView.as_view(), name='product_list'),` | pending | |
| `apps/contract/urls.py:90` | `path(` | pending | |
| `apps/contract/urls.py:94` | `path('product/add/', ProductAddView.as_view(), name='product_add'),` | pending | |
| `apps/contract/urls.py:95` | `path(` | pending | |
| `apps/contract/urls.py:99` | `path(` | pending | |
| `apps/contract/urls.py:105` | `path('services/', ServicesView.as_view(), name='contract_services'),` | pending | |
| `apps/contract/urls.py:106` | `path(` | pending | |
| `apps/contract/urls.py:110` | `path(` | pending | |
| `apps/contract/urls.py:114` | `path(` | pending | |
| `apps/contract/urls.py:118` | `path(` | pending | |
| `apps/contract/urls.py:124` | `path('service/', ServiceListView.as_view(), name='service_list'),` | pending | |
| `apps/contract/urls.py:125` | `path(` | pending | |
| `apps/contract/urls.py:129` | `path('service/add/', ServiceListAddView.as_view(), name='service_add'),` | pending | |
| `apps/contract/urls.py:130` | `path(` | pending | |
| `apps/contract/urls.py:136` | `path(` | pending | |
| `apps/contract/urls.py:140` | `path(` | pending | |
| `apps/contract/urls.py:144` | `path(` | pending | |
| `apps/contract/urls.py:148` | `path(` | pending | |
| `apps/contract/urls.py:152` | `path(` | pending | |
| `apps/contract/urls.py:156` | `path(` | pending | |
| `apps/contract/urls.py:162` | `path(` | pending | |
| `apps/contract/urls.py:166` | `path(` | pending | |
| `apps/contract/urls.py:170` | `path(` | pending | |
| `apps/contract/urls.py:174` | `path(` | pending | |
| `apps/contract/urls.py:180` | `path(` | pending | |
| `apps/contract/urls.py:184` | `path(` | pending | |
| `apps/contract/urls.py:188` | `path(` | pending | |
| `apps/contract/urls.py:192` | `path(` | pending | |
| `apps/contract/urls.py:198` | `path('supplier/', SupplierView.as_view(), name='supplier_list'),` | pending | |
| `apps/contract/urls.py:199` | `path(` | pending | |
| `apps/contract/urls.py:203` | `path('supplier/add/', SupplierAddView.as_view(), name='supplier_add'),` | pending | |
| `apps/contract/urls.py:204` | `path(` | pending | |
| `apps/contract/urls.py:210` | `path(` | pending | |
| `apps/contract/urls.py:214` | `path(` | pending | |
| `apps/contract/urls.py:218` | `path(` | pending | |
| `apps/contract/urls.py:222` | `path('purchasecategory/edit/<int:id>/',` | pending | |
| `apps/contract/urls.py:227` | `path(` | pending | |
| `apps/contract/urls.py:231` | `path(` | pending | |
| `apps/contract/urls.py:235` | `path(` | pending | |
| `apps/contract/urls.py:239` | `path(` | pending | |
| `apps/contract/urls.py:245` | `path(` | pending | |
| `apps/contract/urls.py:250` | `path('sales/', ContractView.as_view(), name='contract_sales'),` | pending | |
| `apps/contract/urls.py:251` | `path(` | pending | |
| `apps/contract/urls.py:257` | `path('purchase/', views.PurchaseView.as_view(), name='contract_purchase'),` | pending | |
| `apps/contract/urls.py:258` | `path(` | pending | |
| `apps/contract/urls.py:262` | `path(` | pending | |
| `apps/contract/urls.py:266` | `path('purchase/view/<int:id>/',` | pending | |
| `apps/contract/urls.py:271` | `path('archive/', ArchiveListView.as_view(), name='contract_archive'),` | pending | |
| `apps/contract/urls.py:272` | `path(` | pending | |
| `apps/contract/urls.py:276` | `path(` | pending | |
| `apps/contract/urls.py:283` | `path('terminate/', StopListView.as_view(), name='contract_terminate'),` | pending | |
| `apps/contract/urls.py:284` | `path(` | pending | |
| `apps/contract/urls.py:288` | `path(` | pending | |
| `apps/contract/urls.py:295` | `path('cancel/', VoidListView.as_view(), name='contract_cancel'),` | pending | |
| `apps/contract/urls.py:296` | `path(` | pending | |
| `apps/contract/urls.py:300` | `path(` | pending | |
| `apps/contract/urls.py:307` | `path('create/', ContractAddView.as_view(), name='contract_create'),` | pending | |
| `apps/contract/urls.py:308` | `path('sales/add/', ContractAddView.as_view(), name='contract_sales_add'),` | pending | |
| `apps/contract/urls.py:311` | `path(` | pending | |
| `apps/contract/urls.py:315` | `path(` | pending | |
| `apps/contract/urls.py:319` | `path('sales/update/<int:id>/',` | pending | |
| `apps/contract/urls.py:322` | `path(` | pending | |
| `apps/contract/urls.py:326` | `path(` | pending | |
| `apps/contract/urls.py:333` | `path(` | pending | |
| `apps/contract/urls.py:337` | `path(` | pending | |
| `apps/contract/urls.py:341` | `path(` | pending | |
| `apps/contract/urls.py:345` | `path(` | pending | |
| `apps/contract/urls.py:351` | `path(` | pending | |
| `apps/contract/urls.py:356` | `path(` | pending | |
| `apps/contract/urls.py:361` | `path(` | pending | |
| `apps/contract/urls.py:365` | `path(` | pending | |
| `apps/contract/urls.py:372` | `path(` | pending | |
| `apps/contract/urls.py:376` | `path(` | pending | |
| `apps/contract/urls.py:380` | `path('stoplist/', StopListView.as_view(), name='contract_stop_list'),` | pending | |
| `apps/contract/urls.py:381` | `path('voidlist/', VoidListView.as_view(), name='contract_void_list'),` | pending | |
| `apps/contract/urls.py:382` | `path(` | pending | |
| `apps/contract/urls.py:386` | `path(` | pending | |
| `apps/contract/urls.py:390` | `path('del/', ContractDeleteView.as_view(), name='contract_delete'),` | pending | |
