from django.urls import path

from workforce import api

urlpatterns = [
    path("employees/", api.employees, name="workforce-employees"),
    path("attendance/", api.attendance, name="workforce-attendance"),
    path("employee-ledger/", api.employee_ledger, name="workforce-employee-ledger"),
    path("payroll-periods/", api.payroll_periods, name="workforce-payroll-periods"),
    path("payroll-periods/<int:period_id>/records/", api.payroll_records, name="workforce-payroll-records"),
    path("payroll-records/<int:record_id>/approve/", api.approve_payroll_record, name="workforce-payroll-approve"),
    path("payroll-records/<int:record_id>/payments/", api.payroll_record_payment, name="workforce-payroll-payments"),
    path("payroll-periods/<int:period_id>/close/", api.close_payroll_period, name="workforce-payroll-close"),
]
