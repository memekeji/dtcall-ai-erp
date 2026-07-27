# finance Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/finance/urls.py:13` | `path("", views.FinanceIndexView.as_view(), name="finance_index"),` | pending | |
| `apps/finance/urls.py:15` | `path("expense/", views.ExpenseListView.as_view(), name="expense_list"),` | pending | |
| `apps/finance/urls.py:16` | `path("expense/datalist/", views.ExpenseListView.as_view(), name="expense_datalist"),` | pending | |
| `apps/finance/urls.py:17` | `path("expense/add/", views.ExpenseCreateView.as_view(), name="expense_add"),` | pending | |
| `apps/finance/urls.py:18` | `path("expense/edit/<int:pk>/", views.ExpenseUpdateView.as_view(), name="expense_edit"),` | pending | |
| `apps/finance/urls.py:19` | `path("expense/submit/", views.ExpenseSubmitView.as_view(), name="expense_submit"),` | pending | |
| `apps/finance/urls.py:20` | `path(` | pending | |
| `apps/finance/urls.py:23` | `path(` | pending | |
| `apps/finance/urls.py:28` | `path("expense/del/", views.ExpenseDeleteView.as_view(), name="expense_del"),` | pending | |
| `apps/finance/urls.py:29` | `path("expense/view/<int:id>/", views.expense_detail, name="expense_detail"),` | pending | |
| `apps/finance/urls.py:31` | `path(` | pending | |
| `apps/finance/urls.py:36` | `path(` | pending | |
| `apps/finance/urls.py:41` | `path(` | pending | |
| `apps/finance/urls.py:46` | `path(` | pending | |
| `apps/finance/urls.py:51` | `path(` | pending | |
| `apps/finance/urls.py:56` | `path(` | pending | |
| `apps/finance/urls.py:61` | `path(` | pending | |
| `apps/finance/urls.py:66` | `path(` | pending | |
| `apps/finance/urls.py:71` | `path(` | pending | |
| `apps/finance/urls.py:76` | `path(` | pending | |
| `apps/finance/urls.py:81` | `path("reimbursement/<int:id>/", views.expense_detail, name="reimbursement_detail"),` | pending | |
| `apps/finance/urls.py:83` | `path("invoice/", views.InvoiceListView.as_view(), name="invoice_list"),` | pending | |
| `apps/finance/urls.py:84` | `path("invoice/datalist/", views.InvoiceListView.as_view(), name="invoice_datalist"),` | pending | |
| `apps/finance/urls.py:85` | `path("invoice/add/", views.InvoiceCreateView.as_view(), name="invoice_add"),` | pending | |
| `apps/finance/urls.py:86` | `path(` | pending | |
| `apps/finance/urls.py:89` | `path("invoice/view/<int:id>/", views.invoice_detail, name="invoice_detail"),` | pending | |
| `apps/finance/urls.py:90` | `path("invoice/del/", views.InvoiceDeleteView.as_view(), name="invoice_del"),` | pending | |
| `apps/finance/urls.py:92` | `path(` | pending | |
| `apps/finance/urls.py:98` | `path(` | pending | |
| `apps/finance/urls.py:103` | `path(` | pending | |
| `apps/finance/urls.py:109` | `path("income/", views.IncomeListView.as_view(), name="income_list"),` | pending | |
| `apps/finance/urls.py:110` | `path("income/datalist/", views.IncomeListView.as_view(), name="income_datalist"),` | pending | |
| `apps/finance/urls.py:111` | `path("income/add/", views.IncomeCreateView.as_view(), name="income_add"),` | pending | |
| `apps/finance/urls.py:112` | `path("income/view/<int:id>/", views.income_detail, name="income_detail"),` | pending | |
| `apps/finance/urls.py:113` | `path("income/del/", views.IncomeDeleteView.as_view(), name="income_del"),` | pending | |
| `apps/finance/urls.py:115` | `path("payment/", views.PaymentListView.as_view(), name="payment_list"),` | pending | |
| `apps/finance/urls.py:116` | `path("payment/datalist/", views.PaymentListView.as_view(), name="payment_datalist"),` | pending | |
| `apps/finance/urls.py:117` | `path("payment/add/", views.PaymentCreateView.as_view(), name="payment_add"),` | pending | |
| `apps/finance/urls.py:118` | `path("payment/view/<int:id>/", views.payment_detail, name="payment_detail"),` | pending | |
| `apps/finance/urls.py:119` | `path("payment/del/", views.PaymentDeleteView.as_view(), name="payment_del"),` | pending | |
| `apps/finance/urls.py:121` | `path(` | pending | |
| `apps/finance/urls.py:126` | `path(` | pending | |
| `apps/finance/urls.py:132` | `path("paymentreceive/", views.IncomeListView.as_view(), name="paymentreceive_list"),` | pending | |
| `apps/finance/urls.py:133` | `path(` | pending | |
| `apps/finance/urls.py:138` | `path(` | pending | |
| `apps/finance/urls.py:143` | `path(` | pending | |
| `apps/finance/urls.py:149` | `path(` | pending | |
| `apps/finance/urls.py:154` | `path(` | pending | |
| `apps/finance/urls.py:159` | `path(` | pending | |
| `apps/finance/urls.py:164` | `path(` | pending | |
| `apps/finance/urls.py:169` | `path(` | pending | |
| `apps/finance/urls.py:175` | `path(` | pending | |
| `apps/finance/urls.py:180` | `path(` | pending | |
| `apps/finance/urls.py:185` | `path(` | pending | |
| `apps/finance/urls.py:190` | `path(` | pending | |
| `apps/finance/urls.py:195` | `path(` | pending | |
| `apps/finance/urls.py:200` | `path(` | pending | |
| `apps/finance/urls.py:206` | `path(` | pending | |
| `apps/finance/urls.py:211` | `path(` | pending | |
| `apps/finance/urls.py:216` | `path(` | pending | |
| `apps/finance/urls.py:221` | `path(` | pending | |
| `apps/finance/urls.py:226` | `path(` | pending | |
| `apps/finance/urls.py:232` | `path(` | pending | |
| `apps/finance/urls.py:236` | `path(` | pending | |
| `apps/finance/urls.py:241` | `path(` | pending | |
| `apps/finance/urls.py:246` | `path(` | pending | |
| `apps/finance/urls.py:251` | `path(` | pending | |
| `apps/finance/urls.py:256` | `path(` | pending | |
| `apps/finance/urls.py:262` | `path(` | pending | |
| `apps/finance/urls.py:267` | `path(` | pending | |
| `apps/finance/urls.py:272` | `path(` | pending | |
| `apps/finance/urls.py:277` | `path(` | pending | |
