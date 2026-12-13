import django.db.models.deletion
import guides.logos
from django.db import migrations, models

# The fixed list that services used before this migration.
CATEGORIES = [
    ("entertainment", "Entertainment"),
    ("ai", "AI tools"),
    ("design", "Design"),
    ("work", "Work"),
    ("storage", "Storage"),
    ("learning", "Learning"),
    ("security", "Security"),
    ("shopping", "Shopping"),
    ("other", "Other"),
]


def text_to_categories(apps, schema_editor):
    """Make one Category for each text, then link every service to its category."""
    Category = apps.get_model("guides", "Category")
    Service = apps.get_model("guides", "Service")
    for position, (slug, name) in enumerate(CATEGORIES, start=1):
        Category.objects.create(slug=slug, name=name, sort_order=position * 10)
    for service in Service.objects.all():
        text = service.old_category
        # get_or_create: a text outside the list still gets a category.
        category, _ = Category.objects.get_or_create(
            slug=text, defaults={"name": text.capitalize()}
        )
        service.category = category
        service.save(update_fields=["category"])


def categories_to_text(apps, schema_editor):
    Service = apps.get_model("guides", "Service")
    for service in Service.objects.select_related("category"):
        service.old_category = service.category.slug[:20]
        service.save(update_fields=["old_category"])


class Migration(migrations.Migration):

    dependencies = [
        ("guides", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=40, unique=True)),
                ("slug", models.SlugField(unique=True)),
                ("sort_order", models.PositiveIntegerField(default=100)),
            ],
            options={
                "verbose_name_plural": "categories",
                "ordering": ["sort_order", "name"],
            },
        ),
        # 1. Keep the text under another name and add an empty link next to it.
        migrations.RenameField("service", "category", "old_category"),
        migrations.AlterField("service", "old_category", models.CharField(default="", max_length=20)),
        migrations.AddField(
            "service",
            "category",
            models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="services", to="guides.category"),
        ),
        # 2. Fill in the links.
        migrations.RunPython(text_to_categories, categories_to_text),
        # 3. Every service has a link now, so it becomes required and the text goes.
        migrations.AlterField(
            "service",
            "category",
            models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="services", to="guides.category"),
        ),
        migrations.RemoveField("service", "old_category"),
        migrations.AddField(
            "service",
            "uploaded_logo",
            models.FileField(blank=True, help_text="SVG or PNG, at most 200 KB. It is used instead of the built-in logo.", upload_to=guides.logos.logo_path, validators=[guides.logos.validate_logo], verbose_name="logo"),
        ),
    ]