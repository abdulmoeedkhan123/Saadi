import json
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_http_methods

from core.models import CashbookAccount, CashbookEntry
from workforce.models import Attendance, Employee, EmployeeLedgerEntry, PayrollPeriod, PayrollRecord


MANAGER_GROUPS = {"Owner", "Manager"}


def is_manager(user):
    return user.is_authenticated and (
        user.is_superuser
        or user.is_staff
        or user.groups.filter(name__in=MANAGER_GROUPS).exists()
    )


def read_json(request):
    if request.content_type != "application/json":
        return None, JsonResponse({"detail": "Content-Type must be application/json."}, status=415)
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, JsonResponse({"detail": "Invalid JSON."}, status=400)
    if not isinstance(payload, dict):
        return None, JsonResponse({"detail": "JSON body must be an object."}, status=400)
    return payload, None


def validation_error_response(error):
    if hasattr(error, "message_dict"):
        errors = error.message_dict
    else:
        errors = {"non_field_errors": error.messages}
    return JsonResponse({"errors": errors}, status=400)


def employee_payload(employee):
    return {
        "id": employee.pk,
        "employee_code": employee.employee_code,
        "name_en": employee.name_en,
        "name_ur": employee.name_ur,
        "phone": employee.phone,
        "role": employee.role,
        "pay_type": employee.pay_type,
        "agreed_pay": str(employee.agreed_pay),
        "joining_date": employee.joining_date.isoformat(),
        "status": employee.status,
        "user_id": employee.user_id,
    }


def attendance_payload(record):
    return {
        "id": str(record.pk),
        "employee_id": record.employee_id,
        "employee_code": record.employee.employee_code,
        "work_date": record.work_date.isoformat(),
        "status": record.status,
        "check_in": record.check_in.isoformat() if record.check_in else None,
        "check_out": record.check_out.isoformat() if record.check_out else None,
        "check_in_location": {
            "latitude": str(record.check_in_latitude) if record.check_in_latitude is not None else None,
            "longitude": str(record.check_in_longitude) if record.check_in_longitude is not None else None,
            "accuracy_m": str(record.check_in_accuracy_m) if record.check_in_accuracy_m is not None else None,
        },
        "check_out_location": {
            "latitude": str(record.check_out_latitude) if record.check_out_latitude is not None else None,
            "longitude": str(record.check_out_longitude) if record.check_out_longitude is not None else None,
            "accuracy_m": str(record.check_out_accuracy_m) if record.check_out_accuracy_m is not None else None,
        },
        "worker_confirmed": record.worker_confirmed,
        "manager_note": record.manager_note,
    }


def ledger_payload(entry):
    return {
        "id": str(entry.pk),
        "employee_id": entry.employee_id,
        "employee_code": entry.employee.employee_code,
        "transaction_date": entry.transaction_date.isoformat(),
        "balance_side": entry.balance_side,
        "effect": entry.effect,
        "entry_type": entry.entry_type,
        "amount": str(entry.amount),
        "description_ur": entry.description_ur,
        "description_en": entry.description_en,
        "reference": entry.reference,
        "reversal_of": str(entry.reversal_of_id) if entry.reversal_of_id else None,
        "created_at": entry.created_at.isoformat(),
    }


def parse_location(payload, prefix):
    values = {}
    for field, minimum, maximum in (
        ("latitude", Decimal("-90"), Decimal("90")),
        ("longitude", Decimal("-180"), Decimal("180")),
        ("accuracy_m", Decimal("0"), Decimal("100000")),
    ):
        raw = payload.get(field)
        if raw in (None, ""):
            values[field] = None
            continue
        try:
            number = Decimal(str(raw))
        except InvalidOperation:
            raise ValueError(f"{field} must be numeric.")
        if not number.is_finite() or not minimum <= number <= maximum:
            raise ValueError(f"{field} is outside its valid range.")
        values[field] = number
    if (values["latitude"] is None) != (values["longitude"] is None):
        raise ValueError("Latitude and longitude must be supplied together.")
    return {
        f"{prefix}_latitude": values["latitude"],
        f"{prefix}_longitude": values["longitude"],
        f"{prefix}_accuracy_m": values["accuracy_m"],
    }


