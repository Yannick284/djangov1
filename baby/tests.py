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
