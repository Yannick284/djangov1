"""Positions (en % d'une journée) pour les frises du journal."""
from datetime import timedelta

from django.db.models import Q

from .services import day_bounds

LANES = {"sleep": "sleep", "breast": "feed", "bottle": "feed", "diaper": "diaper"}


def week_blocks(child, last_day, now):
    """Les 7 jours qui finissent à last_day, chacun avec ses blocs."""
    days = [last_day - timedelta(days=n) for n in range(6, -1, -1)]
    first, end = day_bounds(days[0])[0], day_bounds(days[-1])[1]
    events = list(child.events.filter(started_at__lt=end).filter(
        Q(started_at__gte=first) | Q(ended_at__gt=first) | Q(kind="sleep", ended_at__isnull=True)
    ))
    week = []
    for day in days:
        start, stop = (moment.timestamp() for moment in day_bounds(day))
        blocks = []
        for event in events:
            begin = event.started_at.timestamp()
            open_sleep = event.kind == "sleep" and event.ended_at is None
            finish = now.timestamp() if open_sleep else (event.ended_at or event.started_at).timestamp()
            finish = max(finish, begin)
            # Un instant (couche, biberon) appartient au jour où il a lieu.
            if not (begin < stop and (finish > start or begin >= start)):
                continue
            left = (max(begin, start) - start) / (stop - start) * 100
            width = (min(finish, stop) - max(begin, start)) / (stop - start) * 100
            blocks.append({"lane": LANES[event.kind], "start": f"{left:.2f}", "size": f"{max(width, 0):.2f}"})
        week.append({"date": day, "blocks": blocks})
    return week
