"""Courbes de croissance OMS (méthode LMS)."""
import csv
import math
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist

DATA = Path(__file__).parent / "data"
MAX_AGE = 1826
CURVES = (3, 15, 50, 85, 97)


@lru_cache
def _table(measure):
    with open(DATA / f"who_{measure}.csv") as source:
        return {
            (row["sex"], int(row["age_days"])): (float(row["l"]), float(row["m"]), float(row["s"]))
            for row in csv.DictReader(source)
        }


def _lms(measure, sex, age):
    return _table(measure).get(({"M": "1", "F": "2"}.get(sex), age))


def percentile(measure, sex, age, value):
    lms = _lms(measure, sex, age)
    if lms is None:
        return None
    l, m, s = lms
    z = math.log(value / m) / s if l == 0 else ((value / m) ** l - 1) / (l * s)
    return NormalDist().cdf(z) * 100


def value_at(measure, sex, age, percent):
    lms = _lms(measure, sex, age)
    if lms is None:
        return None
    l, m, s = lms
    z = NormalDist().inv_cdf(percent / 100)
    return m * math.exp(s * z) if l == 0 else m * (1 + l * s * z) ** (1 / l)


def label(value):
    if value is None:
        return "-"
    if value < 1:
        return "below 1st"
    if value > 99:
        return "above 99th"
    number = round(value)
    suffix = "th" if 11 <= number % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def chart(measure, sex, points):
    """Coordonnées SVG : courbes OMS et mesures de l'enfant. points = [(âge en jours, valeur)]."""
    points = [(age, float(value)) for age, value in points if 0 <= age <= MAX_AGE]
    last = max((age for age, _ in points), default=0)
    end = min(MAX_AGE, max(91, int(last * 1.25)))
    ages = sorted({round(end * i / 60) for i in range(61)})
    curves = {p: [(age, value_at(measure, sex, age, p)) for age in ages] for p in CURVES}
    values = [v for curve in curves.values() for _, v in curve] + [v for _, v in points]
    low, high = math.floor(min(values)), math.ceil(max(values))

    def x(age):
        return round(36 + 270 * age / end, 1)

    def y(value):
        return round(210 - 200 * (value - low) / (high - low), 1)

    def path(series):
        return " ".join(f"{x(a)},{y(v)}" for a, v in series)

    step = max(1, round((high - low) / 5))
    months = max(1, round(end / 30.4375 / 6))
    return {
        "curves": [{"percent": p, "path": path(c), "end_y": y(c[-1][1])} for p, c in curves.items()],
        "line": path(points),
        "dots": [{"x": x(a), "y": y(v)} for a, v in points],
        "y_ticks": [{"y": y(v), "label": v} for v in range(low, high + 1, step)],
        "x_ticks": [{"x": x(round(n * 30.4375)), "label": n}
                    for n in range(0, int(end / 30.4375) + 1, months)],
    }
