from django.db import migrations


def seed(apps, schema_editor):
    # Articles visibles par l'administrateur seul ; modifiable dans l'admin.
    apps.get_model("access", "SectionAccess").objects.get_or_create(section="articles", defaults={"minimum": 30})


class Migration(migrations.Migration):
    dependencies = [("access", "0003_articles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
