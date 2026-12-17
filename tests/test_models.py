"""Synthetic fixture tests for the documented ChurchTools response shapes."""

import importlib.util
import pathlib
import sys
import unittest
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

# Pure logic is tested without importing Home Assistant's integration runtime.
path = pathlib.Path(__file__).parents[1] / "custom_components/churchtools/models.py"
spec = importlib.util.spec_from_file_location("ct_models", path)
models = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = models
spec.loader.exec_module(models)

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


def request(id_, start="2026-12-20T09:00:00Z", **overrides):
    data = {
        "id": id_, "personId": 12, "person": {"title": "Synthetic Person"},
        "serviceId": 3, "serviceName": "Technik", "isValid": True,
        "isAccepted": True, "event": {"id": 123, "name": "Gottesdienst", "startDate": start},
    }
    data.update(overrides)
    return data


class TestServiceRequests(unittest.TestCase):
    def test_partition_and_privacy(self):
        rows = [request(2, isAccepted=False), request(1), request(3, isValid=False),
                request(4, personId=99), request(5, start="2026-12-01T10:00:00Z"),
                request(6, isAccepted=None), request(1), request(7, isDeclined=True)]
        confirmed, pending = models.service_requests(rows, 12, NOW, TZ)
        self.assertEqual([x["request_id"] for x in confirmed], [1])
        self.assertEqual([x["request_id"] for x in pending], [2])
        self.assertEqual(pending[0]["status"], "pending")
        self.assertNotIn("person", confirmed[0])

    def test_legacy_agreed(self):
        row = request(1)
        del row["isAccepted"]
        row["agreed"] = False
        self.assertEqual(len(models.service_requests([row], 12, NOW, TZ)[1]), 1)

    def test_empty_and_malformed(self):
        self.assertEqual(models.service_requests([], 12, NOW, TZ), ([], []))
        self.assertEqual(models.service_requests([{}, request(8, start="bad")], 12, NOW, TZ), ([], []))

    def test_sort_by_start(self):
        rows = [request(1, start="2026-12-27T09:00:00Z"), request(2)]
        confirmed, _ = models.service_requests(rows, 12, NOW, TZ)
        self.assertEqual([x["request_id"] for x in confirmed], [2, 1])


class TestAgenda(unittest.TestCase):
    def test_select_future_not_canceled(self):
        rows = [
            {"id": 1, "name": "Gottesdienst", "startDate": "2026-12-19T10:00:00Z", "isCanceled": True},
            {"id": 2, "name": "Gottesdienst", "startDate": "2026-12-01T10:00:00Z"},
            {"id": 3, "name": "GOTTESDIENST", "startDate": "2026-12-20T10:00:00Z"},
            {"id": 4, "name": "Probe", "startDate": "2026-12-18T10:00:00Z"},
        ]
        self.assertEqual(models.next_event(rows, "gottesdienst", NOW, TZ)["event_id"], 3)
        self.assertIsNone(models.next_event(rows, "Andacht", NOW, TZ))

    def test_items_include_song_title_and_seconds(self):
        data = {"items": [
            {"type": "header", "title": "Lobpreis", "duration": 0},
            {"type": "text", "title": "Begrüßung", "duration": 180, "start": "2026-12-20T09:00:00Z"},
            {"type": "song", "title": "", "song": {"title": "Beispiellied"},
             "duration": 240, "startTimes": {"123": "2026-12-20T09:03:00Z"},
             "start": "2026-12-21T09:03:00Z"},
        ]}
        items = models.agenda_items(data, 123, TZ)
        self.assertEqual([i["position"] for i in items], [1, 2, 3])
        self.assertEqual(items[2]["title"], "Beispiellied")
        self.assertEqual(items[2]["duration_minutes"], 4)
        self.assertEqual(items[2]["start"], "2026-12-20T09:03:00+00:00")
        self.assertIsNone(items[0]["start"])

    def test_missing_agenda_and_empty(self):
        with self.assertRaises(ValueError):
            models.agenda_items({}, 1, TZ)
        self.assertEqual(models.agenda_items({"items": []}, 1, TZ), [])


class TestCalendar(unittest.TestCase):
    def test_recurring_uses_calculated_dates(self):
        row = {"appointment": {"base": {"id": 8, "title": "Probe",
                                       "startDate": "2026-01-01T18:00:00Z",
                                       "endDate": "2026-01-01T19:00:00Z"},
                               "calculated": {"startDate": "2026-12-20T18:00:00Z",
                                              "endDate": "2026-12-20T19:00:00Z", "iCalUid": "synthetic"}}}
        event = models.appointment(row, TZ)
        self.assertEqual(event["start"].day, 20)
        self.assertEqual(event["start"].month, 12)
        self.assertEqual(event["summary"], "Probe")
        self.assertEqual(event["uid"], "synthetic")
        self.assertEqual(len(models.appointments([row, row], TZ)), 1)

    def test_all_day(self):
        row = {"base": {"caption": "Feiertag", "allDay": True},
               "calculated": {"startDate": "2026-12-25", "endDate": "2026-12-25"}}
        event = models.appointment(row, TZ)
        self.assertEqual(event["start"], date(2026, 12, 25))
        self.assertEqual(event["end"], date(2026, 12, 26))

    def test_malformed(self):
        self.assertIsNone(models.appointment({}, TZ))
        self.assertIsNone(models.timestamp("invalid", TZ))

    def test_merge_uses_appointment_id_and_occurrence_not_title(self):
        def occurrence(day, appointment_id=8):
            return models.appointment({
                "base": {"id": appointment_id, "title": "Gottesdienst", "description": "Original"},
                "calculated": {"startDate": f"2026-12-{day}T09:00:00Z",
                               "endDate": f"2026-12-{day}T10:00:00Z", "iCalUid": day},
            }, TZ)
        rows = [occurrence("20"), occurrence("27"), occurrence("20", 9)]
        confirmed, _ = models.service_requests(
            [request(1, serviceName="Video"), request(2, serviceName="Ton")], 12, NOW, TZ
        )
        links = {123: {"appointment_id": 8, "start": confirmed[0]["start"]}}
        links[123]["start"] = datetime.fromisoformat(links[123]["start"])
        agenda = {1: [{"position": 1, "title": "Begrüßung", "type": "text", "start": None}]}
        result = models.consolidated_calendar_events(rows, confirmed, links, agenda, TZ)
        self.assertEqual(len(result), 3)
        merged = next(item for item in result if item["uid"] == "20" and "Video" in item["summary"])
        self.assertEqual(merged["summary"], "Video, Ton — Gottesdienst")
        self.assertIn("Original", merged["description"])
        self.assertIn("Begrüßung", merged["description"])
        self.assertNotIn("_appointment_id", merged)
        self.assertEqual(sum("Video" in item["summary"] for item in result), 1)

    def test_ambiguous_or_missing_link_preserves_both(self):
        row = models.appointment({
            "base": {"id": 8, "title": "Gottesdienst"},
            "calculated": {"startDate": "2026-12-20T09:00:00Z",
                           "endDate": "2026-12-20T10:00:00Z", "iCalUid": "1"},
        }, TZ)
        confirmed, _ = models.service_requests([request(1)], 12, NOW, TZ)
        link = {123: {"appointment_id": 8, "start": row["start"]}}
        self.assertEqual(len(models.consolidated_calendar_events([row], confirmed, {}, {}, TZ)), 2)
        self.assertEqual(len(models.consolidated_calendar_events([row, row], confirmed, link, {}, TZ)), 3)


if __name__ == "__main__":
    unittest.main()
