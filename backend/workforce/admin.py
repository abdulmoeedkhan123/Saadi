from django.contrib import admin

from workforce.models import (
    Attendance,
    Employee,
    EmployeeLedgerEntry,
    PayrollPeriod,
    PayrollRecord,
)


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("employee_code", "name_en", "role", "pay_type", "agreed_pay", "status")
    list_filter = ("status", "pay_type")
    search_fields = ("employee_code", "name_en", "name_ur", "phone")
    autocomplete_fields = ("user",)


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "work_date", "status", "check_in", "check_out", "worker_confirmed")
    list_filter = ("status", "work_date")
    search_fields = ("employee__employee_code", "employee__name_en")
    readonly_fields = (
        "check_in", "check_out", "check_in_latitude", "check_in_longitude",
        "check_in_accuracy_m", "check_out_latitude", "check_out_longitude",
        "check_out_accuracy_m", "created_at", "updated_at",
    )


@admin.register(EmployeeLedgerEntry)
class EmployeeLedgerEntryAdmin(admin.ModelAdmin):
    list_display = ("employee", "transaction_date", "balance_side", "effect", "entry_type", "amount")
    list_filter = ("balance_side", "effect", "entry_type", "transaction_date")
    search_fields = ("employee__employee_code", "employee__name_en", "description_en", "description_ur", "reference")
    readonly_fields = [field.name for field in EmployeeLedgerEntry._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class PayrollRecordInline(admin.TabularInline):
    model = PayrollRecord
    extra = 0
    readonly_fields = ("employee", "payable_days", "gross_pay", "approved_deductions", "bonus", "net_pay", "amount_paid", "status")


@admin.register(PayrollPeriod)
class PayrollPeriodAdmin(admin.ModelAdmin):
    list_display = ("start_date", "end_date", "pay_date", "is_closed")
    inlines = (PayrollRecordInline,)


@admin.register(PayrollRecord)
class PayrollRecordAdmin(admin.ModelAdmin):
    list_display = ("employee", "period", "gross_pay", "approved_deductions", "bonus", "net_pay", "amount_paid", "status")
    list_filter = ("status", "period")
    search_fields = ("employee__employee_code", "employee__name_en")
