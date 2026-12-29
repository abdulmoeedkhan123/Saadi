from django.contrib import admin

from roznamcha.models import OCRDraftRow, RegisterScan


class OCRDraftRowInline(admin.TabularInline):
    model = OCRDraftRow
    extra = 0
    readonly_fields = ("raw_text", "confidence", "reviewed_by", "reviewed_at")


@admin.register(RegisterScan)
class RegisterScanAdmin(admin.ModelAdmin):
    list_display = ("id", "original_filename", "page_type", "detected_page_type", "status", "uploaded_by", "uploaded_at")
    list_filter = ("page_type", "detected_page_type", "status", "uploaded_at")
    search_fields = ("original_filename", "ocr_text", "processing_note")
    readonly_fields = ("uploaded_by", "uploaded_at", "reviewed_by", "reviewed_at", "ocr_text")
    inlines = (OCRDraftRowInline,)


@admin.register(OCRDraftRow)
class OCRDraftRowAdmin(admin.ModelAdmin):
    list_display = ("scan", "row_number", "transaction_date", "entry_type", "amount", "status", "reviewed_by", "posted_at")
    list_filter = ("entry_type", "status")
    search_fields = ("description_ur", "description_en", "raw_text")
    readonly_fields = ("raw_text", "confidence", "created_at", "posted_expense", "posted_cashbook_entry", "posted_at")
