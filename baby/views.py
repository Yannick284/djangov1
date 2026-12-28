import csv
import logging
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import growth
from .forms import CaregiverForm, ChildForm
from .importer import import_pdf, import_growth_csv
from .models import Caregiver, Child, Event, Measurement
from .services import children_for, daily_summary, day_bounds
from .timeline import week_blocks

logger = logging.getLogger(__name__)


def _child(request):
    """L'enfant choisi, toujours parmi ceux auxquels le compte a accès."""
    children = children_for(request.user).order_by("pk")
    return children.filter(pk=request.session.get("baby_child")).first() or children.first()


def _can_add(user):
    # L'inscription au site est ouverte : créer un profil reste réservé à l'admin et aux parents.
    return user.is_superuser or Caregiver.objects.filter(user=user, role=Caregiver.Role.PARENT).exists()


def _number(value, low, high, default=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if low <= number <= high else default


def _ago(request):
    """Heure de la saisie : maintenant, moins le nombre de minutes choisi."""
    return timezone.now() - timedelta(minutes=_number(request.POST.get("ago"), 0, 1440, 0))


def _save(request, child, **fields):
    Event.objects.create(child=child, created_by=request.user, **fields)
    messages.success(request, "Saved.")
    return redirect("baby:home")


@login_required
def home(request):
    child = _child(request)
    if child is None:
        return render(request, "baby/no_child.html", {"can_add": _can_add(request.user)})
    events = child.events.all()
    return render(request, "baby/home.html", {
        "child": child,
        "clear_timer": request.session.pop("clear_timer", ""),
        "summary": _readable(daily_summary(child, timezone.localdate())),
        "last_feed": events.filter(kind__in=["breast", "bottle"]).first(),
        "last_diaper": events.filter(kind="diaper").first(),
        "last_sleep": events.filter(kind="sleep").first(),
    })


def _readable(summary):
    hours, rest = divmod(summary["sleep_seconds"], 3600)
    return {
        "sleep": f"{hours} h {rest // 60:02d}",
        "feeds": summary["breast_count"] + summary["bottle_count"],
        "ml": summary["bottle_ml"],
        "diapers": sum(summary["diapers"].values()),
    }


@login_required
def breast(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    if request.method == "POST":
        left = _number(request.POST.get("left"), 0, 7200, 0)
        right = _number(request.POST.get("right"), 0, 7200, 0)
        side = request.POST.get("first_side")
        if left + right and side in ("L", "R"):
            elapsed = _number(request.POST.get("elapsed"), 0, 86400, left + right)
            end = timezone.now()
            response = _save(request, child, kind="breast", left_seconds=left, right_seconds=right,
                             first_side=side, started_at=end - timedelta(seconds=elapsed), ended_at=end)
            # Lu par la page d'accueil pour vider le chronomètre, une fois la tétée enregistrée.
            request.session["clear_timer"] = f"tetee-{child.pk}"
            return response
        messages.error(request, "Start the timer before finishing.")
    last = child.events.filter(kind="breast").first()
    return render(request, "baby/breast.html", {"child": child, "last": last})


@login_required
def bottle(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    if request.method == "POST":
        amount = _number(request.POST.get("amount_ml"), 1, 500)
        milk = request.POST.get("milk")
        if amount and milk in Event.Milk.values:
            return _save(request, child, kind="bottle", amount_ml=amount, milk=milk,
                         started_at=_ago(request))
        messages.error(request, "Enter an amount between 1 and 500 ml.")
    last = child.events.filter(kind="bottle").first()
    return render(request, "baby/bottle.html", {
        "child": child,
        "amount": last.amount_ml if last else 90,
        "milk": last.milk if last else "formula",
        "milks": Event.Milk.choices,
    })


@login_required
def diaper(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    if request.method == "POST" and request.POST.get("diaper") in Event.Diaper.values:
        return _save(request, child, kind="diaper", diaper=request.POST["diaper"],
                     started_at=_ago(request))
    return render(request, "baby/diaper.html", {"child": child, "choices": Event.Diaper.choices})


@login_required
@require_POST
def sleep(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    # "start" ou "stop" explicite : un double appui ne doit pas rouvrir un dodo.
    action = request.POST.get("action")
    current = child.events.filter(kind="sleep", ended_at__isnull=True).first()
    if action == "stop" and current:
        current.ended_at = max(timezone.now(), current.started_at)
        current.save(update_fields=["ended_at", "updated_at"])
        messages.success(request, "Wake-up saved.")
    elif action == "start" and not current:
        try:
            with transaction.atomic():
                Event.objects.create(child=child, kind="sleep", created_by=request.user)
            messages.success(request, "Sleep started.")
        except IntegrityError:
            pass
    return redirect("baby:home")


@login_required
def journal(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get("day", ""))
    except ValueError:
        day = today
    day = min(max(day, child.birth_date - timedelta(days=1)), today)
    start, end = day_bounds(day)
    week = week_blocks(child, day, timezone.now())
    selected = week[-1]["blocks"]
    return render(request, "baby/journal.html", {
        "week": week,
        "lanes": [{"key": key, "title": title, "blocks": [b for b in selected if b["lane"] == key]}
                  for key, title in (("sleep", "Sleep"), ("feed", "Feeds"), ("diaper", "Diapers"))],
        "child": child,
        "day": day,
        "previous": day - timedelta(days=1),
        "next": day + timedelta(days=1) if day < today else None,
        "events": child.events.filter(started_at__gte=start, started_at__lt=end),
        "summary": _readable(daily_summary(child, day)),
    })


@login_required
@require_POST
def delete(request, uid):
    event = get_object_or_404(Event, uid=uid, child__in=children_for(request.user))
    day = timezone.localtime(event.started_at).date()
    event.delete()
    messages.success(request, "Entry deleted.")
    return redirect(f"/baby/journal/?day={day.isoformat()}")


@login_required
def import_report(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    result = growth_result = None
    if request.method == "POST":
        file = request.FILES.get("report")
        if not file or file.size > 5 * 1024 * 1024:
            messages.error(request, "Choose a PDF or CSV file under 5 MB.")
        else:
            is_csv = file.name.lower().endswith(".csv")
            try:
                with transaction.atomic():
                    if is_csv:
                        growth_result = import_growth_csv(child, request.user, file)
                    else:
                        result = import_pdf(child, request.user, file)
            except Exception:
                logger.exception("Import impossible")
                messages.error(request, "This file could not be read.")
            else:
                if result and not result["read"]:
                    messages.error(request, "No activity recognised in this file.")
    return render(request, "baby/import.html", {
        "child": child, "result": result, "growth_result": growth_result,
    })


def _decimal(value):
    """Nombre saisi avec une virgule ou un point ; None si le champ est vide."""
    value = (value or "").strip().replace(",", ".")
    return Decimal(value) if value else None


def _save_measurement(request, child):
    try:
        day = date.fromisoformat(request.POST.get("measured_on", ""))
        values = {
            name: number for name in ("weight_kg", "length_cm")
            if (number := _decimal(request.POST.get(name))) is not None
        }
        if not values or not child.birth_date <= day <= timezone.localdate():
            raise ValueError
        entry = Measurement.objects.filter(child=child, measured_on=day).first()
        entry = entry or Measurement(child=child, measured_on=day, created_by=request.user)
        for name, number in values.items():
            setattr(entry, name, number)
        entry.full_clean()
        entry.save()
    except (ValueError, InvalidOperation, ValidationError):
        messages.error(request, "Check the date (between birth and today), weight (kg) and length (cm).")
        return False
    messages.success(request, "Measurement saved.")
    return True


@login_required
def growth_page(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    if request.method == "POST":
        if request.POST.get("sex") in ("M", "F"):
            child.sex = request.POST["sex"]
            child.save(update_fields=["sex"])
            return redirect("baby:growth")
        if _save_measurement(request, child):
            return redirect("baby:growth")

    entries = list(child.measurements.order_by("measured_on"))
    measures = []
    for field, key, title, unit in (("weight_kg", "weight", "Weight", "kg"),
                                    ("length_cm", "length", "Length / height", "cm")):
        rows = []
        for entry in entries:
            value = getattr(entry, field)
            if value is None:
                continue
            age = (entry.measured_on - child.birth_date).days
            rank = growth.percentile(key, child.sex, age, float(value))
            rows.append({"date": entry.measured_on, "age": age, "value": value,
                         "rank": growth.label(rank),
                         "median": growth.value_at(key, child.sex, age, 50)})
        measures.append({
            "title": title, "unit": unit, "rows": rows[::-1],
            "chart": growth.chart(key, child.sex, [(r["age"], r["value"]) for r in rows]) if child.sex else None,
        })
    return render(request, "baby/growth.html", {
        "child": child, "measures": measures, "entries": entries[::-1],
        "today": timezone.localdate(),
    })


@login_required
@require_POST
def delete_measurement(request, pk):
    get_object_or_404(Measurement, pk=pk, child__in=children_for(request.user)).delete()
    messages.success(request, "Measurement deleted.")
    return redirect("baby:growth")


@login_required
def data_page(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    return render(request, "baby/data.html", {"child": child})


def _cell(value):
    """Empêche un tableur d'exécuter une note commençant comme une formule."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return "" if value is None else value


def _local(moment):
    return timezone.localtime(moment).strftime("%Y-%m-%d %H:%M") if moment else ""


@login_required
def export(request, what):
    child = _child(request)
    if child is None or what not in ("events", "growth"):
        raise Http404
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="baby-{what}-{timezone.localdate()}.csv"'
    response.write("\ufeff")  # pour qu'Excel lise les accents
    writer = csv.writer(response)
    if what == "events":
        writer.writerow(["start", "end", "type", "left_seconds", "right_seconds", "first_side",
                         "amount_ml", "milk", "diaper", "note"])
        for e in child.events.order_by("started_at"):
            writer.writerow([_cell(v) for v in (
                _local(e.started_at), _local(e.ended_at), e.kind, e.left_seconds, e.right_seconds,
                e.first_side, e.amount_ml, e.milk, e.diaper, e.note)])
    else:
        writer.writerow(["date", "weight_kg", "length_cm"])
        for entry in child.measurements.order_by("measured_on"):
            writer.writerow([_cell(v) for v in (entry.measured_on, entry.weight_kg, entry.length_cm)])
    return response


@login_required
def child_page(request):
    child = _child(request)
    if child is None:
        return redirect("baby:child-new")
    parent = Caregiver.objects.filter(child=child, user=request.user, role=Caregiver.Role.PARENT).exists()
    if request.method == "POST" and not parent:
        raise PermissionDenied
    inviting = request.method == "POST" and "invite" in request.POST
    invite = CaregiverForm(request.POST if inviting else None, child=child)
    # La validation d'un ModelForm modifie son instance : on lui donne une copie.
    form = ChildForm(request.POST if request.method == "POST" and not inviting else None,
                     instance=Child.objects.get(pk=child.pk))
    if inviting and invite.is_valid():
        Caregiver.objects.create(child=child, user=invite.cleaned_data["user"], role=invite.cleaned_data["role"])
        messages.success(request, "Access given.")
        return redirect("baby:child")
    if not inviting and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("baby:child")
    return render(request, "baby/child.html", {
        "child": child,
        "children": children_for(request.user).order_by("pk"),
        "form": form if parent else None,
        "invite": invite,
        "caregivers": Caregiver.objects.filter(child=child).select_related("user") if parent else None,
        "can_add": _can_add(request.user),
    })


@login_required
def child_new(request):
    if not _can_add(request.user):
        raise PermissionDenied
    form = ChildForm(request.POST or None)
    if form.is_valid():
        with transaction.atomic():
            child = form.save()
            Caregiver.objects.create(child=child, user=request.user)
        request.session["baby_child"] = child.pk
        messages.success(request, "Profile created.")
        return redirect("baby:home")
    return render(request, "baby/child.html", {"form": form})


@login_required
@require_POST
def switch_child(request):
    child = get_object_or_404(children_for(request.user), pk=_number(request.POST.get("child"), 1, 10**12, 0))
    request.session["baby_child"] = child.pk
    return redirect("baby:home")


@login_required
@require_POST
def remove_caregiver(request, pk):
    mine = Caregiver.objects.filter(user=request.user, role=Caregiver.Role.PARENT).values("child")
    # Jamais soi-même : il reste toujours au moins un parent.
    link = get_object_or_404(Caregiver.objects.exclude(user=request.user), pk=pk, child__in=mine)
    link.delete()
    messages.success(request, "Access removed.")
    return redirect("baby:child")
