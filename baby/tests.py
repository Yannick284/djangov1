from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from decimal import Decimal
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from .models import Caregiver, Child, Event
from .services import children_for, daily_summary

PARIS = ZoneInfo("Europe/Paris")


def at(day, h, m=0):
    return datetime(2026, 12, day, h, m, tzinfo=PARIS)


@override_settings(TIME_ZONE="Europe/Paris")
class BabyTests(TestCase):
    def setUp(self):
        self.child = Child.objects.create(name="Bébé", birth_date=date(2026, 11, 24))

    def add(self, kind, start, **kw):
        return Event.objects.create(child=self.child, kind=kind, started_at=start, **kw)

    def test_summary_splits_sleep_at_midnight(self):
        self.add("sleep", at(24, 23), ended_at=at(25, 1))
        self.add("bottle", at(25, 9), amount_ml=100, milk="formula")
        self.add("breast", at(25, 10), left_seconds=360, first_side="L")
        self.add("diaper", at(25, 8), diaper="wet")
        s = daily_summary(self.child, date(2026, 12, 25))
        self.assertEqual(s["sleep_seconds"], 3600)
        self.assertEqual((s["bottle_count"], s["bottle_ml"]), (1, 100))
        self.assertEqual((s["breast_count"], s["left_seconds"]), (1, 360))
        self.assertEqual(s["diapers"]["wet"], 1)

    def test_open_sleep_counts_until_now(self):
        self.add("sleep", at(25, 10))
        s = daily_summary(self.child, date(2026, 12, 25), now=at(25, 10, 30))
        self.assertEqual(s["sleep_seconds"], 1800)

    def test_database_rejects_bad_rows(self):
        self.add("sleep", at(25, 10))
        bad = [
            dict(kind="sleep", start=at(25, 11)),
            dict(kind="bottle", start=at(25, 9)),
            dict(kind="diaper", start=at(25, 9)),
            dict(kind="breast", start=at(25, 9), ended_at=at(25, 8)),
        ]
        for row in bad:
            with self.subTest(row=row), self.assertRaises(IntegrityError), transaction.atomic():
                self.add(row.pop("kind"), row.pop("start"), **row)

    def test_only_caregivers_see_the_child(self):
        mum, stranger = User.objects.create(username="a"), User.objects.create(username="b")
        Caregiver.objects.create(child=self.child, user=mum)
        self.assertEqual(list(children_for(mum)), [self.child])
        self.assertFalse(children_for(stranger).exists())


class BabyPagesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("parent", password="x")
        self.child = Child.objects.create(name="Bébé", birth_date=date(2026, 11, 24))
        Caregiver.objects.create(child=self.child, user=self.user)
        self.client.force_login(self.user)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get("/baby/").status_code, 302)

    def test_quick_entries_and_pages(self):
        self.client.post("/baby/bottle/", {"amount_ml": "100", "milk": "formula", "ago": "10"})
        self.client.post("/baby/diaper/", {"diaper": "wet"})
        self.client.post("/baby/breastfeed/", {"left": "360", "right": "0", "first_side": "L", "elapsed": "400"})
        self.client.post("/baby/sleep/", {"action": "start"})
        self.client.post("/baby/sleep/", {"action": "start"})
        self.assertEqual(self.child.events.count(), 4)
        self.client.post("/baby/sleep/", {"action": "stop"})
        self.assertIsNotNone(self.child.events.get(kind="sleep").ended_at)
        for url in ["", "breastfeed/", "bottle/", "diaper/", "journal/", "journal/?day=nope", "growth/", "data/"]:
            self.assertEqual(self.client.get(f"/baby/{url}").status_code, 200, url)

    def test_bad_input_saves_nothing(self):
        self.client.post("/baby/bottle/", {"amount_ml": "9999", "milk": "formula"})
        self.client.post("/baby/breastfeed/", {"left": "0", "right": "0"})
        self.assertEqual(self.child.events.count(), 0)

    def test_stranger_cannot_see_or_delete(self):
        event = Event.objects.create(child=self.child, kind="diaper", diaper="wet")
        self.client.force_login(User.objects.create_user("autre"))
        self.assertContains(self.client.get("/baby/"), "No child")
        self.assertEqual(self.client.post(f"/baby/delete/{event.uid}/").status_code, 404)
        self.assertEqual(Event.objects.count(), 1)


