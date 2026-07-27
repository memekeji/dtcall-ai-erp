# payroll Route Map

| Source | Declaration | Rewrite Status | Notes |
| --- | --- | --- | --- |
| `apps/payroll/urls.py:8` | `path('', views.PayrollDashboardView.as_view(), name='dashboard'),` | pending | |
| `apps/payroll/urls.py:9` | `path('periods/', views.PayrollPeriodListView.as_view(), name='period_list'),` | pending | |
| `apps/payroll/urls.py:10` | `path('periods/create/', views.create_period, name='period_create'),` | pending | |
| `apps/payroll/urls.py:11` | `path('periods/<int:period_id>/generate/', views.generate_period, name='period_generate'),` | pending | |
| `apps/payroll/urls.py:12` | `path('payslips/', views.PayslipListView.as_view(), name='payslip_list'),` | pending | |
| `apps/payroll/urls.py:13` | `path('payslips/<int:payslip_id>/paid/', views.mark_payslip_paid, name='payslip_paid'),` | pending | |
