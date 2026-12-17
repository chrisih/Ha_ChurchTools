"""Normalize ChurchTools REST responses without exposing raw person data."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Any

UTC = timezone.utc


def object_value(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def positive_id(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        return int(value) or None
    return None


def timestamp(value: Any, local_tz: tzinfo) -> datetime | None:
    if not isinstance(value, str) or len(value) <= 10:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.replace(tzinfo=local_tz)).astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def text_value(*values: Any) -> str:
    return next((v.strip() for v in values if isinstance(v, str) and v.strip()), "")


def service_requests(rows: list[dict], person_id: int, now: datetime,
                     local_tz: tzinfo, counts: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Partition future requests and count only fixed, non-personal rejection reasons."""
    confirmed, pending = [], []
    seen = set()
    stats = dict.fromkeys((
        "received", "confirmed", "pending", "invalid", "other_person",
        "past", "duplicate", "malformed"
    ), 0)
    stats["received"] = len(rows)
    for row in rows:
        event = object_value(row.get("event"))
        request_id = positive_id(row.get("id"))
        row_person_id = positive_id(row.get("personId"))
        if row_person_id is None:
            row_person_id = positive_id(object_value(row.get("person")).get("domainIdentifier"))
        # Explicit mismatches must never leak other people's assignments.
        if row_person_id is not None and row_person_id != person_id:
            stats["other_person"] += 1
            continue
        if (row.get("isValid") is False or row.get("isDeclined") is True
                or event.get("isCanceled") is True):
            stats["invalid"] += 1
            continue
        start = timestamp(event.get("startDate"), local_tz)
        if start is not None and start < now:
            stats["past"] += 1
            continue
        if request_id in seen:
            stats["duplicate"] += 1
            continue
        accepted = row.get("isAccepted", row.get("agreed"))
        if (row_person_id is None or request_id is None or start is None
                or not isinstance(accepted, bool)):
            stats["malformed"] += 1
            continue
        service_id = positive_id(row.get("serviceId"))
        item = {
            "request_id": request_id,
            "service_id": service_id,
            "service": text_value(row.get("serviceName")) or (
                f"Dienst {service_id}" if service_id else "Dienst"
            ),
            "event_id": positive_id(event.get("id")),
            "event": text_value(event.get("name")),
            "start": start.isoformat(),
            "status": "accepted" if accepted is True else "pending",
        }
        end = timestamp(event.get("endDate"), local_tz)
        if end is not None and end > start:
            item["end"] = end.isoformat()
        seen.add(request_id)
        (confirmed if accepted else pending).append(item)
        stats["confirmed" if accepted else "pending"] += 1
    for group in (confirmed, pending):
        group.sort(key=lambda i: (i["start"], i["request_id"]))
    if counts is not None:
        counts.update(stats)
    return confirmed, pending


def next_event(rows: list[dict], keyword: str, now: datetime, local_tz: tzinfo) -> dict | None:
    """Find the next non-canceled event matching the configured search term."""
    matches = []
    for row in rows:
        start = timestamp(row.get("startDate"), local_tz)
        event_id = positive_id(row.get("id"))
        title = text_value(row.get("name"), row.get("title"))
        if (row.get("isCanceled") is True or start is None or start < now
                or event_id is None or keyword.casefold() not in title.casefold()):
            continue
        matches.append({
            "event_id": event_id,
            "title": title,
            "start": start.isoformat(),
        })
    return min(matches, key=lambda x: (x["start"], x["event_id"]), default=None)


def agenda_items(agenda: dict, event_id: int, local_tz: tzinfo) -> list[dict]:
    """Return ordered agenda items; ChurchTools duration is in seconds."""
    raw = agenda.get("items")
    if not isinstance(raw, list):
        raise ValueError("Agenda items missing")
    result = []
    # The API returns items in display order; position is deprecated.
    for index, row in enumerate(raw, 1):
        if not isinstance(row, dict):
            raise ValueError("Invalid agenda item")
        kind = text_value(row.get("type")) or "text"
        title = text_value(row.get("title"), object_value(row.get("song")).get("title"))
        raw_start = object_value(row.get("startTimes")).get(str(event_id)) or row.get("start")
        start = timestamp(raw_start, local_tz)
        duration = row.get("duration")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration < 0:
            duration = None
        result.append({
            "position": index,
            "title": title,
            "type": kind,
            "start": start.isoformat() if start else None,
            "duration_seconds": duration,
            "duration_minutes": round(duration / 60, 2) if duration is not None else None,
            "before_event": row.get("isBeforeEvent") is True,
        })
    return result


def _all_day(value: Any, local_tz: tzinfo) -> date | None:
    if not isinstance(value, str):
        return None
    if len(value) == 10:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    dt = timestamp(value, local_tz)
    return dt.astimezone(local_tz).date() if dt else None


