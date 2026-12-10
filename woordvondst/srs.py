"""Herhaalplanning met FSRS (90% gewenste retentie).

Vertaling van mijn beoordeling naar een FSRS-rating:
  - Zelf opgehaald + 'Wist ik'          -> Good
  - 'Opnieuw' (open vraag)              -> Again  (komt na ~10 min terug in dezelfde sessie)
  - Goed gekozen na 'Toon opties'       -> Hard   (geslaagd, maar niet zelfstandig: korter interval)
  - Fout gekozen na hint / 'gegokt'     -> Again
Een nieuwe kaart komt pas de dag na het bewaren voor het eerst in 'Vandaag'.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fsrs import Card, Rating, Scheduler

TZ = ZoneInfo("Europe/Amsterdam")
LEARN_AHEAD = timedelta(minutes=20)

scheduler = Scheduler(
    desired_retention=0.9,
    learning_steps=(timedelta(minutes=10),),
    relearning_steps=(timedelta(minutes=10),),
    enable_fuzzing=True,
)

RESULTS = {
    "wist": ("open", Rating.Good),
    "opnieuw": ("open", Rating.Again),
    "hint_goed": ("hint", Rating.Hard),
    "hint_fout": ("hint", Rating.Again),
    "gegokt": ("hint", Rating.Again),
    # Kennismaken: de eerste oefendagen van een nieuw woord direct meerkeuze (herkennen), daarna open vragen
    "mc_goed": ("meerkeuze", Rating.Hard),
    "mc_fout": ("meerkeuze", Rating.Again),
}
MC_DAYS = 3   # aantal oefendagen met meerkeuze voordat een woord open vragen krijgt

# Tweede spoor: actief gebruik (betekenis -> woord typen, invulzin). Eigen FSRS-kaart per woord.
USE_RESULTS = {
    "gebruik_goed": Rating.Good,    # zonder hint goed getypt
    "gebruik_hint": Rating.Hard,    # goed na hint of met één tikfout
    "gebruik_fout": Rating.Again,
}

MASTERY = [("nieuw", "Nieuw"), ("lerend", "Lerend"), ("bekend", "Bekend"), ("meester", "Meester")]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def start_of_tomorrow(now: datetime | None = None) -> datetime:
    local = (now or now_utc()).astimezone(TZ)
    tomorrow = (local + timedelta(days=1)).date()
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=TZ).astimezone(timezone.utc)


def end_of_today(now: datetime | None = None) -> datetime:
    return start_of_tomorrow(now) - timedelta(seconds=1)


def new_card() -> tuple[str, str]:
    """FSRS-kaart voor een nieuw woord; eerste keer oefenen = morgen."""
    due = start_of_tomorrow()
    card = Card(due=due)
    return card.to_json(), iso(due)


def review(fsrs_json: str, result: str, when: datetime | None = None):
    mode, rating = RESULTS[result]
    card = Card.from_json(fsrs_json)
    card, _log = scheduler.review_card(card, rating, when or now_utc())
    return card.to_json(), iso(card.due), mode, int(rating)


def review_use(fsrs_json: str, result: str, when: datetime | None = None):
    rating = USE_RESULTS[result]
    card = Card.from_json(fsrs_json)
    card, _log = scheduler.review_card(card, rating, when or now_utc())
    return card.to_json(), iso(card.due), int(rating)


def is_success(result: str) -> bool:
    return result in ("wist", "hint_goed", "mc_goed", "gebruik_goed", "gebruik_hint")


def retrievability(fsrs_json: str, now: datetime | None = None) -> float:
    try:
        return scheduler.get_card_retrievability(Card.from_json(fsrs_json), now or now_utc())
    except Exception:
        return 0.0


GRADUATE_DAYS = 21   # afgestudeerd = de planning verwacht dat je het over 3 weken nog weet (in beide sporen)


def stability(fsrs_json: str | None) -> float:
    try:
        return float(Card.from_json(fsrs_json).stability or 0) if fsrs_json else 0.0
    except Exception:
        return 0.0


def is_graduated(fsrs_json: str | None, fsrs_use_json: str | None) -> bool:
    return stability(fsrs_json) >= GRADUATE_DAYS and stability(fsrs_use_json) >= GRADUATE_DAYS


def mastery(fsrs_json: str | None, reviewed: bool = True) -> str:
    """Woordbeheersing uit de FSRS-stabiliteit (in dagen)."""
    if not fsrs_json or not reviewed:
        return "nieuw"
    try:
        s = Card.from_json(fsrs_json).stability
    except Exception:
        return "nieuw"
    if not s:
        return "nieuw"
    if s < 3:
        return "lerend"
    if s < 21:
        return "bekend"
    return "meester"


def local_date(now: datetime | None = None) -> str:
    return (now or now_utc()).astimezone(TZ).date().isoformat()


def describe_due(due_iso: str, now: datetime | None = None) -> str:
    now = now or now_utc()
    due = parse(due_iso)
    if due <= now:
        return "vandaag"
    days = (due.astimezone(TZ).date() - now.astimezone(TZ).date()).days
    if days <= 0:
        minutes = int((due - now).total_seconds() // 60) + 1
        return f"over {minutes} min" if minutes < 60 else "later vandaag"
    if days == 1:
        return "morgen"
    if days < 14:
        return f"over {days} dagen"
    months = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]
    d = due.astimezone(TZ)
    return f"{d.day} {months[d.month - 1]} {d.year}" if d.year != now.year else f"{d.day} {months[d.month - 1]}"
