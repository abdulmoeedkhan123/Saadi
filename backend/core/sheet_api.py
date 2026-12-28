import logging
from dataclasses import dataclass

from django.http import JsonResponse

from core.api import api_endpoint, read_json
from core.google_sheets import (
    GoogleSheetsClient,
    GoogleSheetsConfigurationError,
    GoogleSheetsSchemaError,
    GoogleSheetsServiceError,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SheetTable:
    title: str
    columns: tuple
    id_field: str
    required_fields: tuple
    allow_updates: bool = False

    @property
    def headers(self):
        return tuple(header for _, header in self.columns)

    @property
    def fields(self):
        return tuple(field for field, _ in self.columns)


TABLES = {
    "document-archive": SheetTable(
        title="Document_Archive",
        columns=(
            ("doc_id", "Doc ID"),
            ("report_title", "Report Title"),
            ("report_date", "Report Date"),
            ("source_department", "Source/Department"),
            ("file_reference", "File Reference"),
            ("period_covered", "Period Covered"),
            ("verification_status", "Verification Status"),
            ("notes", "Notes"),
        ),
        id_field="doc_id",
        required_fields=("doc_id", "report_title"),
    ),
    "category-master": SheetTable(
        title="Category_Master",
        columns=(
            ("category_id", "Category ID"),
            ("document_date", "Document Date"),
            ("file_name", "FileName"),
            ("drive_file_link", "DriveFileLink"),
            ("original_language", "Original Language"),
            ("ocr_text", "OCRText"),
            ("transcription_status", "TranscriptionStatus"),
            ("verified_by", "VerifiedBy"),
            ("notes", "Notes"),
        ),
        id_field="category_id",
        required_fields=("category_id", "file_name"),
        allow_updates=True,
    ),
    "bilingual-labels": SheetTable(
        title="Bilingual_Labels",
        columns=(
            ("label_id", "LabelID"),
            ("urdu_script", "Urdu Script"),
            ("english_term", "English Term"),
            ("category", "Catagory"),
            ("notes", "Notes"),
        ),
        id_field="label_id",
        required_fields=("label_id", "urdu_script", "english_term"),
        allow_updates=True,
    ),
    "import-log": SheetTable(
        title="Import_Log",
        columns=(
            ("import_id", "Import ID"),
            ("document_id", "DocumentID"),
            ("import_timestamp", "Import Timestamp"),
            ("source_file_name", "Source File Name"),
            ("target_tab", "Target Tab"),
            ("records_imported", "Records Imported"),
            ("imported_by", "Imported By"),
            ("status", "Status"),
            ("remarks", "Remarks"),
        ),
        id_field="import_id",
        required_fields=("import_id", "status"),
    ),
}


def get_sheets_client():
    return GoogleSheetsClient.from_settings()


def _column_name(index):
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _quoted_title(title):
    return "'" + title.replace("'", "''") + "'"


def _range(table, row_start=None, row_end=None):
    last_column = _column_name(len(table.columns))
    if row_start is None:
        cell_range = f"A:{last_column}"
    else:
        end = row_end if row_end is not None else row_start
        cell_range = f"A{row_start}:{last_column}{end}"
    return f"{_quoted_title(table.title)}!{cell_range}"


def _table_records(client, table):
    values = client.get_values(_range(table))
    if not values:
        raise GoogleSheetsSchemaError(
            f"The {table.title} tab is empty or has no header row."
        )

    headers = tuple(str(value).strip() for value in values[0])
    if headers != table.headers:
        raise GoogleSheetsSchemaError(
            f"The {table.title} tab headers do not match the configured schema."
        )

    records = []
    for row_number, values_row in enumerate(values[1:], start=2):
        padded_row = list(values_row[: len(table.columns)])
        padded_row.extend([""] * (len(table.columns) - len(padded_row)))
        record = {
            field: str(value)
            for (field, _), value in zip(table.columns, padded_row)
        }
        records.append((row_number, record, padded_row))
    return records


def _payload(table, data, *, partial=False):
    unknown_fields = sorted(set(data) - set(table.fields))
    if unknown_fields:
        return None, JsonResponse(
            {"errors": {"unknown_fields": unknown_fields}},
            status=400,
        )

    if table.id_field in data and partial:
        return None, JsonResponse(
            {"errors": {"unknown_fields": [table.id_field]}},
            status=400,
        )

    normalized = {}
    for field, value in data.items():
        if value is None:
            normalized[field] = ""
        elif isinstance(value, (str, int, float, bool)):
            normalized[field] = str(value)
        else:
            return None, JsonResponse(
                {"errors": {field: ["Must be a string, number, boolean, or null."]}},
                status=400,
            )

    if not partial:
        missing_fields = [
            field
            for field in table.required_fields
            if not normalized.get(field, "").strip()
        ]
        if missing_fields:
            return None, JsonResponse(
                {"errors": {field: ["This field is required."] for field in missing_fields}},
                status=400,
            )
    elif not normalized:
        return None, JsonResponse(
            {"errors": {"non_field_errors": ["Provide at least one field to update."]}},
            status=400,
        )
    if not partial:
        normalized = {
            field: normalized.get(field, "")
            for field in table.fields
        }
    return normalized, None


def _configuration_error_response(error):
    logger.error("%s", error)
    return JsonResponse({"detail": str(error)}, status=503)


def _schema_error_response(error):
    logger.error("%s", error)
    return JsonResponse(
        {"detail": "The configured Google Sheet tab has unexpected headers."},
        status=503,
    )


def _service_error_response(error):
    logger.error(
        "Google Sheets API request failed (HTTP status: %s).",
        error.status_code,
    )
    return JsonResponse(
        {"detail": "Google Sheets request failed."},
        status=502,
    )


@api_endpoint("GET", "POST")
def table_collection(request, table_slug):
    table = TABLES.get(table_slug)
    if table is None:
        return JsonResponse({"detail": "Not found."}, status=404)

    data = None
    if request.method == "POST":
        data, error = read_json(request)
        if error:
            return error
        data, error = _payload(table, data)
        if error:
            return error

    try:
        client = get_sheets_client()
        records = _table_records(client, table)
        if request.method == "GET":
            return JsonResponse(
                {"results": [record for _, record, _ in records]},
            )

        record_id = data[table.id_field]
        if any(record[table.id_field] == record_id for _, record, _ in records):
            return JsonResponse(
                {"errors": {table.id_field: ["This ID already exists."]}},
                status=409,
            )
        row = [data[field] for field in table.fields]
        client.append_values(_range(table), row)
        return JsonResponse(data, status=201)
    except GoogleSheetsConfigurationError as error:
        return _configuration_error_response(error)
    except GoogleSheetsSchemaError as error:
        return _schema_error_response(error)
    except GoogleSheetsServiceError as error:
        return _service_error_response(error)


@api_endpoint("GET", "PATCH")
def table_detail(request, table_slug, record_id):
    table = TABLES.get(table_slug)
    if table is None:
        return JsonResponse({"detail": "Not found."}, status=404)
    if request.method == "PATCH" and not table.allow_updates:
        response = JsonResponse(
            {"detail": "This tab is append-only."},
            status=405,
        )
        response["Allow"] = "GET"
        return response

    data = None
    if request.method == "PATCH":
        data, error = read_json(request)
        if error:
            return error
        data, error = _payload(table, data, partial=True)
        if error:
            return error

    try:
        client = get_sheets_client()
        records = _table_records(client, table)
        matches = [
            item
            for item in records
            if item[1][table.id_field] == record_id
        ]
        if not matches:
            return JsonResponse({"detail": "Not found."}, status=404)
        if len(matches) > 1:
            raise GoogleSheetsSchemaError(
                f"The {table.title} tab contains duplicate IDs."
            )

        row_number, record, _ = matches[0]
        if request.method == "GET":
            return JsonResponse(record)

        updated_record = {**record, **data}
        missing_fields = [
            field
            for field in table.required_fields
            if not updated_record[field].strip()
        ]
        if missing_fields:
            return JsonResponse(
                {"errors": {field: ["This field is required."] for field in missing_fields}},
                status=400,
            )
        updated_row = [updated_record[field] for field in table.fields]
        client.update_values(_range(table, row_number), updated_row)
        return JsonResponse(updated_record)
    except GoogleSheetsConfigurationError as error:
        return _configuration_error_response(error)
    except GoogleSheetsSchemaError as error:
        return _schema_error_response(error)
    except GoogleSheetsServiceError as error:
        return _service_error_response(error)
