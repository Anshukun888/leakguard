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

## Send reminders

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

## Run the tests

```powershell
python manage.py test
python manage.py check
```

## Services and cancel guides

`python manage.py seed_services` loads 28 services and 6 cancel guides from `guides/data/`. You can run it again after editing `services.json`. It keeps hidden services, the sort order and existing cancel guides as they are in the admin.

The six cancel guides are placeholders. Check the steps on each official site, correct them in `/admin/`, and fill in "Last verified" before the demo.

To add a logo, see `static/logos/README.md`.

## Settings in .env

| Name | Meaning |
|---|---|
| `SECRET_KEY` | Signs login sessions. Keep it private. |
| `DEBUG` | `True` shows detailed errors while developing. `False` shows the custom error pages. |
| `SITE_URL` | Start of the links in emails. Default `http://localhost:8000`. |
| `EMAIL_HOST_USER` | Gmail address that sends the email. |
| `EMAIL_HOST_PASSWORD` | Gmail app password. |

With `DEBUG=False`, run `python manage.py collectstatic --noinput` first, and again after any change in `static/`. Otherwise pages load without styling.

`.env` and `db.sqlite3` are in `.gitignore`. Do not commit them.

## Where things are

| Folder | Contents |
|---|---|
| `leakguard/` | Settings and main URLs |
| `accounts/` | User model, sign up, login, profile, account deletion |
| `core/` | Start page, money format, privacy note, style guide, test email command |
| `guides/` | Services, cancel guides and the service picker |
| `subscriptions/` | Trials and regular subscriptions. `dashboard.py` collects the dashboard data, `quick_add.py` reads a typed line, `lifecycle.py` handles passed dates, keep and snooze, `ics.py` makes the calendar file |
| `reminders/` | Reminder settings, scheduling (`services.py`), sending (`sending.py`) and the `send_reminders` command |
| `adminpanel/` | The `/manage/` pages and the audit log (`audit.py` writes it) |
| `feedback/` | Feedback form and CSV export |
| `templates/` | HTML pages and emails |
| `static/` | CSS, fonts and Bootstrap, all stored locally |