def appointment(row: dict, local_tz: tzinfo) -> dict | None:
    """Use calculated occurrence dates, not the original recurrence start."""
    data = object_value(row.get("appointment")) or row
    base = object_value(data.get("base")) or data
    calculated = object_value(data.get("calculated")) or data
    raw_start, raw_end = calculated.get("startDate"), calculated.get("endDate")
    all_day = base.get("allDay") is True or isinstance(raw_start, str) and len(raw_start) == 10
    if all_day:
        start, end = _all_day(raw_start, local_tz), _all_day(raw_end, local_tz)
        if start is None or end is None or end < start:
            return None
        # ChurchTools date-only ranges include their final date.
        end += timedelta(days=1)
    else:
        start, end = timestamp(raw_start, local_tz), timestamp(raw_end, local_tz)
        if start is None or end is None or end <= start:
            return None
    title = text_value(base.get("title"), base.get("caption")) or "ChurchTools Termin"
    suffix = text_value(row.get("titleSuffix"))
    if suffix:
        title = f"{title} {suffix}"
    calendar = object_value(base.get("calendar"))
    address = object_value(base.get("address"))
    return {
        "start": start, "end": end, "summary": title,
        "description": text_value(base.get("description"), base.get("information")),
        "location": text_value(base.get("location"), address.get("name")),
        "_appointment_id": positive_id(base.get("id")),
        "uid": text_value(calculated.get("iCalUid")) or (
            f"{calendar.get('id', '')}-{base.get('id', '')}-{start.isoformat()}"
        ),
    }


def boundary(value: date | datetime, local_tz: tzinfo) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=local_tz)
    return datetime.combine(value, time.min, tzinfo=local_tz)


def appointments(rows: list[dict], local_tz: tzinfo) -> list[dict]:
    result = {}
    for row in rows:
        if item := appointment(row, local_tz):
            result[(item["uid"], item["start"])] = item
    return sorted(result.values(), key=lambda item: boundary(item["start"], local_tz))


def assignment_description(row: dict, agendas: dict, local_tz: tzinfo) -> str:
    """Describe only the normalized agenda of this assignment's own event."""
    if row.get("status") != "accepted" or row.get("request_id") not in agendas:
        return ""
    items = agendas[row["request_id"]]
    if items is None:
        return "Gottesdienst-Ablauf nicht verfügbar."
    if not items:
        return "Noch keine Programmpunkte im Gottesdienst-Ablauf."
    lines = ["Gottesdienst-Ablauf:"]
    for item in items:
        start = timestamp(item.get("start"), local_tz)
        clock = start.astimezone(local_tz).strftime("%H:%M · ") if start else ""
        title = item["title"] or item["type"]
        lines.append(f'{item["position"]}. {clock}{title}')
    return "\n".join(lines)


def assignment_calendar_events(rows: list[dict], agendas: dict, local_tz: tzinfo) -> list[dict]:
    """Build read-only calendar records, with a marked fallback for unknown end times."""
    result = []
    for row in rows:
        start = datetime.fromisoformat(row["start"])
        end = timestamp(row.get("end"), local_tz)
        description = assignment_description(row, agendas, local_tz)
        if end is None or end <= start:
            end = start + timedelta(hours=1)
            description = "\n\n".join(filter(None, (
                description, "Endzeit nicht verfügbar (1 Stunde als Platzhalter)."
            )))
        result.append({
            "start": start, "end": end,
            "summary": " — ".join(filter(None, (row["service"], row["event"]))),
            "description": description,
            "uid": f'churchtools-assignment-{row["request_id"]}',
        })
    return sorted(result, key=lambda event: (event["start"], event["uid"]))


def consolidated_calendar_events(calendar_rows: list[dict], assignments: list[dict],
                                 links: dict, agendas: dict, local_tz: tzinfo) -> list[dict]:
    """Merge only an unambiguous event/appointment occurrence linked by ChurchTools."""
    groups = {}
    for row in assignments:
        key = ("event", row["event_id"]) if row["event_id"] else ("request", row["request_id"])
        groups.setdefault(key, []).append(row)

    occurrences = {}
    for index, row in enumerate(calendar_rows):
        if row.get("_appointment_id") and isinstance(row["start"], datetime):
            occurrences.setdefault((row["_appointment_id"], row["start"]), []).append(index)
    candidates = {}
    for key, rows in groups.items():
        link = links.get(key[1]) if key[0] == "event" else None
        if link:
            occurrence = (link["appointment_id"], link["start"])
            if datetime.fromisoformat(rows[0]["start"]) == link["start"]:
                candidates.setdefault(occurrence, []).append(key)

    result = [{k: v for k, v in row.items() if not k.startswith("_")} for row in calendar_rows]
    merged = set()
    for occurrence, keys in candidates.items():
        matches = occurrences.get(occurrence, [])
        if len(keys) != 1 or len(matches) != 1:
            continue
        key = keys[0]
        rows = groups[key]
        record = result[matches[0]]
        roles = list(dict.fromkeys(row["service"] for row in rows))
        record["summary"] = f'{", ".join(roles)} — {record["summary"]}'
        description = assignment_description(rows[0], agendas, local_tz)
        record["description"] = "\n\n".join(filter(None, (record["description"], description)))
        merged.add(key)

    for key, rows in groups.items():
        if key in merged:
            continue
        records = assignment_calendar_events(rows[:1], agendas, local_tz)
        record = records[0]
        roles = list(dict.fromkeys(row["service"] for row in rows))
        record["summary"] = " — ".join(filter(None, (", ".join(roles), rows[0]["event"])))
        result.append(record)
    return sorted(result, key=lambda row: (boundary(row["start"], local_tz), row["uid"]))
