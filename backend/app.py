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
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


def database_error(error):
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
        return jsonify(result.data), 200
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
        return jsonify(result.data[0]), 200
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
        event_result = (
            supabase.table("events")
            .select("id, capacity")
            .eq("id", event_id)
            .limit(1)
            .execute()
        )
        if not event_result.data:
            return jsonify({"error": "Event not found"}), 404
        event = event_result.data[0]

        existing = (
            supabase.table("registrations")
            .select("id")
            .eq("event_id", event_id)
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )
        if existing.data:
            return jsonify({"error": "User is already registered for this event"}), 409

        if event.get("capacity") is not None:
            registrations = (
                supabase.table("registrations")
                .select("id", count="exact")
                .eq("event_id", event_id)
                .execute()
            )
            if registrations.count is not None and registrations.count >= event["capacity"]:
                return jsonify({"error": "Event is full"}), 409

        created = (
            supabase.table("registrations")
            .insert({"event_id": event_id, "user_id": user_id})
            .execute()
        )
        return jsonify(created.data[0] if created.data else {}), 201
    except APIError as error:
        if getattr(error, "code", None) == "23505":
            return jsonify({"error": "User is already registered for this event"}), 409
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
            .select("*, users(id, email, role)")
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
