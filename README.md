# LeakGuard

LeakGuard reminds you before a free trial ends, so you are not charged by surprise. It never connects to a bank account.

- Reminders 3 days before, 1 day before and on the final day, by email and as an alert on your phone or computer
- Quick add: type `Spotify, ends Friday, $11.99` and check it before it is saved
- 28 services with logos, and step by step cancel guides
- A calendar, a dashboard with the next 30 days, and what you saved by cancelling
- Installs like an app on Android, iPhone, Windows and Mac
- Admin pages with totals, reminder health and an audit log. Staff never see what one person subscribes to

It is a Django app with SQLite. It sends email through Gmail and runs on one laptop or on a free PythonAnywhere account.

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

Open http://localhost:8000. Staff accounts start at `/manage/` and can also open `/admin/` and `/styleguide/`.

## Set up Gmail

1. Turn on 2-Step Verification for the Gmail account that will send the reminders.
2. Create an app password at https://myaccount.google.com/apppasswords.
3. In `.env`, set `EMAIL_HOST_USER` to the Gmail address and `EMAIL_HOST_PASSWORD` to the app password.
4. Send a test:

```powershell
python manage.py send_test_email --to someone@gmail.com
```

Without a Gmail login and with `DEBUG=True`, the link that confirms a new account is printed in the terminal.

## Set up phone alerts (optional)

```powershell
python manage.py generate_vapid_keys
```

Copy the three lines it prints into `.env` and restart both programs. Then log in as a normal user, open Settings and press "Turn on phone alerts". It works on `http://localhost:8000` in Chrome, Edge and Firefox. A phone needs the live site, because browsers allow alerts only over HTTPS. Without these keys, everything still works by email.

## Set up "Continue with Google" (optional)

Without this, people log in with an email and password and the Google button is hidden.

1. Open https://console.cloud.google.com/auth/clients and create or select a project. Fill in the app name and your email if Google asks, and choose "External" users.
2. Create a client of type "Web application".
3. Under "Authorized redirect URIs", add `http://localhost:8000/accounts/google/callback/` exactly like this, with the last slash.
4. Copy the client ID and the client secret into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`. Google shows the secret only once.
5. Restart `runserver`.

Open the site at `localhost`, not `127.0.0.1`, or add that address to the list in step 3 too. If Google says `redirect_uri_mismatch`, the address in step 3 is not exactly the same.

If the email already has a LeakGuard account, the person enters its password once to connect Google. If nobody ever confirmed that account, the person from Google gets it and the old password stops working.

## Login safety

- A new account opens when the person presses the link in the welcome email. It works for 3 days, and "Resend link" sends a new one. Accounts that staff add can skip this.
- After 5 wrong passwords for one email, that connection must wait up to 15 minutes. The page says how long. One connection can have 30 failed logins in 15 minutes over all accounts. `/admin/` has the same limit.
- "Forgot your password?" on the log in page emails a link that works once, for 3 days. One address can get 3 emails an hour, and one connection can ask 10 times an hour. Choosing a new password also ends the wait.
- To end a wait by hand: `python manage.py shell -c "from accounts.models import Attempt; Attempt.objects.all().delete()"`
- The sign up page never says that an email already has an account. The owner gets an email about it instead.
- A new email address, for logging in or only for reminders, is used after the person opens the link we send to it.
- The numbers are at the top of `accounts/limits.py`. Behind a proxy all visitors share one IP address, so set `CLIENT_IP_HEADER` there.

## Start everything

Double-click `start.bat`. It brings the database up to date and opens the website and the reminder worker in two windows, then opens the browser. The reminders before a trial ends only go out while the worker window is open.

## Send reminders

Every person gets the emails for their own trials, at the email they log in with or the one in their Settings. All of them also go out as phone alerts, to every device where the person turned them on. Email and alert each have their own switch in Settings, and a problem with one never stops the other.

| When | Email | Phone alert |
|---|---|---|
| As soon as a trial or subscription is added, even if the worker is closed | "Added", with the dates of the next emails | "Netflix trial added", with the end or renewal date |
| As soon as the date or time of an item is changed | "Changed", with the new dates | "Netflix trial changed", with the new date |
| As soon as an item is marked as cancelled or not using | "Cancelled" or "Not using", with a reminder to cancel it with the service too | "Netflix marked as cancelled", with the same reminder |
| As soon as an item is deleted | "Deleted", with a warning that this does not cancel it with the service | "Netflix trial deleted", with the same warning |
| 3 days before, 1 day before and on the final day, at 8:00 AM | Reminder with the price and the cancel guide | The same, with buttons for the cancel guide and "Remind me later" |
| 3 days before a regular subscription renews | Renewal reminder | The same, with a button for the cancel guide |

The emails about a trial have a link that fills in an event in Google Calendar. The "Added" and "Changed" emails also have a calendar file, for Apple Calendar and Outlook.

The alerts for the first four rows are sent while the page loads, for at most about 5 seconds. What is not sent by then goes out with the next check, except after a delete: then the page says that it could not be sent.

Every one of these emails has a link that turns off all reminders without a login, and Gmail shows its own "Unsubscribe" button for it. Opening the link only asks; the button changes it. After 30 emails in an hour, one person gets no more confirmations until later. The reminders before a date still go out.

On a laptop, reminders are sent by a second program. (The live site has none: cron-job.org calls it every minute instead.) Keep it running in its own terminal, next to `runserver`:

```powershell
python manage.py send_reminders
```

It checks every 30 seconds and prints one line for each email it sends, so a quiet terminal is normal. Press Ctrl+C to stop it. Restart it after changing `.env`. To check one time only, add `--once`.

If an email or alert fails, it is tried again after 20 and 60 seconds and then marked as failed. A device that fails 5 times in a row gets no more alerts until the person turns them on again there. Reminders that come due while the worker is stopped go out when it starts again, unless the trial has already ended. Results are in `/manage/` under Reminder health and Email log.

The worker also moves the renewal date of regular subscriptions on after each charge, so the next reminder is planned without a visit to the site.

## The live site

https://leakguard.pythonanywhere.com runs on a free PythonAnywhere account. Its `.env` has `DEBUG=False`, `SQLITE_WAL=False`, `CLIENT_IP_HEADER=X-Real-IP`, and `https://` addresses in `SITE_URL` and `CSRF_TRUSTED_ORIGINS`.

