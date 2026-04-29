from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("complaints", "0008_remove_complaint_incident_address_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="complaintmessage",
            name="channel",
            field=models.CharField(
                choices=[
                    ("department", "Citizen and Assigned Department"),
                    ("admin", "Citizen and Local Admin"),
                ],
                default="department",
                max_length=20,
            ),
        ),
    ]

