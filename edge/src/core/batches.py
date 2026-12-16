"""Batch creation data; incubation inventory and a candling run are separate."""
from datetime import datetime, time, timezone, timedelta
from uuid import uuid4

BREEDS = {"KAYUMANGGI": "IP-Kayumanggi", "ITIM": "IP-Itim", "KHAKI": "IP-Khaki"}
FARM_TIMEZONE = timezone(timedelta(hours=8))
BATCH_FIELDS = ("batch_id", "batch_code", "breed", "incubator_id", "initial_egg_count", "set_date", "notes")


def validate_batch_record(record):
    result = {key: record.get(key) for key in BATCH_FIELDS}
    for key, maximum in (("batch_id", 64), ("batch_code", 64), ("incubator_id", 64)):
        value = result[key]
        minimum = 3 if key == "batch_code" else 1
        if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
            raise ValueError(f"{key.replace('_', ' ').capitalize()} must contain {minimum}–{maximum} characters.")
        result[key] = value.strip()
    if result["breed"] not in BREEDS:
        raise ValueError("Choose IP-Kayumanggi, IP-Itim or IP-Khaki.")
    quantity = result["initial_egg_count"]
    if type(quantity) is not int or not 1 <= quantity <= 1000000:
        raise ValueError("Original egg count must be a whole number from 1 to 1,000,000.")
    try:
        stamp = datetime.fromisoformat(result["set_date"])
        if stamp.tzinfo is None:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("Enter the actual incubation set date (YYYY-MM-DD).") from None
    if stamp.astimezone(FARM_TIMEZONE).date() > datetime.now(FARM_TIMEZONE).date():
        raise ValueError("Incubation set date cannot be in the future.")
    result["set_date"] = stamp.astimezone(timezone.utc).isoformat()
    notes = result["notes"]
    if notes is not None and (not isinstance(notes, str) or len(notes) > 2000):
        raise ValueError("Notes must contain at most 2,000 characters.")
    return result


def new_batch_record(breed, incubator_id, original_count, set_date, *, batch_id=None, batch_code=None):
    """Generate identity once, or preserve a legacy code and its existing scans."""
    try:
        if isinstance(original_count, bool) or not isinstance(original_count, (str, int)):
            raise ValueError()
        quantity = int(original_count)
        day = datetime.strptime(set_date, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise ValueError("Enter a whole original egg count and set date as YYYY-MM-DD.") from None
    identity = batch_id or str(uuid4())
    code = batch_code or f"BATCH-{datetime.now(FARM_TIMEZONE):%Y%m%d}-{breed[:3]}-{identity[:8].upper()}"
    return validate_batch_record({"batch_id": identity, "batch_code": code, "breed": breed,
        "incubator_id": incubator_id, "initial_egg_count": quantity,
        "set_date": datetime.combine(day, time.min, FARM_TIMEZONE).isoformat(), "notes": None})


def same_batch(left, right):
    """Compare registration acknowledgements without relying on timestamp spelling."""
    return validate_batch_record(left) == validate_batch_record(right)


def assess_batch_availability(record, now: datetime | None = None):
    """Evaluate batch candling progress and whether the batch is overdue or already done."""
    if not record or record.get("needs_details"):
        return {
            "unavailable": False,
            "reason_code": None,
            "elapsed_days": None,
            "day10_due": False,
            "progress_text": "Details required",
            "warning": None,
        }
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    try:
        stamp = datetime.fromisoformat(str(record["set_date"]))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        elapsed_days = max(0, (ref_now.astimezone(timezone.utc) - stamp.astimezone(timezone.utc)).days)
    except (KeyError, ValueError, TypeError):
        elapsed_days = 0

    stage = str(record.get("current_stage") or "SETTING").strip().upper()
    status = str(record.get("status") or "INCUBATING").strip().upper()
    initial = int(record.get("initial_egg_count") or 0)
    scanned = int(record.get("total_scanned") or 0)
    set_count = int(record.get("set_count") or 0)
    next_set = int(record.get("next_set_number") or (set_count + 1))
    code = str(record.get("batch_code") or record.get("batch_id") or "This batch")

    if stage == "DAY_10":
        progress_text = f"Day 10 candling complete ({scanned:,} / {initial:,} scanned)"
    elif stage in ("HATCHED", "COMPLETED") or status in ("COMPLETED", "ARCHIVED"):
        progress_text = f"Batch closed ({scanned:,} / {initial:,} scanned)"
    elif scanned > 0:
        progress_text = f"Partially candled ({scanned:,} / {initial:,} scanned)"
    else:
        progress_text = f"Not candled (0 / {initial:,} scanned)"

    unavailable = False
    reason_code = None
    warning = None
    if status in ("COMPLETED", "ARCHIVED") or stage in ("HATCHED", "COMPLETED"):
        unavailable = True
        reason_code = "CLOSED"
        warning = (
            f"{code} is already closed ({stage.lower()} / {status.lower()}). "
            f"Confirm override only if you intentionally need to scan it again (will be tagged as Set {next_set})."
        )
    elif stage == "DAY_10":
        unavailable = True
        reason_code = "ALREADY_CANDLED"
        warning = (
            f"{code} has already completed Day 10 candling ({scanned:,} / {initial:,} eggs scanned). "
            f"Confirm override only if you intentionally want to re-candle as Set {next_set}."
        )
    elif elapsed_days >= 28:
        unavailable = True
        reason_code = "OVERDUE_HATCH"
        warning = (
            f"{code} is overdue (Day {elapsed_days} of 28 — past Day 28 hatch window). "
            f"Confirm override only if you intentionally need to run this overdue batch (tagged Set {next_set})."
        )

    return {
        "unavailable": unavailable,
        "reason_code": reason_code,
        "elapsed_days": elapsed_days,
        "day10_due": stage == "SETTING" and elapsed_days >= 10,
        "set_count": set_count,
        "next_set_number": next_set,
        "progress_text": progress_text,
        "warning": warning,
    }
