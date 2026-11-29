"""Cycle logic for HerWell. Estimates only, not medical advice. No Streamlit in here."""
import csv
import io
from datetime import timedelta
from statistics import mean

MIN_VALID_GAP = 15      # dates closer than this are treated as the SAME period
MIN_FOR_FERTILE = 21    # don't estimate a fertile window for very short cycles
UPCOMING_COUNT = 3      # how many future periods to project
DEFAULT_CYCLE = 28      # used for the wheel until two periods have been logged


def clean_starts(dates):
    """Keep only the first date of each period (dates < MIN_VALID_GAP days after
    an earlier one are the same period logged twice). Returns (cleaned, ignored)."""
    dates = sorted(set(dates))
    if not dates:
        return [], []
    cleaned, ignored = [dates[0]], []
    for d in dates[1:]:
        if (d - cleaned[-1]).days < MIN_VALID_GAP:
            ignored.append(d)
        else:
            cleaned.append(d)
    return cleaned, ignored


def estimate_cycle(period_starts):
    """Takes a list of period START dates (datetime.date).

    Returns None if fewer than 2 distinct dates are logged. Otherwise a dict:
      valid (bool), notes (list of str), and if valid:
      avg_len, next_start, fertile_start, fertile_end (None if not estimated),
      upcoming (list of {start, fertile_start, fertile_end} for the next cycles)
    """
    dates = sorted(set(period_starts))
    if len(dates) < 2:
        return None

    cleaned, ignored = clean_starts(dates)

    notes = []
    if ignored:
        names = ", ".join(d.strftime("%d %b") for d in ignored)
        notes.append(
            f"Ignored {names}: less than {MIN_VALID_GAP} days after an earlier date, "
            "so it looks like the same period. Log only the FIRST day of each period."
        )
    if len(cleaned) < 2:
        return {"valid": False, "notes": notes}

    gaps = [(b - a).days for a, b in zip(cleaned, cleaned[1:])]
    recent = gaps[-6:]                      # last 6 cycles at most
    avg = round(mean(recent))

    last = cleaned[-1]
    next_start = last + timedelta(days=avg)

    # Project the next few periods. Each fertile window comes BEFORE its period:
    # ovulation is roughly 14 days before that period starts.
    upcoming = []
    for k in range(UPCOMING_COUNT):
        start = next_start + timedelta(days=avg * k)
        f_start = f_end = None
        if avg >= MIN_FOR_FERTILE:
            ovulation = start - timedelta(days=14)
            f_start = ovulation - timedelta(days=5)
            f_end = ovulation + timedelta(days=1)
        upcoming.append({"start": start, "fertile_start": f_start, "fertile_end": f_end})
    fertile_start, fertile_end = upcoming[0]["fertile_start"], upcoming[0]["fertile_end"]
    if avg < MIN_FOR_FERTILE:
        notes.append("Your average cycle is short, so no fertile window is estimated.")

    if max(recent) - min(recent) > 7:
        notes.append("Your cycle length varies by more than a week, so these estimates are rough.")
    if avg < 21 or avg > 35:
        notes.append(
            "Your average cycle is outside the roughly 21-35 day range that is common "
            "in adults. If this is usual for you, it's worth mentioning to a doctor."
        )
    if max(recent) > 60:
        notes.append(
            "One or more gaps are longer than 60 days. If you missed periods, or just "
            "forgot to log some, update your log. Missed periods are worth discussing "
            "with a doctor."
        )

    return {
        "valid": True,
        "avg_len": avg,
        "next_start": next_start,
        "fertile_start": fertile_start,
        "fertile_end": fertile_end,
        "upcoming": upcoming,
        "notes": notes,
    }


# ---------------------------------------------------------------- phases / wheel
def phase_for_day(day, cycle_len, period_len=5):
    """Estimated phase for a 1-based cycle day: period, follicular, fertile or luteal."""
    period_len = max(1, min(period_len, cycle_len - 1))
    if day <= period_len:
        return "period"
    if cycle_len < MIN_FOR_FERTILE:
        return "follicular" if day <= cycle_len / 2 else "luteal"
    ovulation = cycle_len - 14                    # cycle day of ovulation (estimate)
    if ovulation - 5 <= day <= ovulation + 1:
        return "fertile"
    return "follicular" if day < ovulation - 5 else "luteal"


def cycle_state(period_starts, today, period_len=5):
    """Where is she in her cycle today? None if nothing has been logged yet.

    With fewer than two usable periods, a typical 28-day cycle is assumed
    (used_default=True) so the wheel can still be shown.
    """
    dates = sorted({d for d in period_starts if d <= today})
    if not dates:
        return None
    cleaned, _ = clean_starts(dates)
    est = estimate_cycle(dates)
    used_default = not (est and est["valid"])
    cycle_len = DEFAULT_CYCLE if used_default else est["avg_len"]

    last = cleaned[-1]
    pl = max(1, min(int(period_len), cycle_len - 1))
    cycle_day = (today - last).days + 1
    next_start = last + timedelta(days=cycle_len)
    days_until = (next_start - today).days

    if days_until < 0:
        phase = "late"
    elif days_until == 0:
        phase = "due"
    else:
        phase = phase_for_day(cycle_day, cycle_len, pl)

    return {
        "starts": cleaned,
        "last_start": last,
        "cycle_len": cycle_len,
        "cycle_day": cycle_day,
        "next_start": next_start,
        "days_until": days_until,
        "late_by": max(0, -days_until),
        "phase": phase,
        "period_len": pl,
        "used_default": used_default,
    }


def date_flags(period_starts, today, period_len=5, until=None):
    """Sets of dates for the calendar: logged period days, predicted period days
    and estimated fertile-window days. Predictions run forward until `until`."""
    empty = {"logged": set(), "predicted": set(), "fertile": set()}
    s = cycle_state(period_starts, today, period_len)
    if not s:
        return empty
    n, pl = s["cycle_len"], s["period_len"]
    until = until or (today + timedelta(days=400))

    logged, predicted, fertile = set(), set(), set()
    for start in s["starts"]:                      # periods she has logged
        for i in range(pl):
            d = start + timedelta(days=i)
            (logged if d <= today else predicted).add(d)   # days still to come = predicted

    for k in range(1, 61):                         # future periods
        start = s["last_start"] + timedelta(days=n * k)
        if start - timedelta(days=19) > until:
            break
        for i in range(pl):
            predicted.add(start + timedelta(days=i))
        if n >= MIN_FOR_FERTILE:
            ovulation = start - timedelta(days=14)
            for i in range(-5, 2):
                fertile.add(ovulation + timedelta(days=i))

    fertile -= logged | predicted                  # a period day is never also "fertile"
    return {"logged": logged, "predicted": predicted, "fertile": fertile}


# ---------------------------------------------------------------- data export
def export_csv(period_starts, symptom_log):
    """CSV text of period start dates and daily symptom entries, so users can keep
    their own copy (HerWell itself stores nothing)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["type", "date", "flow", "feelings", "symptoms"])
    for d in sorted(set(period_starts)):
        w.writerow(["period_start", d.isoformat(), "", "", ""])
    for d in sorted(symptom_log):
        e = symptom_log[d]
        w.writerow(["daily_log", d.isoformat(), e.get("flow", ""),
                    "; ".join(e.get("feelings", [])), "; ".join(e.get("symptoms", []))])
    return buf.getvalue()
