# CampusConnect

CampusConnect contains the existing Flask/Supabase API and a React frontend in `frontend/`. The frontend follows the supplied Stitch screens and uses the supplied event images.

## Run locally

1. Install and configure the backend as described in `backend/.env.example` (`SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`).
2. In the Supabase SQL Editor, run [`backend/migrations/20261230_atomic_event_registration.sql`](backend/migrations/20261230_atomic_event_registration.sql). This adds row-locked registration and event deletion functions. Registration checks serialize per event; event deletion removes its registrations in the same transaction.
3. Start Flask from the repository root with `python -m backend.app` (port 5000 by default).
4. In another terminal, run `cd frontend`, `npm install`, and `npm run dev`.
5. Open the Vite URL (usually `http://localhost:5173`). Use the role and user selectors in the top bar to switch between existing users.

Set `frontend/.env` to `VITE_API_URL=http://localhost:5000` if Flask is hosted at a different URL. The frontend polls for updates every 12 seconds and refreshes when the page regains focus.

## API and data

The API reads and writes the existing `events`, `registrations`, and `users` tables. Your current `users.role` uses `attendee` for the frontend's Student role. The migration adds the event detail columns (`description`, `category`, `event_date`, `start_time`, `end_time`, `venue`, and optional `image_url`) needed by the supplied design; existing title, capacity, status, and organizer fields remain in use. Registration counts are derived from `registrations`, not a duplicated counter. The SQL function locks the event row while it checks `status`, duplicate registrations, and capacity, then inserts into the existing registrations table.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/events`, `/api/events/<id>` | Browse events and live applicant counts |
| GET | `/api/users?role=student\|organizer` | Populate the role's existing user selector |
| POST | `/api/events` | Create event |
| PATCH / DELETE | `/api/events/<id>` | Edit, close/reopen, or delete event |
| POST / DELETE | `/api/registrations` | Register or deregister a user |
| GET | `/api/me/registrations?user_id=<id>` | List a student's registrations |
| GET | `/api/events/<id>/registrations` | List attendee records and linked user details |

The application does not add authentication. The migration grants the anonymous Supabase role the public event and registration operations needed by this API. That means anyone who can reach the API can create, edit, or delete events and register/deregister users; this follows the requested no-auth setup. The registration functions use UUID event and user IDs and require the existing `events` table to have `id`, `capacity`, and `status` columns and the `registrations` table to have `event_id` and `user_id` columns.

## Build

Run `npm run build` from `frontend/` to produce the Vite production bundle in `frontend/dist/`.

## Deploy the frontend to Vercel

Import this GitHub repository into Vercel and set **Root Directory** to `frontend`. The checked-in `frontend/vercel.json` sets `npm ci`, `npm run build`, `dist`, and the SPA fallback. Use Node.js `24.x` (also pinned in `frontend/package.json`).

Set this Vercel environment variable for **Production**, **Preview**, and **Development**:

| Name | Value |
| --- | --- |
| `VITE_API_URL` | `https://campusconnect-oau8.onrender.com` |

`VITE_API_URL` is the backend origin and must not end with `/api`; the frontend adds its API routes. The Render service responds over HTTPS and allows cross-origin requests. The API currently has no authentication, so its public CORS policy is intentional.

After importing, deploy once with the environment variable set. Vite embeds `VITE_API_URL` at build time, so redeploy after changing it. Keep `frontend/vercel.env.example` as the reference for the Vercel setting; no secret belongs in that file.
