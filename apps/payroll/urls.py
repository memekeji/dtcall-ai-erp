from django.urls import path

from . import views

app_name = 'payroll'

urlpatterns = [
    path('', views.PayrollDashboardView.as_view(), name='dashboard'),
    path('periods/', views.PayrollPeriodListView.as_view(), name='period_list'),
    path('periods/create/', views.create_period, name='period_create'),
    path('periods/<int:period_id>/generate/', views.generate_period, name='period_generate'),
    path('payslips/', views.PayslipListView.as_view(), name='payslip_list'),
    path('payslips/<int:payslip_id>/paid/', views.mark_payslip_paid, name='payslip_paid'),
]

for _pattern in urlpatterns:
    _pattern.callback.permission_required = (
        'user.view_payroll' if _pattern.name in {'dashboard', 'period_list', 'payslip_list'}
        else 'user.manage_payroll'
    )
