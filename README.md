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

Open http://localhost:8000. Staff can also open `/admin/` and `/styleguide/`.

## Set up Gmail

1. Turn on 2-Step Verification for the Gmail account that will send the reminders.
2. Create an app password at https://myaccount.google.com/apppasswords.
3. In `.env`, set `EMAIL_HOST_USER` to the Gmail address and `EMAIL_HOST_PASSWORD` to the app password.
4. Send a test:

```powershell
python manage.py send_test_email --to someone@gmail.com
```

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
| `subscriptions/` | Trials and regular subscriptions: add, edit, delete, mark as cancelled, kept or not using |
| `reminders/`, `adminpanel/`, `feedback/` | Empty until their build phase |
| `templates/` | HTML pages and emails |
| `static/` | CSS, fonts and Bootstrap, all stored locally |