**Update it.** First press "Download database backup" in `/manage/`, under Settings. Then run this in a PythonAnywhere Bash console, and press **Reload** on the **Web** tab:

```bash
workon leakguard
cd ~/leakguard
git pull
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
```

After a change in `.env`, only the Reload is needed.

**Reminders.** A job at cron-job.org opens `https://leakguard.pythonanywhere.com/cron/send-reminders/` every minute. It sends the header `X-Cron-Token` with the value of `CRON_SECRET`. Never put the secret in the address: LeakGuard does not accept it there. A 404 means that the token is wrong or the slash at the end is missing.

**Keep it alive.** Log in to PythonAnywhere every month and press the button on the **Web** tab that extends the site. Without it, a free site stops after one month.

**Put a backup back.** Press **Disable** on the **Web** tab and switch the cron job off. Replace `~/leakguard/db.sqlite3` with the backup and run `python manage.py migrate`. Then enable the site, press Reload and switch the job on.

**Errors** are in `~/leakguard/logs/leakguard.log`, and in the log files on the **Web** tab.

## Manage the site (staff)

Log in with a staff account and you start at `/manage/`. The menu is on the left, or behind "Admin menu" on a phone.

Staff accounts are for managing only. They cannot open the dashboard, trials, reminder settings or profile, so use a second, normal account to track trials. Someone who already tracks trials cannot be made staff.

| Page | What staff do there |
|---|---|
| Analytics | See users, trials and reminders per week or month, choose dates, export as CSV |
| Users | Add, suspend, reactivate or delete an account, make someone staff, send a password reset email |
| Feedback | Read it, mark it reviewed, delete it, export it as CSV |
| Services | Add, edit, hide or delete a service and upload its logo |
| Categories | Add, edit or delete a category. One that a service uses cannot be deleted |
| Cancel guides | Edit the steps and mark them as verified. After 90 days a guide shows "Needs review" |
| Custom services | See the names people typed most and add them to the catalog |
| Reminder health | See the next and failed reminders, retry failed ones, send due reminders now, compare emails and phone alerts |
| Email log | Find an email or phone alert by status or date and retry a failed email |
| Settings | Default reminder time, sender name and currencies. Superusers can download a database backup |
| Audit log | See who changed what. Nobody can edit it |

