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
        self.client.post("/baby/biberon/", {"amount_ml": "100", "milk": "formula", "ago": "10"})
        self.client.post("/baby/couche/", {"diaper": "wet"})
        self.client.post("/baby/tetee/", {"left": "360", "right": "0", "first_side": "L", "elapsed": "400"})
        self.client.post("/baby/dodo/", {"action": "start"})
        self.client.post("/baby/dodo/", {"action": "start"})
        self.assertEqual(self.child.events.count(), 4)
        self.client.post("/baby/dodo/", {"action": "stop"})
        self.assertIsNotNone(self.child.events.get(kind="sleep").ended_at)
        for url in ["", "tetee/", "biberon/", "couche/", "journal/", "journal/?jour=n-importe"]:
            self.assertEqual(self.client.get(f"/baby/{url}").status_code, 200, url)

    def test_bad_input_saves_nothing(self):
        self.client.post("/baby/biberon/", {"amount_ml": "9999", "milk": "formula"})
        self.client.post("/baby/tetee/", {"left": "0", "right": "0"})
        self.assertEqual(self.child.events.count(), 0)

    def test_stranger_cannot_see_or_delete(self):
        event = Event.objects.create(child=self.child, kind="diaper", diaper="wet")
        self.client.force_login(User.objects.create_user("autre"))
        self.assertContains(self.client.get("/baby/"), "Aucun enfant")
        self.assertEqual(self.client.post(f"/baby/supprimer/{event.uid}/").status_code, 404)
        self.assertEqual(Event.objects.count(), 1)
