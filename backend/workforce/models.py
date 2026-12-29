import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Employee(models.Model):
    class PayType(models.TextChoices):
        WEEKLY = "weekly", "Weekly"
        DAILY = "daily", "Daily"
        MONTHLY = "monthly", "Monthly"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    employee_code = models.CharField(max_length=20, unique=True)
    name_en = models.CharField(max_length=150)
    name_ur = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    role = models.CharField(max_length=100, blank=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee_profile",
    )
    pay_type = models.CharField(
        max_length=10,
        choices=PayType.choices,
        default=PayType.WEEKLY,
    )
    agreed_pay = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    joining_date = models.DateField(default=timezone.localdate)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["employee_code", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(agreed_pay__gte=0),
                name="employee_agreed_pay_nonnegative",
            ),
        ]

    def __str__(self):
        return f"{self.employee_code} - {self.name_en}"


class Attendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LEAVE = "leave", "Leave"
        HALF_DAY = "half_day", "Half day"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name="attendance_records",
    )
    work_date = models.DateField(default=timezone.localdate)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PRESENT,
    )
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)
    check_in_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    check_in_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    check_in_accuracy_m = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    check_out_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    check_out_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    check_out_accuracy_m = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    worker_confirmed = models.BooleanField(default=False)
    manager_note = models.TextField(blank=True)
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="corrected_workforce_attendance",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-work_date", "-check_in"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "work_date"],
                name="one_attendance_record_per_employee_day",
            ),
            models.CheckConstraint(
                condition=(
                    Q(check_in__isnull=True)
                    | Q(check_out__isnull=True)
                    | Q(check_out__gte=models.F("check_in"))
                ),
                name="attendance_checkout_after_checkin",
            ),
        ]

    def clean(self):
        super().clean()
        for prefix in ("check_in", "check_out"):
            latitude = getattr(self, f"{prefix}_latitude")
            longitude = getattr(self, f"{prefix}_longitude")
            accuracy = getattr(self, f"{prefix}_accuracy_m")
            if (latitude is None) != (longitude is None):
                raise ValidationError(
                    {f"{prefix}_latitude": "Latitude and longitude must be supplied together."}
                )
            if latitude is not None and not DecimalRange(-90, 90, latitude):
                raise ValidationError({f"{prefix}_latitude": "Latitude must be between -90 and 90."})
            if longitude is not None and not DecimalRange(-180, 180, longitude):
                raise ValidationError({f"{prefix}_longitude": "Longitude must be between -180 and 180."})
            if accuracy is not None and accuracy < 0:
                raise ValidationError({f"{prefix}_accuracy_m": "GPS accuracy cannot be negative."})


def DecimalRange(minimum, maximum, value):
    return minimum <= value <= maximum


class EmployeeLedgerEntry(models.Model):
    class BalanceSide(models.TextChoices):
        EMPLOYEE_RECEIVABLE = "employee_receivable", "Employee owes owner"
        EMPLOYEE_PAYABLE = "employee_payable", "Owner owes employee"

    class Effect(models.TextChoices):
        INCREASE = "increase", "Increase balance"
        DECREASE = "decrease", "Decrease balance"

    class EntryType(models.TextChoices):
        ADVANCE = "advance", "Salary advance"
        WAGE_EARNED = "wage_earned", "Wages earned"
        PAYMENT = "payment", "Payment"
        PURCHASE = "purchase", "Employee purchase"
        REPAYMENT = "repayment", "Repayment"
        BONUS = "bonus", "Bonus"
        REIMBURSEMENT = "reimbursement", "Reimbursement"
        ADJUSTMENT = "adjustment", "Adjustment"
        REVERSAL = "reversal", "Reversal"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    transaction_date = models.DateField(default=timezone.localdate)
    balance_side = models.CharField(max_length=20, choices=BalanceSide.choices)
    effect = models.CharField(max_length=10, choices=Effect.choices)
    entry_type = models.CharField(max_length=20, choices=EntryType.choices)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    description_ur = models.TextField(blank=True)
    description_en = models.TextField(blank=True)
    reference = models.CharField(max_length=100, blank=True)
    reversal_of = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reversals",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workforce_ledger_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["transaction_date", "created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="employee_ledger_amount_positive",
            ),
            models.UniqueConstraint(
                fields=["reversal_of"],
                condition=Q(reversal_of__isnull=False),
                name="one_reversal_per_employee_ledger_entry",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and EmployeeLedgerEntry.objects.filter(pk=self.pk).exists():
            raise ValidationError("Ledger entries are immutable. Add a reversal instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Ledger entries cannot be deleted. Add a reversal instead.")


class PayrollPeriod(models.Model):
    start_date = models.DateField()
    end_date = models.DateField()
    pay_date = models.DateField()
    is_closed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["start_date", "end_date"],
                name="unique_workforce_payroll_period",
            ),
            models.CheckConstraint(
                condition=Q(end_date__gte=models.F("start_date")),
                name="workforce_payroll_end_after_start",
            ),
        ]

    def clean(self):
        super().clean()
        if self.pay_date and self.pay_date.weekday() != 3:
            raise ValidationError({"pay_date": "Weekly payroll pay date must be Thursday."})
        if self.start_date and self.end_date and self.pay_date:
            if not self.start_date <= self.pay_date <= self.end_date + timedelta(days=7):
                raise ValidationError({"pay_date": "Pay date is outside the payroll period window."})

    def __str__(self):
        return f"{self.start_date} to {self.end_date} (pay {self.pay_date})"


class PayrollRecord(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        PART_PAID = "part_paid", "Part paid"
        PAID = "paid", "Paid"

    period = models.ForeignKey(
        PayrollPeriod,
        on_delete=models.PROTECT,
        related_name="records",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        related_name="payroll_records",
    )
    payable_days = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gross_pay = models.DecimalField(max_digits=12, decimal_places=2)
    approved_deductions = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    bonus = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    net_pay = models.DecimalField(max_digits=12, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_workforce_payroll",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["employee__employee_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["period", "employee"],
                name="one_workforce_payroll_record_per_employee_period",
            ),
            models.CheckConstraint(
                condition=Q(payable_days__gte=0),
                name="workforce_payable_days_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(gross_pay__gte=0),
                name="workforce_gross_pay_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(approved_deductions__gte=0),
                name="workforce_deductions_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(bonus__gte=0),
                name="workforce_bonus_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(net_pay__gte=0),
                name="workforce_net_pay_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(amount_paid__gte=0),
                name="workforce_amount_paid_nonnegative",
            ),
        ]

    def clean(self):
        super().clean()
        if self.gross_pay is not None and self.approved_deductions is not None and self.bonus is not None:
            expected = self.gross_pay + self.bonus - self.approved_deductions
            if expected < 0 or self.net_pay != expected:
                raise ValidationError({"net_pay": "Net pay must equal gross pay plus bonus minus approved deductions."})
        if self.amount_paid is not None and self.net_pay is not None and self.amount_paid > self.net_pay:
            raise ValidationError({"amount_paid": "Paid amount cannot exceed net pay."})

    @property
    def amount_due(self):
        return self.net_pay - self.amount_paid
