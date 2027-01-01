from django.urls import path

from workforce import api

urlpatterns = [
    path("employees/", api.employees, name="workforce-employees"),
    path("attendance/", api.attendance, name="workforce-attendance"),
    path("employee-ledger/", api.employee_ledger, name="workforce-employee-ledger"),
    path("payroll-periods/", api.payroll_periods, name="workforce-payroll-periods"),
]
