from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_animal_animalpurchase_animalweight_crop_cropseason_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="cashbookentry",
            name="description_ur",
            field=models.TextField(blank=True),
        ),
    ]