class ImportTests(TestCase):
    LINES = [
        "lundi 30 novembre 2026",
        "23:45 Repas Lait infantile 45 ml Rot",
        "23:10 Changement de couche Mixte Grosse couche,",
        "partout",
        "22:20 Repas Allaitement  20 min Démarré G",
        "19:47 Activité Reflux",
        "13:00 Sommeil A dormi 1 h 5 min",
        "Allaitement 20 min (G 20m  D 0m)  1 fois,  Lait infantile 45 ml / 1 fois",
        "Changement de couche 1 fois,  mouillée 0,  sale 0,  mixte 1,  sèche 0",
    ]

    def test_import_is_complete_and_repeatable(self):
        from .importer import import_lines

        child = Child.objects.create(name="Bébé", birth_date=date(2026, 11, 24))
        result = import_lines(child, None, self.LINES)
        self.assertEqual((result["read"], result["added"], result["mismatches"]), (4, 4, []))
        self.assertEqual(result["ignored"], {"Activité": 1})
        self.assertEqual(child.events.get(kind="diaper").note, "Grosse couche, partout")
        self.assertEqual(import_lines(child, None, self.LINES)["added"], 0)


class GrowthAndExportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("parent")
        self.child = Child.objects.create(name="Bébé", birth_date=date(2026, 11, 24), sex="M")
        Caregiver.objects.create(child=self.child, user=self.user)
        self.client.force_login(self.user)

    def test_who_reference_values(self):
        from . import growth

        # Médianes OMS à la naissance : garçons 3,3464 kg et 49,8842 cm, filles 3,2322 kg.
        self.assertAlmostEqual(growth.percentile("weight", "M", 0, 3.3464), 50, places=3)
        self.assertAlmostEqual(growth.value_at("length", "M", 0, 50), 49.8842, places=3)
        self.assertAlmostEqual(growth.value_at("weight", "F", 0, 50), 3.2322, places=3)
        # Repères publiés par l'OMS à la naissance (garçons) : P3 2,5 kg, P97 4,3 kg.
        self.assertAlmostEqual(growth.value_at("weight", "M", 0, 3), 2.5, delta=0.05)
        self.assertAlmostEqual(growth.value_at("weight", "M", 0, 97), 4.3, delta=0.1)

    def test_measurements(self):
        self.client.post("/baby/growth/", {"measured_on": "2026-11-24", "weight_kg": "3,35"})
        self.client.post("/baby/growth/", {"measured_on": "2026-11-24", "length_cm": "50"})
        entry = self.child.measurements.get()
        self.assertEqual((float(entry.weight_kg), float(entry.length_cm)), (3.35, 50.0))
        for bad in ({"weight_kg": "300"}, {"weight_kg": "abc"}, {"weight_kg": "NaN"}, {}):
            self.client.post("/baby/growth/", {"measured_on": "2026-11-25", **bad})
        self.assertEqual(self.child.measurements.count(), 1)
        self.assertContains(self.client.get("/baby/growth/"), "50th")

    def test_export_is_private_and_safe(self):
        Event.objects.create(child=self.child, kind="diaper", diaper="wet", note="=1+1")
        response = self.client.get("/baby/export/events.csv")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("'=1+1", response.content.decode("utf-8-sig"))
        self.client.force_login(User.objects.create_user("autre"))
        self.assertEqual(self.client.get("/baby/export/events.csv").status_code, 404)


