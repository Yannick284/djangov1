"""Logique commune aux pages web et, plus tard, au serveur MCP."""
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from .models import Child, Event


def children_for(user):
    """Point d'entrée des droits : on ne lit jamais un enfant sans passer par là."""
    return Child.objects.filter(caregiver__user=user)


def day_bounds(day):
    tz = timezone.get_current_timezone()
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    return start, end


def daily_summary(child, day, now=None):
    start, end = day_bounds(day)
    now = now or timezone.now()
    events = child.events.filter(started_at__gte=start, started_at__lt=end)

    feeds = [e for e in events if e.kind == Event.Kind.BREAST]
    bottles = [e for e in events if e.kind == Event.Kind.BOTTLE]
    diapers = [e.diaper for e in events if e.kind == Event.Kind.DIAPER]

    # Un dodo à cheval sur minuit compte pour chaque jour à hauteur de sa part.
    sleeps = child.events.filter(kind=Event.Kind.SLEEP, started_at__lt=end).filter(
        Q(ended_at__gt=start) | Q(ended_at__isnull=True)
    )
    asleep = timedelta()
    for s in sleeps:
        # timestamp() : durée réelle, y compris les nuits de changement d'heure.
        seconds = min(s.ended_at or now, end).timestamp() - max(s.started_at, start).timestamp()
        asleep += timedelta(seconds=max(seconds, 0))

    return {
        "breast_count": len(feeds),
        "left_seconds": sum(e.left_seconds for e in feeds),
        "right_seconds": sum(e.right_seconds for e in feeds),
        "bottle_count": len(bottles),
        "bottle_ml": sum(e.amount_ml for e in bottles),
        "diapers": {value: diapers.count(value) for value in Event.Diaper.values},
        "sleep_seconds": int(asleep.total_seconds()),
    }
