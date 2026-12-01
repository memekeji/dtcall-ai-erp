from django.urls import path

from . import views

app_name = 'payroll'

urlpatterns = [
    path('', views.PayrollDashboardView.as_view(), name='dashboard'),
    path('periods/', views.PayrollPeriodListView.as_view(), name='period_list'),
    path('periods/create/', views.create_period, name='period_create'),
    path('periods/<int:period_id>/generate/', views.generate_period, name='period_generate'),
    path('periods/<int:period_id>/preview/', views.preview_period, name='period_preview'),
    path('periods/<int:period_id>/confirm/', views.confirm_period, name='period_confirm'),
    path('mine/', views.PayslipListView.as_view(), {'own': True}, name='own_payslips'),
    path('payslips/', views.PayslipListView.as_view(), name='payslip_list'),
    path('payslips/<int:payslip_id>/deductions/', views.update_deductions, name='payslip_deductions'),
    path('payslips/<int:payslip_id>/paid/', views.mark_payslip_paid, name='payslip_paid'),
]

for _pattern in urlpatterns:
    _pattern.callback.permission_required = 'user.' + {
        'dashboard': 'view_payroll', 'period_list': 'view_payroll', 'payslip_list': 'view_payroll',
        'own_payslips': 'view_own_payslip', 'period_confirm': 'confirm_payroll', 'payslip_paid': 'pay_payroll',
    }.get(_pattern.name, 'manage_payroll')
