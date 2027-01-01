from django.db import migrations

SLUG = "holidays-tour"

# (sequence, old text, new text): holidays no longer have a recurring flag.
REPLACEMENTS = [
    (
        1,
        "Define one-off or recurring holidays with start and end dates,",
        "Define each year's holidays with start and end dates,",
    ),
    (
        2,
        "with their name, start date, end date and whether they recur annually.",
        "with their name, start date and end date.",
    ),
    (
        3,
        "set the start and end dates, choose whether it recurs every year, and",
        "set the start and end dates, and",
    ),
    (
        4,
        "name, start and end dates, recurring status and company.",
        "name, start and end dates and company.",
    ),
    (
        7,
        "by holiday name, date range, company or whether the holiday is recurring.",
        "by year, date range or whether the holiday is available for all. The current year is shown by default.",
    ),
    (
        7,
        "for example, all recurring holidays for a particular company.",
        "for example, all holidays of a previous year.",
    ),
]


def _replace(apps, pairs):
    TourStep = apps.get_model("horilla_tour", "TourStep")
    for sequence, old, new in pairs:
        for step in TourStep.objects.filter(
            tour__slug=SLUG, sequence=sequence, description__contains=old
        ):
            step.description = step.description.replace(old, new)
            step.save(update_fields=["description"])


def forwards(apps, schema_editor):
    _replace(apps, REPLACEMENTS)


def backwards(apps, schema_editor):
    _replace(apps, [(seq, new, old) for seq, old, new in REPLACEMENTS])


class Migration(migrations.Migration):

    dependencies = [
        ("horilla_tour", "0088_alter_tour_is_active_alter_tourprogress_is_active_and_more"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