@require_http_methods(["GET", "POST"])
def employees(request):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not is_manager(request.user):
        return JsonResponse({"detail": "Manager permission required."}, status=403)

    if request.method == "GET":
        records = Employee.objects.select_related("user").all()
        status = request.GET.get("status")
        if status:
            records = records.filter(status=status)
        return JsonResponse({"results": [employee_payload(item) for item in records]})

    payload, error = read_json(request)
    if error:
        return error
    allowed = {
        "employee_code", "name_en", "name_ur", "phone", "role", "user_id",
        "pay_type", "agreed_pay", "joining_date", "status",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        return JsonResponse({"errors": {"unknown_fields": unknown}}, status=400)
    employee = Employee()
    for key, value in payload.items():
        if key == "user_id":
            employee.user_id = value
        else:
            setattr(employee, key, value)
    try:
        employee.full_clean()
        employee.save()
    except ValidationError as exc:
        return validation_error_response(exc)
    except IntegrityError:
        return JsonResponse({"detail": "Employee code or user is already assigned."}, status=409)
    return JsonResponse(employee_payload(employee), status=201)


@require_http_methods(["GET", "POST"])
def attendance(request):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)

    manager = is_manager(request.user)
    if request.method == "GET":
        records = Attendance.objects.select_related("employee")
        if not manager:
            try:
                employee = request.user.employee_profile
            except Employee.DoesNotExist:
                return JsonResponse({"detail": "No employee profile is linked to this account."}, status=403)
            records = records.filter(employee=employee)
        employee_id = request.GET.get("employee_id")
        work_date = request.GET.get("work_date")
        if manager and employee_id:
            records = records.filter(employee_id=employee_id)
        if work_date:
            records = records.filter(work_date=work_date)
        return JsonResponse({"results": [attendance_payload(item) for item in records[:500]]})

    payload, error = read_json(request)
    if error:
        return error
    if set(payload) - {"action", "latitude", "longitude", "accuracy_m"}:
        return JsonResponse({"errors": {"unknown_fields": sorted(set(payload) - {"action", "latitude", "longitude", "accuracy_m"})}}, status=400)
    if manager:
        return JsonResponse({"detail": "Use the admin review workflow for manager corrections; worker check-in endpoint is self-service."}, status=400)
    try:
        employee = request.user.employee_profile
    except Employee.DoesNotExist:
        return JsonResponse({"detail": "No employee profile is linked to this account."}, status=403)

    action = payload.get("action")
    if action not in {"check_in", "check_out"}:
        return JsonResponse({"errors": {"action": "Use check_in or check_out."}}, status=400)
    try:
        location = parse_location(payload, "check_in" if action == "check_in" else "check_out")
    except ValueError as exc:
        return JsonResponse({"errors": {"location": str(exc)}}, status=400)

    today = timezone.localdate()
    now = timezone.now()
    try:
        with transaction.atomic():
            record, created = Attendance.objects.select_for_update().get_or_create(
                employee=employee,
                work_date=today,
                defaults={"status": Attendance.Status.PRESENT},
            )
            if action == "check_in":
                if record.check_in:
                    return JsonResponse({"detail": "You have already checked in today."}, status=409)
                record.check_in = now
                for key, value in location.items():
                    setattr(record, key, value)
                record.worker_confirmed = True
            else:
                if not record.check_in:
                    return JsonResponse({"detail": "Check in before checking out."}, status=409)
                if record.check_out:
                    return JsonResponse({"detail": "You have already checked out today."}, status=409)
                record.check_out = now
                for key, value in location.items():
                    setattr(record, key, value)
            record.full_clean()
            record.save()
    except IntegrityError:
        return JsonResponse({"detail": "Attendance already exists; refresh and try again."}, status=409)
    return JsonResponse(attendance_payload(record), status=201 if created else 200)


