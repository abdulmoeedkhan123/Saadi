import uuid

import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Employee",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("employee_code", models.CharField(max_length=20, unique=True)),
                ("name_en", models.CharField(max_length=150)),
                ("name_ur", models.CharField(blank=True, max_length=150)),
                ("phone", models.CharField(blank=True, max_length=30)),
                ("role", models.CharField(blank=True, max_length=100)),
                ("pay_type", models.CharField(choices=[("weekly", "Weekly"), ("daily", "Daily"), ("monthly", "Monthly")], default="weekly", max_length=10)),
                ("agreed_pay", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(0)])),
                ("joining_date", models.DateField(default=django.utils.timezone.localdate)),
                ("status", models.CharField(choices=[("active", "Active"), ("inactive", "Inactive")], default="active", max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="employee_profile", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["employee_code", "id"]},
        ),
        migrations.CreateModel(
            name="PayrollPeriod",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("start_date", models.DateField()),
                ("end_date", models.DateField()),
                ("pay_date", models.DateField()),
                ("is_closed", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["-start_date"]},
        ),
        migrations.CreateModel(
            name="Attendance",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("work_date", models.DateField(default=django.utils.timezone.localdate)),
                ("status", models.CharField(choices=[("present", "Present"), ("absent", "Absent"), ("leave", "Leave"), ("half_day", "Half day")], default="present", max_length=10)),
                ("check_in", models.DateTimeField(blank=True, null=True)),
                ("check_out", models.DateTimeField(blank=True, null=True)),
                ("check_in_latitude", models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True)),
                ("check_in_longitude", models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True)),
                ("check_in_accuracy_m", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True)),
                ("check_out_latitude", models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True)),
                ("check_out_longitude", models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True)),
                ("check_out_accuracy_m", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True)),
                ("worker_confirmed", models.BooleanField(default=False)),
                ("manager_note", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("corrected_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="corrected_workforce_attendance", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="attendance_records", to="workforce.employee")),
            ],
            options={"ordering": ["-work_date", "-check_in"]},
        ),
        migrations.CreateModel(
            name="EmployeeLedgerEntry",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("transaction_date", models.DateField(default=django.utils.timezone.localdate)),
                ("balance_side", models.CharField(choices=[("employee_receivable", "Employee owes owner"), ("employee_payable", "Owner owes employee")], max_length=20)),
                ("effect", models.CharField(choices=[("increase", "Increase balance"), ("decrease", "Decrease balance")], max_length=10)),
                ("entry_type", models.CharField(choices=[("advance", "Salary advance"), ("wage_earned", "Wages earned"), ("payment", "Payment"), ("purchase", "Employee purchase"), ("repayment", "Repayment"), ("bonus", "Bonus"), ("reimbursement", "Reimbursement"), ("adjustment", "Adjustment"), ("reversal", "Reversal")], max_length=20)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(0.01)])),
                ("description_ur", models.TextField(blank=True)),
                ("description_en", models.TextField(blank=True)),
                ("reference", models.CharField(blank=True, max_length=100)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="workforce_ledger_entries", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="ledger_entries", to="workforce.employee")),
                ("reversal_of", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reversals", to="workforce.employeeledgerentry")),
            ],
            options={"ordering": ["transaction_date", "created_at"]},
        ),
        migrations.CreateModel(
            name="PayrollRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("payable_days", models.DecimalField(decimal_places=2, default=0, max_digits=5)),
                ("gross_pay", models.DecimalField(decimal_places=2, max_digits=12)),
                ("approved_deductions", models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ("bonus", models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ("net_pay", models.DecimalField(decimal_places=2, max_digits=12)),
                ("amount_paid", models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("approved", "Approved"), ("part_paid", "Part paid"), ("paid", "Paid")], default="draft", max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="approved_workforce_payroll", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payroll_records", to="workforce.employee")),
                ("period", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="records", to="workforce.payrollperiod")),
            ],
            options={"ordering": ["employee__employee_code"]},
        ),
        migrations.AddConstraint(model_name="employee", constraint=models.CheckConstraint(condition=models.Q(("agreed_pay__gte", 0)), name="employee_agreed_pay_nonnegative")),
        migrations.AddConstraint(model_name="attendance", constraint=models.UniqueConstraint(fields=("employee", "work_date"), name="one_attendance_record_per_employee_day")),
        migrations.AddConstraint(model_name="attendance", constraint=models.CheckConstraint(condition=models.Q(("check_in__isnull", True)) | models.Q(("check_out__isnull", True)) | models.Q(("check_out__gte", models.F("check_in"))), name="attendance_checkout_after_checkin")),
        migrations.AddConstraint(model_name="employeeledgerentry", constraint=models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="employee_ledger_amount_positive")),
        migrations.AddConstraint(model_name="employeeledgerentry", constraint=models.UniqueConstraint(condition=models.Q(("reversal_of__isnull", False)), fields=("reversal_of",), name="one_reversal_per_employee_ledger_entry")),
        migrations.AddConstraint(model_name="payrollperiod", constraint=models.UniqueConstraint(fields=("start_date", "end_date"), name="unique_workforce_payroll_period")),
        migrations.AddConstraint(model_name="payrollperiod", constraint=models.CheckConstraint(condition=models.Q(("end_date__gte", models.F("start_date"))), name="workforce_payroll_end_after_start")),
        migrations.AddConstraint(model_name="payrollrecord", constraint=models.UniqueConstraint(fields=("period", "employee"), name="one_workforce_payroll_record_per_employee_period")),
        migrations.AddConstraint(model_name="payrollrecord", constraint=models.CheckConstraint(condition=models.Q(("payable_days__gte", 0)), name="workforce_payable_days_nonnegative")),
        migrations.AddConstraint(model_name="payrollrecord", constraint=models.CheckConstraint(condition=models.Q(("gross_pay__gte", 0)), name="workforce_gross_pay_nonnegative")),
        migrations.AddConstraint(model_name="payrollrecord", constraint=models.CheckConstraint(condition=models.Q(("approved_deductions__gte", 0)), name="workforce_deductions_nonnegative")),
        migrations.AddConstraint(model_name="payrollrecord", constraint=models.CheckConstraint(condition=models.Q(("bonus__gte", 0)), name="workforce_bonus_nonnegative")),
        migrations.AddConstraint(model_name="payrollrecord", constraint=models.CheckConstraint(condition=models.Q(("net_pay__gte", 0)), name="workforce_net_pay_nonnegative")),
        migrations.AddConstraint(model_name="payrollrecord", constraint=models.CheckConstraint(condition=models.Q(("amount_paid__gte", 0)), name="workforce_amount_paid_nonnegative")),
    ]
