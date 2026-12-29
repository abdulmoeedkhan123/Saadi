import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_cashbookaccount_expense_purchase_cashbookentry_and_more"),
        ("roznamcha", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="ocrdraftrow",
            name="posted_expense",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="roznamcha_draft_rows", to="core.expense",
            ),
        ),
        migrations.AddField(
            model_name="ocrdraftrow",
            name="posted_cashbook_entry",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="roznamcha_draft_rows", to="core.cashbookentry",
            ),
        ),
        migrations.AddField(
            model_name="ocrdraftrow",
            name="posted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