class ProfileTests(TestCase):
    def setUp(self):
        self.mum = User.objects.create_user("mum")
        self.dad = User.objects.create_user("dad", email="dad@example.com")
        self.child = Child.objects.create(name="Bébé", birth_date=date(2026, 11, 24))
        Caregiver.objects.create(child=self.child, user=self.mum)
        self.client.force_login(self.mum)
        self.data = {"name": "Nouveau", "birth_date": "2026-11-24", "sex": "M"}

    def test_edit_invite_remove(self):
        self.assertEqual(self.client.get("/baby/child/").status_code, 200)
        self.client.post("/baby/child/", self.data)
        self.child.refresh_from_db()
        self.assertEqual((self.child.name, self.child.sex), ("Nouveau", "M"))
        self.client.post("/baby/child/", {"invite": "1", "username": "dad@example.com", "role": "helper"})
        link = Caregiver.objects.get(user=self.dad)

        self.client.force_login(self.dad)
        self.assertEqual(self.client.post("/baby/child/", self.data).status_code, 403)
        self.assertEqual(self.client.get("/baby/child/new/").status_code, 403)

        self.client.force_login(self.mum)
        self.client.post(f"/baby/child/remove/{link.pk}/")
        self.assertFalse(Caregiver.objects.filter(user=self.dad).exists())

    def test_strangers_cannot_create_or_switch(self):
        self.client.force_login(self.dad)
        self.assertEqual(self.client.post("/baby/child/new/", self.data).status_code, 403)
        self.assertEqual(self.client.post("/baby/child/switch/", {"child": self.child.pk}).status_code, 404)

    def test_parent_adds_second_baby(self):
        self.client.post("/baby/child/new/", self.data)
        self.assertEqual(self.client.session["baby_child"], Child.objects.get(name="Nouveau").pk)
        self.assertContains(self.client.get("/baby/"), "Nouveau")


class JournalVisualTests(TestCase):
    def test_sleep_is_split_between_two_days(self):
        from .timeline import week_blocks

        child = Child.objects.create(name="Bébé", birth_date=date(2026, 11, 24))
        start = datetime(2026, 12, 24, 18, 0, tzinfo=PARIS)
        Event.objects.create(child=child, kind="sleep", started_at=start,
                             ended_at=datetime(2026, 12, 25, 6, 0, tzinfo=PARIS))
        with self.settings(TIME_ZONE="Europe/Paris"):
            week = week_blocks(child, date(2026, 12, 25), start)
        self.assertEqual(week[-2]["blocks"], [{"lane": "sleep", "start": "75.00", "size": "25.00"}])
        self.assertEqual(week[-1]["blocks"], [{"lane": "sleep", "start": "0.00", "size": "25.00"}])


class GrowthImportTests(TestCase):
    CSV = (
        "(N) Name,Tom,,\n(B) Birthday,2026-11-23,,\n(G) Gender,M,,\n"
        "Date,Weight,Height,Head Circ\n"
        "2026-11-23,3.59 kg,51 cm,\n2026-11-28,3.62 kg,,\n2026-12-22,4.78 kg,57.5 cm,\n"
    )

    def setUp(self):
        self.user = get_user_model().objects.create_user("parent", password="x")
        self.child = Child.objects.create(name="Tom", birth_date=date(2026, 11, 23), sex="M")
        Caregiver.objects.create(child=self.child, user=self.user, role=Caregiver.Role.PARENT)
        self.client.force_login(self.user)

    def send(self, text):
        upload = SimpleUploadedFile("tom.csv", text.encode(), content_type="text/csv")
        return self.client.post(reverse("baby:import"), {"report": upload})

    def test_import_and_reimport(self):
        self.assertEqual(self.send(self.CSV).context["growth_result"]["added"], 3)
        self.assertEqual(self.send(self.CSV).context["growth_result"]["unchanged"], 3)
        self.assertEqual(self.child.measurements.count(), 3)
        last = self.child.measurements.get(measured_on=date(2026, 12, 22))
        self.assertEqual((last.weight_kg, last.length_cm), (Decimal("4.78"), Decimal("57.5")))

    def test_bad_rows_are_reported(self):
        result = self.send("date;weight_kg;length_cm\n2026-11-01;3,5;\n2026-12-01;9 lb;\n2026-12-02;4,0;\n")
        self.assertEqual(result.context["growth_result"]["skipped"], ["2026-11-01", "2026-12-01"])
        self.assertEqual(self.child.measurements.get().weight_kg, Decimal("4.0"))
