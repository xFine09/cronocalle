# CronoCalle

Web app to manage timekeeper availability and auto-assign lanes by proximity for swimming competitions.

Timekeepers enter their availability through a personal link. The app proposes a lane assignment (one timekeeper per lane), prioritizing those who live closest to the venue. Administrators can edit or lock any assignment, publish the final schedule, and export it as a message ready to share on WhatsApp.

## Why

Collecting availability over WhatsApp and arranging it by hand in a spreadsheet is slow and error-prone. CronoCalle replaces that workflow with a single place where timekeepers reply, and the organizer reviews a ready-made proposal instead of building it from scratch.

## Features

- **Personal availability links:** each timekeeper gets a private link (no password) to mark which shifts they can cover, update their municipality, and see their assignment once it is published.
- **Proximity-based assignment:** distance is computed between the timekeeper's municipality and the venue (Haversine formula). Timekeepers available for every shift of a competition are prioritized to reduce travel.
- **Full admin control:** administrators can edit timekeepers, venues, competitions, availability and assignments. Assignments can be locked so a new proposal never overwrites them.
- **Venues and lanes:** each venue is saved with its number of lanes. One timekeeper covers one lane per shift.
- **Shifts:** each competition has one or two shifts.
- **Publish and export:** assignments stay hidden from timekeepers until published. Export as plain text for WhatsApp or as CSV.

## How assignment works

1. Locked assignments are kept untouched.
2. For each shift, free lanes are filled with available timekeepers, ordered by distance to the venue.
3. Timekeepers available for all shifts of the competition are ranked first.
4. A timekeeper is never placed in two lanes of the same shift.
5. If there are not enough available timekeepers, the remaining lanes are left empty and the admin is told how many are missing.

The result is always a proposal: the administrator has the final say.

## Tech stack

- Python 3 and [Flask](https://flask.palletsprojects.com/)
- SQLite
- Jinja templates, responsive layout for mobile

## Data model

```
municipalities(id, name, lat, lon)
timekeepers(id, name, phone, municipality_id, active, token)
venues(id, name, lat, lon, lanes)
competitions(id, name, venue_id, date, published)
shifts(id, competition_id, name, position)
availability(timekeeper_id, shift_id, available)
assignments(shift_id, lane, timekeeper_id, locked)
```

## Getting started

```bash
git clone https://github.com/xFine09/cronocalle.git
cd cronocalle
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Configure the environment variables (never commit them):

| Variable         | Description                         |
| ---------------- | ----------------------------------- |
| `SECRET_KEY`     | Secret used to sign sessions        |
| `ADMIN_PASSWORD` | Password for the administrator login |

Initialize the database and run the app following the instructions of the project entry point, then open `http://127.0.0.1:5000`.

## Security notes

- Keep `SECRET_KEY` and `ADMIN_PASSWORD` out of the repository.
- The SQLite database contains personal data (names, phone numbers, municipalities) and must not be committed.
- Timekeeper links act as credentials: share each one only with its owner and regenerate it if it leaks.

## Roadmap

- [ ] Master data: municipalities, venues, timekeepers
- [ ] Competitions and shifts
- [ ] Availability via personal links
- [ ] Assignment algorithm with tests
- [ ] Manual editing, locking, publishing and export
- [ ] Hardening, backups and deployment

## License

To be defined.