- Analytics counts weeks from Sunday and uses Kathmandu time. The numbers at the top are the last 7 or 30 days; the charts are the last 12 weeks or months. Trials that a user deleted are gone from the counts.
- "Active users" counts people who logged in. Days with a login are stored since this page was added; before that only each person's last login is known.
- A suspended user is logged out at once and gets no reminders.
- "Send due reminders now" works without the worker, and does not change the worker status on the page.
- Nobody can suspend, delete or remove staff rights from their own account. Only a superuser can change another superuser.
- Make the first staff account with `createsuperuser`. Everyday work needs only `/manage/`. `/admin/` is for superusers.
- Every change is written to the audit log. Users appear in it by number, for example "User 12".
- Staff see totals and never a list of one person's subscriptions. Names that users typed themselves are shown only when at least 2 people typed the same one.

Users send feedback from the link in the footer. Uploaded logos are saved in `media/logos/`, which is not in git. Back up the `media/` folder together with the database.

## Demo data for the analytics page

```powershell
python manage.py seed_analytics
python manage.py seed_analytics --clear
```

The first command adds 60 made-up people with a year of trials and reminders. Their emails end in `@demo.leakguard.local`, nobody can log in to them and they never get an email. Run it again to make the dates end today. The second command removes them all. `seed_demo` and `reset_demo` are separate: they make the demo admin and the demo user.

## Demo day

Fill in the four `DEMO_` lines in `.env` once. `DEMO_USER_EMAIL` receives both demo emails, so use an inbox you can show. `leakguard.notify+demo@gmail.com` style addresses work well: Gmail ignores the part after the plus sign, so the emails arrive in the project's own inbox and nobody's personal account is used. `reset_demo` deletes all trials, reminders and email logs of the two demo accounts. It does not touch other accounts.

**The day before**

1. Do a full rehearsal with the steps below. Check that both emails land in the inbox and not in spam. If one is in spam, mark it "Not spam".
2. Check the cancel guides in `/manage/guides/` against the real sites.
3. Stop both programs and back up the database: `Copy-Item db.sqlite3 db-backup.sqlite3`. To restore it, stop both programs, delete any `db.sqlite3-wal` and `db.sqlite3-shm`, and copy it back.

**About 10 minutes before**

1. Set `DEBUG=False` in `.env`, so visitors never see a technical error page. Then run:

```powershell
python manage.py collectstatic --noinput
python manage.py reset_demo --demo-time "2026-03-10 11:00"
```

2. Terminal 1: `python manage.py runserver`
3. Terminal 2: `python manage.py send_reminders`
4. Open `/manage/reminders/` as the demo admin. It must say "Running".

The demo time is in Kathmandu time. The command prints when the emails go out:

| When | What happens |
|---|---|
| Demo time + 2 minutes | "Your Netflix trial ends in 3 days" |
| Demo time + 4 minutes | "Your Canva Pro trial ends today" |

The worker checks every 30 seconds, so an email can leave up to 30 seconds later. Changing the reminder settings or editing these two trials before the emails go out can move their times. Run `reset_demo` again if that happens.

**If something goes wrong**

| Problem | Fix |
|---|---|
| No email arrives | Look at `/manage/reminders/`. "Stopped" means Terminal 2 is not running. Then look in spam. |
| "Gmail rejected the login" | Make a new app password, put it in `.env` and restart both terminals. |
| Failed reminders after a Wi-Fi problem | Press "Retry all failed" in `/manage/reminders/`, then "Send due reminders now". |
| Pages have no styling | Run `collectstatic` again and restart Terminal 1. |
| "That port is already in use" | Close the old `runserver` window, or run `python manage.py runserver 8001` and open that port. |
| Demo starts late | Run `reset_demo` again with the new time. The terminals can stay open. |

## Run the tests

```powershell
python manage.py test
python manage.py check
```

Searching for a service has the same rules in Python (`guides/search.py`) and in the browser (`static/js/service-search.js`). The tests run `guides/data/search_cases.json` through the Python rules only, so make every change in both files and try it in the browser.

## Services and cancel guides