@require_http_methods(["GET", "POST"])
def employee_ledger(request):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    manager = is_manager(request.user)
    records = EmployeeLedgerEntry.objects.select_related("employee", "reversal_of")
    if not manager:
        try:
            employee = request.user.employee_profile
        except Employee.DoesNotExist:
            return JsonResponse({"detail": "No employee profile is linked to this account."}, status=403)
        records = records.filter(employee=employee)

    if request.method == "GET":
        employee_id = request.GET.get("employee_id")
        if manager and employee_id:
            records = records.filter(employee_id=employee_id)
        return JsonResponse({"results": [ledger_payload(item) for item in records[:500]]})

    if not manager:
        return JsonResponse({"detail": "Manager permission required to create ledger entries."}, status=403)
    payload, error = read_json(request)
    if error:
        return error
    allowed = {
        "employee_id", "transaction_date", "balance_side", "effect",
        "entry_type", "amount", "description_ur", "description_en", "reference",
        "reversal_of",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        return JsonResponse({"errors": {"unknown_fields": unknown}}, status=400)
    if payload.get("reversal_of"):
        try:
            original = EmployeeLedgerEntry.objects.get(pk=payload["reversal_of"])
        except (EmployeeLedgerEntry.DoesNotExist, ValueError):
            return JsonResponse({"detail": "Original ledger entry not found."}, status=404)
        if original.employee_id != payload.get("employee_id"):
            return JsonResponse({"detail": "A reversal must belong to the same employee."}, status=400)
        payload["balance_side"] = original.balance_side
        payload["effect"] = (
            EmployeeLedgerEntry.Effect.DECREASE
            if original.effect == EmployeeLedgerEntry.Effect.INCREASE
            else EmployeeLedgerEntry.Effect.INCREASE
        )
        payload["entry_type"] = EmployeeLedgerEntry.EntryType.REVERSAL

    entry = EmployeeLedgerEntry(created_by=request.user)
    for key, value in payload.items():
        if key == "employee_id":
            entry.employee_id = value
        elif key == "reversal_of":
            entry.reversal_of_id = value or None
        else:
            setattr(entry, key, value)
    try:
        entry.full_clean()
        entry.save()
    except ValidationError as exc:
        return validation_error_response(exc)
    except IntegrityError:
        return JsonResponse({"detail": "This entry may already have been reversed."}, status=409)
    return JsonResponse(ledger_payload(entry), status=201)


def payroll_period_payload(period):
    return {
        "id": period.pk,
        "start_date": period.start_date.isoformat(),
        "end_date": period.end_date.isoformat(),
        "pay_date": period.pay_date.isoformat(),
        "is_closed": period.is_closed,
        "record_count": period.records.count(),
        "paid_count": period.records.filter(status=PayrollRecord.Status.PAID).count(),
        "outstanding_total": str(sum(
            (record.amount_due for record in period.records.all()),
            Decimal("0"),
        )),
    }


def payroll_record_payload(record):
    return {
        "id": record.pk,
        "period_id": record.period_id,
        "employee_id": record.employee_id,
        "employee_code": record.employee.employee_code,
        "employee_name": record.employee.name_en,
        "payable_days": str(record.payable_days),
        "gross_pay": str(record.gross_pay),
        "approved_deductions": str(record.approved_deductions),
        "bonus": str(record.bonus),
        "net_pay": str(record.net_pay),
        "amount_paid": str(record.amount_paid),
        "amount_due": str(record.amount_due),
        "status": record.status,
    }


@require_http_methods(["GET", "POST"])
def payroll_periods(request):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not is_manager(request.user):
        return JsonResponse({"detail": "Manager permission required."}, status=403)
    if request.method == "GET":
        periods = PayrollPeriod.objects.prefetch_related("records").all()
        return JsonResponse({"results": [payroll_period_payload(item) for item in periods]})

    payload, error = read_json(request)
    if error:
        return error
    unknown = sorted(set(payload) - {"start_date", "end_date", "pay_date"})
    if unknown:
        return JsonResponse({"errors": {"unknown_fields": unknown}}, status=400)
    parsed = {}
    for field in ("start_date", "end_date", "pay_date"):
        value = parse_date(str(payload.get(field, "")))
        if value is None:
            return JsonResponse({"errors": {field: ["Enter a valid ISO date."]}}, status=400)
        parsed[field] = value
    period = PayrollPeriod(**parsed)
    try:
        period.full_clean()
        period.save()
    except ValidationError as exc:
        return validation_error_response(exc)
    except IntegrityError:
        return JsonResponse({"detail": "A payroll period with these dates already exists."}, status=409)
    return JsonResponse(payroll_period_payload(period), status=201)


@require_http_methods(["GET", "POST"])
def payroll_records(request, period_id):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not is_manager(request.user):
        return JsonResponse({"detail": "Manager permission required."}, status=403)
    try:
        period = PayrollPeriod.objects.get(pk=period_id)
    except PayrollPeriod.DoesNotExist:
        return JsonResponse({"detail": "Payroll period not found."}, status=404)
    if request.method == "GET":
        records = period.records.select_related("employee")
        return JsonResponse({"results": [payroll_record_payload(item) for item in records]})
    if period.is_closed:
        return JsonResponse({"detail": "Payroll period is closed."}, status=409)

    payload, error = read_json(request)
    if error:
        return error
    allowed = {"employee_id", "payable_days", "gross_pay", "approved_deductions", "bonus"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        return JsonResponse({"errors": {"unknown_fields": unknown}}, status=400)
    try:
        employee_id = int(payload.get("employee_id"))
        employee = Employee.objects.get(pk=employee_id, status=Employee.Status.ACTIVE)
    except (TypeError, ValueError, Employee.DoesNotExist):
        return JsonResponse({"errors": {"employee_id": ["Select an active employee."]}}, status=400)

    amounts = {}
    for field, default in (("payable_days", "0"), ("gross_pay", None), ("approved_deductions", "0"), ("bonus", "0")):
        raw = payload.get(field, default)
        try:
            value = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError):
            return JsonResponse({"errors": {field: ["Enter a valid number."]}}, status=400)
        if not value.is_finite() or value < 0:
            return JsonResponse({"errors": {field: ["Value must be zero or greater."]}}, status=400)
        amounts[field] = value
    net_pay = amounts["gross_pay"] + amounts["bonus"] - amounts["approved_deductions"]
    if net_pay < 0:
        return JsonResponse({"errors": {"approved_deductions": ["Deductions cannot exceed gross pay plus bonus."]}}, status=400)

    record = PayrollRecord(
        period=period,
        employee=employee,
        payable_days=amounts["payable_days"],
        gross_pay=amounts["gross_pay"],
        approved_deductions=amounts["approved_deductions"],
        bonus=amounts["bonus"],
        net_pay=net_pay,
    )
    try:
        record.full_clean()
        record.save()
    except ValidationError as exc:
        return validation_error_response(exc)
    except IntegrityError:
        return JsonResponse({"detail": "A payroll record already exists for this employee and period."}, status=409)
    return JsonResponse(payroll_record_payload(record), status=201)


@require_http_methods(["POST"])
def approve_payroll_record(request, record_id):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not is_manager(request.user):
        return JsonResponse({"detail": "Manager permission required."}, status=403)
    with transaction.atomic():
        try:
            record = PayrollRecord.objects.select_for_update().select_related("employee", "period").get(pk=record_id)
        except PayrollRecord.DoesNotExist:
            return JsonResponse({"detail": "Payroll record not found."}, status=404)
        if record.period.is_closed:
            return JsonResponse({"detail": "Payroll period is closed."}, status=409)
        if record.status != PayrollRecord.Status.DRAFT:
            return JsonResponse({"detail": "Only draft payroll records can be approved."}, status=409)
        record.status = PayrollRecord.Status.APPROVED
        record.approved_by = request.user
        record.save(update_fields=["status", "approved_by", "updated_at"])
    return JsonResponse(payroll_record_payload(record))


@require_http_methods(["POST"])
def payroll_record_payment(request, record_id):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not is_manager(request.user):
        return JsonResponse({"detail": "Manager permission required."}, status=403)
    payload, error = read_json(request)
    if error:
        return error
    unknown = sorted(set(payload) - {"account_id", "amount", "transaction_date", "reference"})
    if unknown:
        return JsonResponse({"errors": {"unknown_fields": unknown}}, status=400)
    try:
        account_id = int(payload.get("account_id"))
        account = CashbookAccount.objects.get(pk=account_id, is_active=True)
    except (TypeError, ValueError, CashbookAccount.DoesNotExist):
        return JsonResponse({"errors": {"account_id": ["Select an active cash account."]}}, status=400)
    try:
        amount = Decimal(str(payload.get("amount")))
    except (InvalidOperation, TypeError, ValueError):
        return JsonResponse({"errors": {"amount": ["Enter a valid amount."]}}, status=400)
    if not amount.is_finite() or amount <= 0:
        return JsonResponse({"errors": {"amount": ["Amount must be greater than zero."]}}, status=400)
    transaction_date = parse_date(str(payload.get("transaction_date") or timezone.localdate().isoformat()))
    if transaction_date is None:
        return JsonResponse({"errors": {"transaction_date": ["Enter a valid ISO date."]}}, status=400)

    with transaction.atomic():
        try:
            record = PayrollRecord.objects.select_for_update().select_related("employee", "period").get(pk=record_id)
        except PayrollRecord.DoesNotExist:
            return JsonResponse({"detail": "Payroll record not found."}, status=404)
        if record.period.is_closed:
            return JsonResponse({"detail": "Payroll period is closed."}, status=409)
        if record.status not in {PayrollRecord.Status.APPROVED, PayrollRecord.Status.PART_PAID}:
            return JsonResponse({"detail": "Approve payroll before recording payment."}, status=409)
        if amount > record.amount_due:
            return JsonResponse({"errors": {"amount": ["Payment exceeds the outstanding payroll amount."]}}, status=409)
        reference = payload.get("reference") or f"PAYROLL-{record.pk}"
        cash_entry = CashbookEntry(
            account=account,
            entry_type=CashbookEntry.EntryType.OUTFLOW,
            amount=amount,
            transaction_date=transaction_date,
            category="payroll",
            description=f"Payroll payment to {record.employee.employee_code} for {record.period.start_date} to {record.period.end_date}",
            reference=reference,
            created_by=request.user,
        )
        ledger_entry = EmployeeLedgerEntry(
            employee=record.employee,
            transaction_date=transaction_date,
            balance_side=EmployeeLedgerEntry.BalanceSide.EMPLOYEE_PAYABLE,
            effect=EmployeeLedgerEntry.Effect.DECREASE,
            entry_type=EmployeeLedgerEntry.EntryType.PAYMENT,
            amount=amount,
            description_en="Payroll payment",
            reference=reference,
            created_by=request.user,
        )
        try:
            cash_entry.full_clean()
            ledger_entry.full_clean()
        except ValidationError as exc:
            return validation_error_response(exc)
        cash_entry.save()
        ledger_entry.save()
        record.amount_paid += amount
        record.status = (
            PayrollRecord.Status.PAID
            if record.amount_paid == record.net_pay
            else PayrollRecord.Status.PART_PAID
        )
        record.save(update_fields=["amount_paid", "status", "updated_at"])
    return JsonResponse({
        "payroll": payroll_record_payload(record),
        "cashbook_entry_id": cash_entry.pk,
        "employee_ledger_entry_id": str(ledger_entry.pk),
    }, status=201)


@require_http_methods(["POST"])
def close_payroll_period(request, period_id):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not is_manager(request.user):
        return JsonResponse({"detail": "Manager permission required."}, status=403)
    with transaction.atomic():
        try:
            period = PayrollPeriod.objects.select_for_update().get(pk=period_id)
        except PayrollPeriod.DoesNotExist:
            return JsonResponse({"detail": "Payroll period not found."}, status=404)
        if not period.records.exists():
            return JsonResponse({"detail": "A payroll period with no records cannot be closed."}, status=409)
        if period.records.exclude(status=PayrollRecord.Status.PAID).exists():
            return JsonResponse({"detail": "All payroll records must be fully paid before closing."}, status=409)
        period.is_closed = True
        period.save(update_fields=["is_closed"])
    return JsonResponse(payroll_period_payload(period))
