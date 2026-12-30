import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from postgrest import APIError
from supabase import Client, create_client

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

app = Flask(__name__)

supabase_url = os.environ.get("SUPABASE_URL")
supabase_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY")
if not supabase_url or not supabase_key:
    raise RuntimeError(
        "Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in the environment."
    )

supabase: Client = create_client(
    supabase_url,
    supabase_key,
)


@app.after_request
def enable_cors(response):
    """Allow browser clients from any origin to call the API."""
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


def database_error(error):
    if getattr(error, "code", None) in ("PGRST202", "PGRST204", "42703"):
        return jsonify({
            "error": "Supabase schema setup is incomplete. Run backend/migrations/20261230_atomic_event_registration.sql in the Supabase SQL Editor, then restart the Flask API."
        }), 503
    return jsonify({"error": "Database request failed", "details": str(error)}), 500


@app.get("/")
def index():
    return jsonify({
        "service": "CampusConnect API",
        "endpoints": [
            "GET /api/events",
            "GET /api/events/<id>",
            "POST /api/registrations",
            "GET /api/me/registrations?user_id=<id>",
            "GET /api/events/<id>/registrations",
        ],
    })


@app.get("/api/events")
def list_events():
    try:
        result = supabase.table("events").select("*").execute()
        # Registration count is derived from the existing registrations table.
        counts = registration_counts([event.get("id") for event in result.data])
        return jsonify([dict(event, applicant_count=counts.get(str(event.get("id")), 0)) for event in result.data]), 200
    except APIError as error:
        return database_error(error)


@app.get("/api/events/<event_id>")
def get_event(event_id):
    try:
        result = (
            supabase.table("events")
            .select("*")
            .eq("id", event_id)
            .limit(1)
            .execute()
        )
        if not result.data:
            return jsonify({"error": "Event not found"}), 404
        event = result.data[0]
        event["applicant_count"] = registration_counts([event_id]).get(str(event_id), 0)
        return jsonify(event), 200
    except APIError as error:
        return database_error(error)


@app.post("/api/registrations")
def create_registration():
    payload = request.get_json(silent=True) or {}
    event_id = payload.get("event_id")
    user_id = payload.get("user_id")
    if not event_id or not user_id:
        return jsonify({"error": "event_id and user_id are required"}), 400

    try:
        result = supabase.rpc("register_for_event", {"p_event_id": event_id, "p_user_id": user_id}).execute()
        return jsonify(result.data or {}), 201
    except APIError as error:
        if getattr(error, "code", None) == "23505":
            return jsonify({"error": "User is already registered for this event"}), 409
        message = str(error)
        if "Event is full" in message or "registration is closed" in message:
            return jsonify({"error": message}), 409
        if "Event not found" in message:
            return jsonify({"error": message}), 404
        return database_error(error)


def registration_counts(event_ids):
    """Get live counts in one request; the UI never relies on a stored counter."""
    ids = [event_id for event_id in event_ids if event_id is not None]
    if not ids:
        return {}
    rows = []
    offset = 0
    while True:
        page = (
            supabase.table("registrations")
            .select("event_id")
            .in_("event_id", ids)
            .range(offset, offset + 999)
            .execute()
            .data
        )
        rows.extend(page)
        if len(page) < 1000:
            break
        offset += 1000
    counts = {}
    for row in rows:
        key = str(row.get("event_id"))
        counts[key] = counts.get(key, 0) + 1
    return counts


@app.get("/api/users")
def list_users():
    role = request.args.get("role")
    try:
        query = supabase.table("users").select("id, email, role")
        if role in ("student", "organizer"):
            query = query.eq("role", "attendee" if role == "student" else role)
        return jsonify(query.execute().data), 200
    except APIError as error:
        return database_error(error)


@app.post("/api/events")
def create_event():
    payload = request.get_json(silent=True) or {}
    required = ("title", "description", "category", "event_date", "start_time", "end_time", "venue", "capacity", "organizer_id")
    if any(payload.get(key) in (None, "") for key in required):
        return jsonify({"error": "All event fields are required"}), 400
    try:
        payload["capacity"] = int(payload["capacity"])
        if payload["capacity"] < 1:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "capacity must be a positive whole number"}), 400
    try:
        created = supabase.table("events").insert({**payload, "status": "open"}).execute()
        return jsonify(created.data[0]), 201
    except APIError as error:
        return database_error(error)


@app.patch("/api/events/<event_id>")
def update_event(event_id):
    payload = request.get_json(silent=True) or {}
    allowed = {"title", "description", "category", "event_date", "start_time", "end_time", "venue", "capacity", "status", "organizer_id", "image_url"}
    changes = {key: value for key, value in payload.items() if key in allowed}
    if not changes:
        return jsonify({"error": "No event fields provided"}), 400
    if "capacity" in changes:
        try:
            changes["capacity"] = int(changes["capacity"])
            if changes["capacity"] < 1:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "capacity must be a positive whole number"}), 400
    if "status" in changes and changes["status"] not in ("open", "closed"):
        return jsonify({"error": "status must be open or closed"}), 400
    try:
        updated = supabase.table("events").update(changes).eq("id", event_id).execute()
        if not updated.data:
            return jsonify({"error": "Event not found"}), 404
        return jsonify(updated.data[0]), 200
    except APIError as error:
        return database_error(error)


@app.delete("/api/events/<event_id>")
def delete_event(event_id):
    try:
        deleted = supabase.rpc("delete_event_and_registrations", {"p_event_id": event_id}).execute()
        if not deleted.data:
            return jsonify({"error": "Event not found"}), 404
        return jsonify({"deleted": True}), 200
    except APIError as error:
        return database_error(error)


@app.delete("/api/registrations")
def delete_registration():
    payload = request.get_json(silent=True) or {}
    event_id, user_id = payload.get("event_id"), payload.get("user_id")
    if not event_id or not user_id:
        return jsonify({"error": "event_id and user_id are required"}), 400
    try:
        deleted = supabase.table("registrations").delete().eq("event_id", event_id).eq("user_id", user_id).execute()
        if not deleted.data:
            return jsonify({"error": "Registration not found"}), 404
        return jsonify({"deleted": True}), 200
    except APIError as error:
        return database_error(error)


@app.get("/api/me/registrations")
def current_user_registrations():
    # Without authentication, the caller identifies the user with this query parameter.
    user_id = request.args.get("user_id")
    if not user_id:
        return jsonify({"error": "user_id query parameter is required"}), 400

    try:
        result = (
            supabase.table("registrations")
            .select("*, events(*)")
            .eq("user_id", user_id)
            .execute()
        )
        return jsonify(result.data), 200
    except APIError as error:
        return database_error(error)


@app.get("/api/events/<event_id>/registrations")
def event_registrations(event_id):
    # Public by request; no organizer ownership check is performed.
    try:
        event = (
            supabase.table("events")
            .select("id")
            .eq("id", event_id)
            .limit(1)
            .execute()
        )
        if not event.data:
            return jsonify({"error": "Event not found"}), 404

        result = (
            supabase.table("registrations")
            .select("*, users(*)")
            .eq("event_id", event_id)
            .execute()
        )
        return jsonify(result.data), 200
    except APIError as error:
        return database_error(error)


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