`python manage.py seed_services` loads 28 services and 6 cancel guides from `guides/data/`. You can run it again after editing `services.json`. It keeps hidden services, the sort order, uploaded logos and existing cancel guides. It resets the other details of these 28 services and adds back the ones that were deleted, so hide a service instead of deleting it.

The steps for Netflix, Spotify, ChatGPT Plus and YouTube Premium were compared with the official help pages on 13 December 2026. The Canva Pro and Adobe guides still need a check: follow the steps on the site, correct them in `/manage/guides/`, and press "Mark verified today".

To add a logo, upload it in `/manage/services/`. The built-in logos in `static/logos/` come from [Simple Icons](https://simpleicons.org) (CC0 1.0), and the Canva Pro logo from [svgl](https://svgl.app). The brands and trademarks belong to their owners. The icons in `static/icons/lucide.svg` are from [Lucide](https://lucide.dev).

## Settings in .env

| Name | Meaning |
|---|---|
| `SECRET_KEY` | Signs login sessions. Keep it private. |
| `DEBUG` | `True` shows detailed errors while developing. `False` shows the custom error pages. |
| `SITE_URL` | Start of the links in emails. Default `http://localhost:8000`. |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | Name and address of the live site. Empty on a laptop. |
| `CLIENT_IP_HEADER` | Header with the visitor's real address, if the host has a proxy in front. |
| `SQLITE_WAL` | `True` on a laptop, `False` on a network disk such as PythonAnywhere's. |
| `EMAIL_HOST_USER` | Gmail address that sends the email. |
| `EMAIL_HOST_PASSWORD` | Gmail app password. |
| `CONTACT_EMAIL` | Shown on the privacy and terms pages, and where answers to emails go. Empty uses `EMAIL_HOST_USER`. |
| `CRON_SECRET`, `CRON_HEALTHY_MINUTES` | For the live site, see `reminders/cron.py`. Without a secret the address does not exist. |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Turn on phone alerts. Empty turns them off. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Turn on "Continue with Google". Empty hides the button. |
| `DEMO_ADMIN_EMAIL`, `DEMO_ADMIN_PASSWORD` | Staff account for the demo. |
| `DEMO_USER_EMAIL`, `DEMO_USER_PASSWORD` | Normal account for the demo. Both demo emails go to this address. |

With `DEBUG=False` and a `SITE_URL` that starts with `https://`, the site works only over HTTPS. With `http://localhost:8000` it stays usable on a laptop.

With `DEBUG=False`, run `python manage.py collectstatic --noinput` first, and again after any change in `static/`. Otherwise pages load without styling.

`.env` and `db.sqlite3` are in `.gitignore`. Do not commit them.

## Where things are

| Folder | Contents |
|---|---|
| `leakguard/` | Settings and main URLs |
| `accounts/` | User model, sign up, login, profile, account deletion. `verify.py` confirms the email of a new account and every new address, `export.py` makes "Download my data", `google.py` talks to Google for "Continue with Google", `limits.py` counts failed logins |
| `core/` | Landing page, money format, privacy policy, terms, style guide, test email command, demo data (`demo.py`), site settings. `services.py` makes every email, `middleware.py` sets the Content-Security-Policy. `pwa.py` makes the site installable |
| `guides/` | Services, cancel guides and the service picker |
| `subscriptions/` | Trials and regular subscriptions. `dashboard.py` collects the dashboard data, `quick_add.py` reads a typed line, `lifecycle.py` handles passed dates, keep and snooze, `ics.py` makes the Google Calendar link and the calendar file |
| `reminders/` | Reminder settings, scheduling (`services.py`), sending (`sending.py`) and the `send_reminders` command. `push.py` sends phone alerts, `devices.py` keeps the devices, `cron.py` is the address for cron-job.org, `unsubscribe.py` makes the link that turns reminders off |
| `logs/` | Errors, not in git |
| `adminpanel/` | The `/manage/` pages and the audit log. `services.py` holds the actions, `analytics.py` the numbers and charts, `demo_history.py` the made-up year, `pages.py` the shared list, form and confirm pages, `audit.py` writes the log |
| `feedback/` | Feedback form and CSV export |
| `templates/` | HTML pages and emails |
| `static/` | CSS, fonts, icons, logos and Chart.js, all stored locally |
