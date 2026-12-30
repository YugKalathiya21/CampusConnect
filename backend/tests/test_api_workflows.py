import os
import unittest
from copy import deepcopy

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "test-publishable-key")

from backend import app as backend
from postgrest import APIError


class Result:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self


class Query:
    def __init__(self, db, table):
        self.db, self.table_name = db, table
        self.filters, self.values, self.operation = [], None, "select"

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, key, value):
        self.filters.append((key, value))
        return self

    def in_(self, key, values):
        self.filters.append((key, set(values)))
        return self

    def limit(self, _value):
        return self

    def range(self, _start, _end):
        return self

    def insert(self, values):
        self.operation, self.values = "insert", values
        return self

    def update(self, values):
        self.operation, self.values = "update", values
        return self

    def delete(self):
        self.operation = "delete"
        return self

    def execute(self):
        rows = self.db.tables[self.table_name]
        matches = [row for row in rows if all(
            row.get(key) in value if isinstance(value, set) else str(row.get(key)) == str(value)
            for key, value in self.filters
        )]
        if self.operation == "insert":
            row = {"id": f"new-{len(rows)+1}", **self.values}
            rows.append(row)
            return Result([deepcopy(row)])
        if self.operation == "update":
            for row in matches:
                row.update(self.values)
            return Result(deepcopy(matches))
        if self.operation == "delete":
            self.db.tables[self.table_name] = [row for row in rows if row not in matches]
            return Result(deepcopy(matches))
        result = deepcopy(matches)
        if self.table_name == "registrations":
            for item in result:
                event = next((e for e in self.db.tables["events"] if str(e["id"]) == str(item["event_id"])), None)
                user = next((u for u in self.db.tables["users"] if str(u["id"]) == str(item["user_id"])), None)
                if "events(*)" in self.selection:
                    item["events"] = deepcopy(event)
                if "users(*)" in self.selection:
                    item["users"] = deepcopy(user)
        return Result(result)

    @property
    def selection(self):
        return getattr(self, "_selection", "")


class FakeDB:
    def __init__(self):
        self.tables = {
            "events": [{"id": "event-1", "title": "Design Sprint", "description": "Workshop", "category": "Design", "event_date": "2027-01-22", "start_time": "13:00", "end_time": "17:30", "venue": "Studio B", "capacity": 2, "status": "open", "organizer_id": "org-1"}],
            "users": [{"id": "student-1", "email": "s1@campus.edu", "role": "attendee"}, {"id": "org-1", "email": "org@campus.edu", "role": "organizer"}],
            "registrations": [],
        }

    def table(self, name):
        query = Query(self, name)
        original_select = query.select
        def select(selection="*", **kwargs):
            query._selection = selection
            return original_select(selection, **kwargs)
        query.select = select
        return query

    def rpc(self, name, args):
        if name == "delete_event_and_registrations":
            event_id = args["p_event_id"]
            existing = [e for e in self.tables["events"] if str(e["id"]) == str(event_id)]
            if not existing:
                return Result(False)
            self.tables["registrations"] = [r for r in self.tables["registrations"] if str(r["event_id"]) != str(event_id)]
            self.tables["events"] = [e for e in self.tables["events"] if str(e["id"]) != str(event_id)]
            return Result(True)
        event = next(e for e in self.tables["events"] if str(e["id"]) == str(args["p_event_id"]))
        regs = self.tables["registrations"]
        if event.get("status") == "closed":
            raise APIError({"message": "Event registration is closed", "code": "P0001"})
        if any(str(r["event_id"]) == str(args["p_event_id"]) and str(r["user_id"]) == str(args["p_user_id"]) for r in regs):
            raise APIError({"message": "User is already registered for this event", "code": "23505"})
        if event.get("capacity") is not None and sum(str(r["event_id"]) == str(args["p_event_id"]) for r in regs) >= event["capacity"]:
            raise APIError({"message": "Event is full", "code": "P0001"})
        regs.append({"id": f"reg-{len(regs)+1}", "event_id": args["p_event_id"], "user_id": args["p_user_id"]})
        return Result(deepcopy(regs[-1]))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.previous = backend.supabase
        backend.supabase = FakeDB()
        self.client = backend.app.test_client()

    def tearDown(self):
        backend.supabase = self.previous

    def test_student_browse_register_view_and_deregister(self):
        self.assertEqual(self.client.get("/api/events").status_code, 200)
        created = self.client.post("/api/registrations", json={"event_id": "event-1", "user_id": "student-1"})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(len(self.client.get("/api/me/registrations?user_id=student-1").json), 1)
        removed = self.client.delete("/api/registrations", json={"event_id": "event-1", "user_id": "student-1"})
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(len(self.client.get("/api/me/registrations?user_id=student-1").json), 0)

    def test_organizer_event_lifecycle_and_attendee_list(self):
        created = self.client.post("/api/events", json={"title": "New Event", "description": "Talk", "category": "Technology", "event_date": "2027-02-20", "start_time": "10:00", "end_time": "12:00", "venue": "Hall A", "capacity": 25, "organizer_id": "org-1"})
        self.assertEqual(created.status_code, 201)
        event_id = created.json["id"]
        self.assertEqual(self.client.patch(f"/api/events/{event_id}", json={"status": "closed", "capacity": 30}).status_code, 200)
        self.assertEqual(self.client.post("/api/registrations", json={"event_id": "event-1", "user_id": "student-1"}).status_code, 201)
        attendees = self.client.get("/api/events/event-1/registrations")
        self.assertEqual(attendees.status_code, 200)
        self.assertEqual(attendees.json[0]["users"]["email"], "s1@campus.edu")
        self.assertEqual(self.client.delete(f"/api/events/{event_id}").status_code, 200)

    def test_role_user_selector(self):
        self.assertEqual(self.client.get("/api/users?role=student").json[0]["role"], "attendee")
        self.assertEqual(self.client.get("/api/users?role=organizer").json[0]["role"], "organizer")

    def test_duplicate_full_and_closed_registrations_are_rejected(self):
        self.client.post("/api/registrations", json={"event_id": "event-1", "user_id": "student-1"})
        duplicate = self.client.post("/api/registrations", json={"event_id": "event-1", "user_id": "student-1"})
        self.assertEqual(duplicate.status_code, 409)
        self.client.post("/api/registrations", json={"event_id": "event-1", "user_id": "student-2"})
        full = self.client.post("/api/registrations", json={"event_id": "event-1", "user_id": "student-3"})
        self.assertEqual(full.status_code, 409)
        backend.supabase.tables["events"][0]["capacity"] = 10
        backend.supabase.tables["events"][0]["status"] = "closed"
        closed = self.client.post("/api/registrations", json={"event_id": "event-1", "user_id": "student-3"})
        self.assertEqual(closed.status_code, 409)

    def test_missing_database_migration_returns_actionable_error(self):
        with backend.app.app_context():
            response, status = backend.database_error(APIError({"code": "PGRST202", "message": "function not found"}))
        self.assertEqual(status, 503)
        self.assertIn("20261230_atomic_event_registration.sql", response.json["error"])

    def test_cors_preflight_allows_frontend_methods_and_json(self):
        response = self.client.options("/api/registrations", headers={
            "Origin": "https://campusconnect.vercel.app",
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "content-type",
        })
        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("DELETE", response.headers.get("Access-Control-Allow-Methods", ""))
        self.assertIn("Content-Type", response.headers.get("Access-Control-Allow-Headers", ""))


if __name__ == "__main__":
    unittest.main()
