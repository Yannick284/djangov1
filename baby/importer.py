"""Import du rapport PDF de l'application « Baby Tracker » (nighp.com)."""
import csv
import io
import re
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Event, Measurement

MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
DAY = re.compile(r"^(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche) (\d{1,2})(?:er)? (\w+) (\d{4})$")
ENTRY = re.compile(r"^(\d{1,2}):(\d{2}) (Repas|Changement de couche|Sommeil|Activité|Tirage)\b\s*(.*)$")
DURATION = r"(?:(\d+) h)?\s*(?:(\d+) min)?"
DIAPERS = {"Mouillée": "wet", "Sale": "dirty", "Mixte": "mixed", "Sèche": "dry"}
# En-têtes de page et totaux du jour : jamais la suite d'une note.
SKIP = re.compile(r"^(Rapport quotidien|Créé dans|\d+$|\d\d/\d\d/\d{4}|Allaitement |Lait |"
                  r"Changement de couche \d+ fois|A dormi |Tirage \d+ fois|Sieste )")


def _minutes(hours, minutes):
    return int(hours or 0) * 60 + int(minutes or 0)


def read_lines(lines):
    """Renvoie (entrées, totaux annoncés par le rapport pour chaque jour)."""
    entries, totals, day, current = [], {}, None, None
    for raw in lines:
        line = " ".join(raw.split())
        if not line:
            continue
        if found := DAY.match(line.lower()):
            number, month, year = found.groups()
            day, current = date(int(year), MONTHS.index(month) + 1, int(number)), None
        elif day and (found := ENTRY.match(line)):
            hour, minute, category, rest = found.groups()
            current = {"day": day, "time": (int(hour), int(minute)), "category": category, "rest": rest}
            entries.append(current)
        elif SKIP.match(line):
            current = None
            if day:
                total = totals.setdefault(day, Counter())
                if found := re.search(r"Lait [^/]*?(\d+) ml / (\d+) fois", line):
                    total["ml"], total["bottle"] = int(found[1]), int(found[2])
                if line.startswith("Allaitement") and (found := re.search(r"\) (\d+) fois", line)):
                    total["breast"] = int(found[1])
                if found := re.match(r"Changement de couche (\d+) fois", line):
                    total["diaper"] = int(found[1])
        elif current:
            current["rest"] += " " + line
    return entries, totals


def _fields(entry):
    category, rest = entry["category"], entry["rest"]
    if category == "Repas":
        if found := re.match(r"Lait (infantile|maternel)(?: tiré)? (\d+) ml\s*(.*)", rest):
            amount = int(found[2])
            if 1 <= amount <= 500:
                milk = "formula" if found[1] == "infantile" else "breast_milk"
                return {"kind": "bottle", "amount_ml": amount, "milk": milk, "note": found[3]}
        if found := re.match(rf"Allaitement {DURATION}(?: Démarré ([GD]))?\s*(.*)", rest):
            minutes = _minutes(found[1], found[2])
            if minutes:
                # Le rapport ne donne pas la répartition gauche/droite de chaque tétée :
                # on garde la durée totale (début -> fin) sans l'inventer.
                return {"kind": "breast", "first_side": {"G": "L", "D": "R"}.get(found[3], ""),
                        "minutes": minutes, "note": found[4]}
    elif category == "Changement de couche":
        word, _, note = rest.partition(" ")
        if word in DIAPERS:
            return {"kind": "diaper", "diaper": DIAPERS[word], "note": note}
    elif category == "Sommeil":
        if found := re.match(rf"A dormi {DURATION}\s*(.*)", rest):
            minutes = _minutes(found[1], found[2])
            if minutes:
                return {"kind": "sleep", "minutes": minutes, "note": found[3]}
    return None


