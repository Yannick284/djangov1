from django.db import migrations


def seed(apps, schema_editor):
    SectionAccess = apps.get_model("access", "SectionAccess")
    # CV réservé aux proches ; les outils à tout compte (chacun n'y voit que ses données).
    for section, minimum in {"cv": 20, "reels": 10, "immo": 10, "dividends": 10, "baby": 10}.items():
        SectionAccess.objects.get_or_create(section=section, defaults={"minimum": minimum})
    # Les personnes déjà invitées à suivre un bébé deviennent « Proches ».
    group, _ = apps.get_model("auth", "Group").objects.get_or_create(name="Proches")
    Caregiver = apps.get_model("baby", "Caregiver")
    group.user_set.add(*Caregiver.objects.values_list("user_id", flat=True))


class Migration(migrations.Migration):
    dependencies = [
        ("access", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("baby", "0002_alter_child_options_alter_event_options_child_sex_and_more"),
    ]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
