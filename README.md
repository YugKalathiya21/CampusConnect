# CampusConnect API

A Flask API backed by Supabase. The API currently exposes public event browsing and event registration endpoints.

## Run locally

Requires Python 3.14.10 or another supported Python 3 release.

1. Create and activate a virtual environment.
2. Install dependencies with `pip install -r requirements.txt`.
3. Copy `backend/.env.example` to `backend/.env` and set the Supabase project URL and publishable key.
4. Start the app with `python -m backend.app`.

The API listens on port 5000 by default. Set `PORT` to use a different port. Set `FLASK_DEBUG=1` to enable Flask's development debugger locally; leave it unset in production.

## Configuration

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | Supabase project URL |
| `SUPABASE_PUBLISHABLE_KEY` | Supabase publishable (public/anonymous) key |
| `PORT` | Optional local listening port |
| `FLASK_DEBUG` | Set to `1` for local Flask debug mode only |

Do not commit `.env` files or secret values. Render asks for the two Supabase values when creating the Blueprint.

## API routes

| Method | Route | Notes |
| --- | --- | --- |
| `GET` | `/api/events` | Returns all event rows. |
| `GET` | `/api/events/<id>` | Returns one event or `404`. |
| `POST` | `/api/registrations` | JSON body requires `event_id` and `user_id`; returns `201`, or `409` for a duplicate/full event. |
| `GET` | `/api/me/registrations?user_id=<id>` | Returns registrations and related event data for the supplied user ID. |
| `GET` | `/api/events/<id>/registrations` | Returns registrations with attendee user details. |

The API has no authentication or authorization checks, and CORS permits requests from any origin. The `user_id` supplied by a client is not verified as belonging to that client. Configure Supabase's database grants and Row Level Security policies to permit the public operations this API needs; the Supabase key alone does not bypass database policies.

## Deploy to Render

The root `render.yaml` defines a Python web service. Push the repository to GitHub, then create a Render Blueprint from that repository. Render installs `requirements.txt`, starts `backend.app:app` with Gunicorn, and prompts for `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`.

The free Render plan may spin down when idle, so the first request after inactivity can take longer. Confirm that the configured Supabase project and its policies allow the API's reads and registration inserts.