def import_lines(child, user, lines):
    entries, totals = read_lines(lines)
    tz = timezone.get_current_timezone()
    seen, events, ignored, counted = Counter(), [], Counter(), {}
    for entry in entries:
        fields = _fields(entry)
        if fields is None:
            ignored[entry["category"]] += 1
            continue
        key = f"{child.pk}|{entry['day']}|{entry['time']}|{entry['category']}|{entry['rest']}"
        seen[key] += 1
        start = datetime(*entry["day"].timetuple()[:3], *entry["time"], tzinfo=tz)
        if "minutes" in fields:
            fields["ended_at"] = start + timedelta(minutes=fields.pop("minutes"))
        fields["note"] = fields["note"].strip()[:300]
        # Même ligne du rapport = même identifiant : réimporter ne crée pas de doublon.
        uid = uuid.uuid5(uuid.NAMESPACE_URL, f"{key}|{seen[key]}")
        events.append(Event(uid=uid, child=child, created_by=user, started_at=start, **fields))
        count = counted.setdefault(entry["day"], Counter())
        count[fields["kind"]] += 1
        count["ml"] += fields.get("amount_ml", 0)

    existing = set(Event.objects.filter(uid__in=[e.uid for e in events]).values_list("uid", flat=True))
    new = [e for e in events if e.uid not in existing]
    Event.objects.bulk_create(new)

    mismatches = sorted(
        day for day, total in totals.items()
        if any(counted.get(day, Counter())[name] != value for name, value in total.items())
    )
    return {"read": len(events), "added": len(new), "ignored": dict(ignored),
            "days": len(totals), "mismatches": mismatches}


def import_pdf(child, user, file):
    from pypdf import PdfReader

    reader = PdfReader(file)
    if len(reader.pages) > 500:
        raise ValueError("Rapport trop long.")
    lines = [line for page in reader.pages for line in (page.extract_text() or "").splitlines()]
    return import_lines(child, user, lines)


def _number(text, unit):
    """« 3.59 kg », « 3,59 » ou vide. Une autre unité (lb, in) est refusée."""
    text = (text or "").strip().lower().replace(",", ".")
    if not text:
        return None
    found = re.fullmatch(rf"(\d+(?:\.\d+)?)\s*(?:{unit})?", text)
    if not found:
        raise ValueError(text)
    return Decimal(found[1])


def import_growth_csv(child, user, file):
    """CSV de poids et taille : export de cette appli ou tableau « Baby Tracker »."""
    text = file.read().decode("utf-8-sig")
    header = next((line for line in text.splitlines() if line.lower().startswith(("date", '"date'))), "")
    delimiter = max(",;\t", key=header.count)
    columns, result = None, {"added": 0, "updated": 0, "unchanged": 0, "skipped": []}
    for row in csv.reader(io.StringIO(text), delimiter=delimiter):
        names = [cell.strip().lower() for cell in row]
        if columns is None:
            # Les lignes « Name », « Birthday », « Gender » précèdent l'en-tête.
            if names and names[0] == "date":
                columns = {}
                for index, name in enumerate(names):
                    if name.startswith("weight"):
                        columns["weight_kg"] = (index, "kg")
                    elif name.startswith(("height", "length")):
                        columns["length_cm"] = (index, "cm")
            continue
        if not any(names):
            continue
        try:
            day = date.fromisoformat(names[0])
            values = {}
            for field, (index, unit) in columns.items():
                number = _number(row[index] if index < len(row) else "", unit)
                if number is not None:
                    values[field] = number
            if not values:
                continue  # ligne sans poids ni taille (tour de tête seul)
            if not child.birth_date <= day <= timezone.localdate():
                raise ValueError(day)
            entry = Measurement.objects.filter(child=child, measured_on=day).first()
            is_new = entry is None
            entry = entry or Measurement(child=child, measured_on=day, created_by=user)
            changed = any(getattr(entry, name) != value for name, value in values.items())
            for name, value in values.items():
                setattr(entry, name, value)
            entry.full_clean()
        except (ValueError, ArithmeticError, ValidationError):
            result["skipped"].append(names[0])
            continue
        if changed:
            entry.save()
        result["added" if is_new else "updated" if changed else "unchanged"] += 1
    if not columns:
        raise ValueError("Colonnes introuvables.")
    return result
