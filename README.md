# LeakGuard

LeakGuard emails you before a free trial ends, so you are not charged by surprise. It never connects to a bank account.

It is a Django app that runs on one laptop with SQLite and sends email through Gmail. The full specification is in `LEAKGUARD_SPEC.md` and the design rules are in `DESIGN.md`.

## Set up (Windows PowerShell)

You need Python 3.12 or newer. Run these in the project folder:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process RemoteSigned` and try again.

Make a secret key and paste it after `SECRET_KEY=` in `.env`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Create the database and a staff account, then start the app:

```powershell
python manage.py migrate
python manage.py seed_services
python manage.py createsuperuser
python manage.py runserver
```

Open http://localhost:8000. Staff can also open `/manage/`, `/admin/` and `/styleguide/`.

## Set up Gmail

1. Turn on 2-Step Verification for the Gmail account that will send the reminders.
2. Create an app password at https://myaccount.google.com/apppasswords.
3. In `.env`, set `EMAIL_HOST_USER` to the Gmail address and `EMAIL_HOST_PASSWORD` to the app password.
4. Send a test:

```powershell
python manage.py send_test_email --to someone@gmail.com
```

## Set up "Continue with Google" (optional)

Without this, people log in with an email and password and the Google button is hidden.

1. Open https://console.cloud.google.com/auth/clients and create or select a project. Fill in the app name and your email if Google asks, and choose "External" users.
2. Create a client of type "Web application".
3. Under "Authorized redirect URIs", add `http://localhost:8000/accounts/google/callback/` exactly like this, with the last slash.
4. Copy the client ID and the client secret into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`. Google shows the secret only once.
5. Restart `runserver`.

Open the site at `localhost`, not `127.0.0.1`, or add that address to the list in step 3 too. If Google says `redirect_uri_mismatch`, the address in step 3 is not exactly the same.

If the email already has a LeakGuard account, the person enters its password once to connect Google. Sign up does not check who owns an email, so this keeps strangers out.

## Start everything

Double-click `start.bat`. It opens the website and the email worker in two windows, then opens the browser. The reminders before a trial ends only go out while the worker window is open.

## Send reminders

Every person gets the emails for their own trials, at the email they log in with or the one in their Settings:

| When | Email |
|---|---|
| As soon as a trial is added, even if the worker is closed | "Trial added", with the dates of the next emails |
| 3 days before, 1 day before and on the final day, at 8:00 AM | Reminder with the price and the cancel guide |
| 3 days before a regular subscription renews | Renewal reminder |

Reminders are sent by a second program. Keep it running in its own terminal, next to `runserver`:

```powershell
python manage.py send_reminders
```

It checks every 30 seconds and prints one line for each email it sends, so a quiet terminal is normal. Press Ctrl+C to stop it. Restart it after changing `.env`. To check one time only, add `--once`.

If an email fails, it is tried again after 20 and 60 seconds and then marked as failed. Reminders that come due while the worker is stopped go out when it starts again, unless the trial has already ended. Results are in `/admin/` under Reminders and Email logs.

The worker also moves the renewal date of regular subscriptions on after each charge, so the next reminder is planned without a visit to the site.

## Manage the site (staff)

`/manage/` shows totals, whether the worker is running, the next and failed reminders, the email log and the users. Staff can retry a failed reminder, send due reminders now, and suspend, reactivate or delete a user. A suspended user is logged out at once and gets no reminders.

- "Send due reminders now" works without the worker, and does not change the worker status on the page.
- Staff accounts can only be changed in `/admin/`.
- Use an account made with `createsuperuser`. `/admin/`, where services and cancel guides are edited, is closed to staff without that permission.
- Every change is written to the audit log in `/admin/`, which nobody can edit there. Users appear in it by number, for example "User 12".
- Staff see totals and never a list of one person's subscriptions. Names that users typed themselves are shown only when at least 2 people typed the same one.

Users send feedback from the link in the footer. Staff download it as a CSV file from `/manage/`.

## Demo day

Fill in the four `DEMO_` lines in `.env` once. `DEMO_USER_EMAIL` receives both demo emails, so use an inbox you can show. `leakguard.notify+demo@gmail.com` style addresses work well: Gmail ignores the part after the plus sign, so the emails arrive in the project's own inbox and nobody's personal account is used. `reset_demo` deletes all trials, reminders and email logs of the two demo accounts. It does not touch other accounts.

**The day before**

1. Do a full rehearsal with the steps below. Check that both emails land in the inbox and not in spam. If one is in spam, mark it "Not spam".
2. Check the cancel guides in `/manage/` against the real sites.
3. Stop both programs and back up the database: `Copy-Item db.sqlite3 db-backup.sqlite3`. To restore it, stop both programs, delete any `db.sqlite3-wal` and `db.sqlite3-shm`, and copy it back.

**About 10 minutes before**

1. Set `DEBUG=False` in `.env`, so visitors never see a technical error page. Then run:

```powershell
python manage.py collectstatic --noinput
python manage.py reset_demo --demo-time "2026-03-10 11:00"
```

2. Terminal 1: `python manage.py runserver`
3. Terminal 2: `python manage.py send_reminders`
4. Open `/manage/` as the demo admin. It must say "Running".

The demo time is in Kathmandu time. The command prints when the emails go out:

| When | What happens |
|---|---|
| Demo time + 2 minutes | "Your Netflix trial ends in 3 days" |
| Demo time + 4 minutes | "Your Canva Pro trial ends today" |

The worker checks every 30 seconds, so an email can leave up to 30 seconds later. Changing the reminder settings or editing these two trials before the emails go out can move their times. Run `reset_demo` again if that happens.

**If something goes wrong**

| Problem | Fix |
|---|---|
| No email arrives | Look at `/manage/`. "Stopped" means Terminal 2 is not running. Then look in spam. |
| "Gmail rejected the login" | Make a new app password, put it in `.env` and restart both terminals. |
| Failed reminders after a Wi-Fi problem | Press "Retry" in `/manage/`, then "Send due reminders now". |
| Pages have no styling | Run `collectstatic` again and restart Terminal 1. |
| "That port is already in use" | Close the old `runserver` window, or run `python manage.py runserver 8001` and open that port. |
| Demo starts late | Run `reset_demo` again with the new time. The terminals can stay open. |

## Run the tests

```powershell
python manage.py test
python manage.py check
```

## Services and cancel guides

`python manage.py seed_services` loads 28 services and 6 cancel guides from `guides/data/`. You can run it again after editing `services.json`. It keeps hidden services, the sort order and existing cancel guides as they are in the admin.

The steps for Netflix, Spotify, ChatGPT Plus and YouTube Premium were compared with the official help pages on 13 December 2026. The Canva Pro and Adobe guides still need a check: follow the steps on the site, correct them in `/admin/`, and fill in "Last verified".

To add a logo, see `static/logos/README.md`.

## Settings in .env

| Name | Meaning |
|---|---|
| `SECRET_KEY` | Signs login sessions. Keep it private. |
| `DEBUG` | `True` shows detailed errors while developing. `False` shows the custom error pages. |
| `SITE_URL` | Start of the links in emails. Default `http://localhost:8000`. |
| `EMAIL_HOST_USER` | Gmail address that sends the email. |
| `EMAIL_HOST_PASSWORD` | Gmail app password. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Turn on "Continue with Google". Empty hides the button. |
| `DEMO_ADMIN_EMAIL`, `DEMO_ADMIN_PASSWORD` | Staff account for the demo. |
| `DEMO_USER_EMAIL`, `DEMO_USER_PASSWORD` | Normal account for the demo. Both demo emails go to this address. |

With `DEBUG=False`, run `python manage.py collectstatic --noinput` first, and again after any change in `static/`. Otherwise pages load without styling.

`.env` and `db.sqlite3` are in `.gitignore`. Do not commit them.

## Where things are

| Folder | Contents |
|---|---|
| `leakguard/` | Settings and main URLs |
| `accounts/` | User model, sign up, login, profile, account deletion. `google.py` talks to Google for "Continue with Google" |
| `core/` | Landing page, money format, privacy note, style guide, test email command, demo data (`demo.py`) |
| `guides/` | Services, cancel guides and the service picker |
| `subscriptions/` | Trials and regular subscriptions. `dashboard.py` collects the dashboard data, `quick_add.py` reads a typed line, `lifecycle.py` handles passed dates, keep and snooze, `ics.py` makes the calendar file |
| `reminders/` | Reminder settings, scheduling (`services.py`), sending (`sending.py`) and the `send_reminders` command |
| `adminpanel/` | The `/manage/` pages and the audit log (`audit.py` writes it) |
| `feedback/` | Feedback form and CSV export |
| `templates/` | HTML pages and emails |
| `static/` | CSS, fonts and Bootstrap, all stored locally |
