import json
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from workforce.models import Attendance, Employee, EmployeeLedgerEntry, PayrollPeriod, PayrollRecord


MANAGER_GROUPS = {"Owner", "Manager"}


def is_manager(user):
    return user.is_authenticated and (
        user.is_superuser
        or user.is_staff
        or user.groups.filter(name__in=MANAGER_GROUPS).exists()
    )


def read_json(request):
    content_type = (request.content_type or "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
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
        try:
            payload_employee_id = int(payload.get("employee_id"))
        except (TypeError, ValueError):
            return JsonResponse({"errors": {"employee_id": ["A valid integer employee_id is required."]}}, status=400)
        if original.employee_id != payload_employee_id:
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


@require_http_methods(["GET"])
def payroll_periods(request):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not is_manager(request.user):
        return JsonResponse({"detail": "Manager permission required."}, status=403)
    periods = PayrollPeriod.objects.prefetch_related("records").all()
    results = []
    for period in periods:
        results.append({
            "id": period.pk,
            "start_date": period.start_date.isoformat(),
            "end_date": period.end_date.isoformat(),
            "pay_date": period.pay_date.isoformat(),
            "is_closed": period.is_closed,
            "record_count": period.records.count(),
            "paid_count": period.records.filter(status=PayrollRecord.Status.PAID).count(),
        })
    return JsonResponse({"results": results})
