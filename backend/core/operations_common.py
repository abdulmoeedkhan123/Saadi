from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from core.api import item_stock_expression, read_json, validation_response
from core.finance_api import (
    clean_model_field,
    finance_manager_error,
    parse_id,
    parse_transaction_date,
    unknown_fields,
)
from core.models import (
    CashbookAccount,
    CashbookEntry,
    InventoryItem,
    StockMovement,
)


def create_stock_issue(item_id, quantity, user, notes, required_category=None):
    try:
        item = InventoryItem.objects.select_for_update().get(
            pk=item_id,
            is_active=True,
        )
    except InventoryItem.DoesNotExist:
        return None, JsonResponse(
            {"detail": "Inventory item not found or inactive."},
            status=404,
        )
    if required_category and item.category != required_category:
        return None, JsonResponse(
            {
                "errors": {
                    "inventory_item_id": [
                        f"The inventory item must have category '{required_category}'."
                    ]
                }
            },
            status=400,
        )
    current_stock = (
        InventoryItem.objects.filter(pk=item.pk)
        .annotate(current_stock=item_stock_expression())
        .values_list("current_stock", flat=True)
        .get()
        or 0
    )
    if quantity > current_stock:
        return None, JsonResponse(
            {
                "errors": {
                    "quantity": [
                        f"Insufficient stock; current balance is {current_stock}."
                    ]
                }
            },
            status=409,
        )
    movement = StockMovement(
        item=item,
        movement_type=StockMovement.MovementType.ISSUE,
        quantity=quantity,
        notes=notes,
        created_by=user,
    )
    try:
        movement.full_clean()
    except ValidationError as error:
        return None, validation_response(error)
    movement.save()
    return movement, None


def record_linked_payment(
    request,
    record_model,
    record_id,
    source_field,
    category,
    entry_type,
    not_found_message,
):
    permission_error = finance_manager_error(request)
    if permission_error:
        return permission_error
    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(
        data,
        {"account_id", "amount", "transaction_date", "reference", "description"},
    )
    if error:
        return error
    account_id, error = parse_id(data.get("account_id"), "account_id")
    if error:
        return error
    transaction_date, error = parse_transaction_date(
        data.get("transaction_date"),
        "transaction_date",
        timezone.localdate(),
    )
    if error:
        return error

    with transaction.atomic():
        try:
            record = record_model.objects.select_for_update().get(pk=record_id)
        except record_model.DoesNotExist:
            return JsonResponse({"detail": not_found_message}, status=404)
        try:
            account = CashbookAccount.objects.select_for_update().get(
                pk=account_id,
                is_active=True,
            )
        except CashbookAccount.DoesNotExist:
            return JsonResponse(
                {"detail": "Cash account not found or inactive."},
                status=404,
            )
        amount, error = clean_model_field(
            CashbookEntry,
            "amount",
            data.get("amount"),
        )
        if error:
            return error
        if amount > record.amount_due:
            return JsonResponse(
                {"errors": {"amount": ["Payment exceeds the outstanding balance."]}},
                status=409,
            )
        entry = CashbookEntry(
            account=account,
            entry_type=entry_type,
            amount=amount,
            transaction_date=transaction_date,
            category=category,
            reference=data.get("reference", ""),
            description=data.get("description", ""),
            created_by=request.user,
            **{source_field: record},
        )
        try:
            entry.full_clean()
        except ValidationError as validation_error:
            return validation_response(validation_error)
        entry.save()
    return JsonResponse(
        {
            "id": entry.pk,
            "source_id": record.pk,
            "account_id": account.pk,
            "entry_type": entry.entry_type,
            "amount": str(entry.amount),
            "currency": settings.CURRENCY_CODE,
            "transaction_date": entry.transaction_date.isoformat(),
        },
        status=201,
    )
