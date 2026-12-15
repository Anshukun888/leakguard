# Put LeakGuard online

This guide puts LeakGuard at **https://anshukun.pythonanywhere.com**, free, with reminders day and night. Plan about an hour for the first time. Do the steps in order: each one needs the one before.

| Part | Who does it | Cost |
|---|---|---|
| Website and database | PythonAnywhere, account `anshukun` | Free |
| "Send what is due" every minute | cron-job.org | Free |
| Emails | Your Gmail account | Free |
| Phone alerts | The push service of each browser | Free |

**Secrets.** A password, token or key in this guide goes into `.env` on the server, or into the form that asks for it. Never put one in a chat, an email, a screenshot or a file in git.

Text like `<this>` is a place for your own value. Leave out the `<` and `>`.

## 1. Get the code onto PythonAnywhere

The newest code must be on GitHub first. On your laptop, `git status` should say "nothing to commit" and "up to date with origin/main".

Log in at https://www.pythonanywhere.com. Open **Consoles** and press **Bash**. A black window opens. You type every command of this guide there, and press Enter after each one. Paste with Ctrl+V, or Ctrl+Shift+V if that does nothing.

The repository is private, so GitHub wants to know who you are. Choose A or B.

**A. With a token (easiest)**

1. On GitHub: your picture, **Settings**, **Developer settings**, **Personal access tokens**, **Fine-grained tokens**, **Generate new token**.
2. Name: `pythonanywhere`. Expiration: 90 days or more. Repository access: **Only select repositories**, then `leakguard`. Permissions: **Repository permissions**, **Contents**: **Read-only**. Change nothing else.
3. Press **Generate token** and copy it. GitHub shows it only once.
4. In the Bash console:

```bash
git clone https://github.com/Anshukun888/leakguard.git ~/leakguard
```

It asks for a username: `Anshukun888`. It asks for a password: paste the **token**, not your GitHub password. Nothing appears while you paste. That is normal. Do not put the token in the address of the command, because then it stays in the history.

**B. With a deploy key (no token that expires)**

```bash
ssh-keygen -t ed25519 -f ~/.ssh/leakguard -N ""
cat ~/.ssh/leakguard.pub
```

Copy the line that appears. On GitHub, open the repository: **Settings**, **Deploy keys**, **Add deploy key**. Paste it, and leave "Allow write access" off. Then:

```bash
printf 'Host github.com\n  IdentityFile ~/.ssh/leakguard\n' >> ~/.ssh/config
git clone git@github.com:Anshukun888/leakguard.git ~/leakguard
```

If this hangs or says "Connection refused", your account cannot use SSH. Use A.

## 2. Install what LeakGuard needs

```bash
mkvirtualenv leakguard --python=python3.13
cd ~/leakguard
pip install -r requirements.txt
```

If `python3.13` is not found, run `ls /usr/bin/python3.*` and use the highest number, at least 3.12. Remember it for step 5.

`(leakguard)` is now at the start of the line. In a new console, get it back with `workon leakguard`.

## 3. Write the `.env` file

First make the secrets. Run each command and keep the console open, so you can copy the results:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

The first line is your `SECRET_KEY`, the second your `CRON_SECRET`. Make new ones: do not use the key from your laptop.

Open the file:

```bash
nano ~/leakguard/.env
```

Paste this and fill in your values. Write no spaces around `=` and no quotes.

```
DEBUG=False
SECRET_KEY=<the first secret>
ALLOWED_HOSTS=anshukun.pythonanywhere.com
CSRF_TRUSTED_ORIGINS=https://anshukun.pythonanywhere.com
SITE_URL=https://anshukun.pythonanywhere.com
SQLITE_WAL=False
CLIENT_IP_HEADER=X-Real-IP
EMAIL_HOST_USER=<the Gmail address that sends the reminders>
EMAIL_HOST_PASSWORD=<its app password>
CONTACT_EMAIL=<the address on the privacy and terms pages>
CRON_SECRET=<the second secret>
CRON_HEALTHY_MINUTES=10
VAPID_PUBLIC_KEY=
VAPID_PRIVATE_KEY=
VAPID_SUBJECT=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
```

Save with Ctrl+O and Enter, then leave with Ctrl+X.

| Name | Where it comes from |
|---|---|
| `SQLITE_WAL` | `False` here. PythonAnywhere keeps files on a network disk, and that mode does not work there |
| `CLIENT_IP_HEADER` | PythonAnywhere puts the visitor's real address in `X-Real-IP`. The login limit needs it |
| `EMAIL_HOST_PASSWORD` | https://myaccount.google.com/apppasswords. The Gmail account needs 2-Step Verification first |
| `CONTACT_EMAIL` | Everyone can see this address. If it is empty, the pages show the Gmail address above |
| `VAPID_...` | The next command makes them |
| `GOOGLE_...` | Optional, for "Continue with Google". Use the values from your laptop, and add `https://anshukun.pythonanywhere.com/accounts/google/callback/` to the redirect URIs in the Google console |

Now make the keys for phone alerts:

```bash
python manage.py generate_vapid_keys
```

It prints three lines. Open `.env` again with nano, and replace the three empty `VAPID_` lines with them. Do this only once: with new keys, everybody has to turn on phone alerts again.

Only you should be able to read the file:

```bash
chmod 600 ~/leakguard/.env
```

## 4. Make the database

```bash
python manage.py migrate
python manage.py seed_services
python manage.py createsuperuser
python manage.py collectstatic --noinput
python manage.py check --deploy
```

- `createsuperuser` makes your admin account. It is only for managing the site. To track your own trials, sign up later with another address.
- `check --deploy` must say "no issues". If it names a setting, compare `.env` with step 3.

Test the Gmail login:

```bash
python manage.py send_test_email --to <your own address>
```

## 5. Switch on the website

Open the **Web** tab and press **Add a new web app**. Press Next, then choose **Manual configuration**. Do not choose "Django". Choose the same Python version as in step 2.

Now fill in this page from top to bottom:

1. **Source code**: `/home/anshukun/leakguard`
2. **Working directory**: `/home/anshukun/leakguard`
3. **WSGI configuration file**: press the link `/var/www/anshukun_pythonanywhere_com_wsgi.py`. Delete everything in it, paste this, and press **Save**:

```python
import os
import sys

path = "/home/anshukun/leakguard"
if path not in sys.path:
    sys.path.insert(0, path)

os.environ["DJANGO_SETTINGS_MODULE"] = "leakguard.settings"

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
```

4. **Virtualenv**: `/home/anshukun/.virtualenvs/leakguard`
5. **Static files**: press "Enter URL" and type `/static/`. Press "Enter path" and type `/home/anshukun/leakguard/staticfiles/`.
6. **Force HTTPS**: turn it on.
7. Press the big green **Reload** button at the top.

## 6. Test the website

1. Open https://anshukun.pythonanywhere.com. You see the landing page, with its colours and pictures.
2. Press **Create account** and sign up with a real address that is not the admin's.
3. Open the email and press **Confirm my email**. Look in spam if it is not there.
4. Log in and add a trial that ends in a few days. The "added" email arrives right away.
5. Type `N` in Quick add. Netflix, Notion and NordVPN appear.

## 7. Let cron-job.org send the reminders

A free PythonAnywhere account cannot keep a program running. So cron-job.org opens a secret address of your site every minute, and LeakGuard then sends what is due.

1. Make an account at https://cron-job.org and press **Create cronjob**.
2. **Title**: `LeakGuard reminders`
3. **URL**: `https://anshukun.pythonanywhere.com/cron/send-reminders/`, with the slash at the end.
4. **Execution schedule**: every minute. Every 5 minutes is fine too.
5. Under **Notifications**, turn on the message for when the job **fails**. Turn on **Save responses in job history**.
6. Open the **Advanced** tab. Under **Headers**, add one. Key: `X-Cron-Token`. Value: your `CRON_SECRET` from `.env`.
7. **Timeout**: 30 seconds, or the highest number it allows.
8. Press **Test run**. The answer must be status 200 with text like this:

```json
{"ok": true, "sent": 0, "failed": 0, "push_sent": 0, "remaining": 0}
```

9. Press **Create** or **Save**.

Now log in with your admin account and open **Reminders**. It says "Last run 0 min ago" or close to it.

| Answer | Meaning |
|---|---|
| `"ok": true` | It works. `remaining` is what the next call does |
| `"ok": false` with status 200 | Gmail refuses the login. The admin pages have a red line about it |
| 404 | The token is wrong, or the slash at the end is missing |
| 500 | Something broke. Look in `logs/leakguard.log`, see the table in step 11 |

## 8. Test the phone alerts

No automated check covers real alerts, so do this by hand once the site is online. Use the https address, because a phone cannot get alerts from `localhost`. You need the three `VAPID_` lines in `.env` (step 3).

### Manual test: phone alerts

**Chrome on the laptop**

- [ ] Log in, open **Settings**, press **Turn on phone alerts**, then **Allow**. The first time, Chrome can take about half a minute.
- [ ] It says "On for this device", and the laptop is in the list.
- [ ] Press **Send a test alert**. It appears. If not, check that "Do not disturb" is off in Windows.
- [ ] Close the LeakGuard tab and leave Chrome open. Send a test alert from another device. It still arrives.

**Edge on the laptop**

- [ ] Do the same steps. Edge is a second device in the list.

**Android phone, in Chrome**

- [ ] Open the site and log in. Press **Install app** on the dashboard. LeakGuard appears among your apps.
- [ ] Open the app, then **Settings**, **Turn on phone alerts**, **Allow**.
- [ ] Press **Send a test alert**, then lock the phone. The alert is on the lock screen.
- [ ] Tap the alert. LeakGuard opens.

**iPhone or iPad, iOS 16.4 or newer**

- [ ] Open the site in Safari and log in. In **Settings**, the guide for the Home Screen appears instead of the button. This is correct: Apple allows alerts only for apps on the Home Screen.
- [ ] Press **Share**, then **Add to Home Screen**.
- [ ] Open LeakGuard from the Home Screen and log in again. Then **Settings**, **Turn on phone alerts**, **Allow**.
- [ ] Press **Send a test alert**. It arrives.

**One real reminder, on any of them**

- [ ] In **Settings**, set **Send reminders at** to five minutes from now. Add a trial that ends in exactly 3 days. After that time, the alert and the email both arrive. Set your normal time again afterwards.
- [ ] If the alert has buttons, press **Remind me later**. It answers with the time of the next reminder, which is 12 hours later. An iPhone shows no buttons.
- [ ] Press **Remove** next to a device in **Settings**. Send another test alert. That device gets nothing.
- [ ] As admin, open **Reminder health**. It shows the devices by browser and no failed alerts.

### Firefox

A free PythonAnywhere account can only reach addresses on a list, and we could not confirm that Firefox's push service is on it. If the test alert fails, people with Firefox still get every reminder by email, and Settings tells them so. You can ask for it:

1. Look at https://www.pythonanywhere.com/whitelist/ and search for `mozilla.com`.
2. If `updates.push.services.mozilla.com` is not there, fill in [the allowlist form](https://support.anaconda.com/hc/en-us/requests/new?ticket_form_id=12899057104787). Only official, public APIs with documentation are accepted.
3. Domain: `updates.push.services.mozilla.com`. Documentation: `https://mozilla-push-service.readthedocs.io/`. Reason: "Web Push (RFC 8030) is how a website sends notifications to people who use Firefox. My Django app sends reminders that its users turned on."

LeakGuard tries Firefox again once a day, so it starts to work by itself after they add it.

## 9. Update the site later

On your laptop: commit and `git push`. Then:

1. In LeakGuard as admin: **Settings**, **Download database backup**.
2. In a PythonAnywhere Bash console:

```bash
workon leakguard
cd ~/leakguard
git pull
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
```

3. On the **Web** tab, press **Reload**. Without it, the old version keeps running.

After a change in `.env`, only the Reload is needed.

## 10. Keep it alive

- **Every month**: log in to PythonAnywhere, open the **Web** tab and press the yellow button that extends the site ("Run until ... from today"). A free site stops **one month** after the last press. Older guides say three months, but PythonAnywhere changed that. Put it in your calendar for every three weeks. You also get an email before it stops.
- **Every week**: press **Download database backup**. Keep the file private, because it has the data of every user. Uploaded logos are in `~/leakguard/media/`, not in the backup.
- **When a token for GitHub expires**: make a new one as in step 1.
- **Space**: the free account has 512 MB. `du -sh ~` shows how much you use. `rm -rf ~/.cache/pip` frees some.

**Put a backup back**

1. On the **Web** tab, press **Disable**. At cron-job.org, switch the job off.
2. On the **Files** tab, upload the backup to `/home/anshukun/leakguard/`.
3. In Bash: `cd ~/leakguard`, then `mv db.sqlite3 db-backup-broken.sqlite3`, then `mv leakguard-<date>.sqlite3 db.sqlite3`.
4. Run `python manage.py migrate`. Enable the site, press Reload, and switch the job on.

## 11. When something goes wrong

The logs say what happened. The newest lines are at the bottom.

```bash
tail -50 ~/leakguard/logs/leakguard.log
tail -50 /var/log/anshukun.pythonanywhere.com.error.log
tail -50 /var/log/anshukun.pythonanywhere.com.server.log
```

The last two are also links on the **Web** tab, under "Log files".

| What you see | What to do |
|---|---|
| "Something went wrong" from PythonAnywhere | Read the error log. Often it is the wrong virtualenv path, or another Python version on the Web tab than in step 2 |
| `SECRET_KEY is missing` | `.env` is not in `/home/anshukun/leakguard/`, or the line is empty |
| `DisallowedHost`, or "Bad Request (400)" | `ALLOWED_HOSTS` must be `anshukun.pythonanywhere.com`, without `https://`. Then Reload |
| "This form has expired" on every form | `CSRF_TRUSTED_ORIGINS` must start with `https://`. Open the site with `https://` too |
| The page has no colours | Run `collectstatic` again, and compare the static files path in step 5. Then Reload |
| The browser says "too many redirects" | `SITE_URL` must start with `https://`, and Force HTTPS must be on |
| `Username and Password not accepted`, or the red line in the admin pages | Make a new app password, put it in `.env`, then Reload. A normal Gmail password does not work |
| cron-job.org gets 404 | The token in the header is not the same as `CRON_SECRET`, or you did not Reload after changing `.env`. Check the slash at the end of the address |
| cron-job.org reports a timeout | Nothing is lost. The rest goes out with the next call |
| "Last run" in the admin pages is too old | Open cron-job.org. The job may be switched off. If the site itself is off, press the button from step 10 |
| A test alert fails with "could not reach" | Admin, **Email log**, **Phone alerts** shows the reason. `403 Forbidden` from a proxy means PythonAnywhere does not allow that address |
| "Notifications are blocked" | The person pressed Block once. Settings in LeakGuard shows the steps for their browser |
| `database is locked` | `SQLITE_WAL` must be `False`. Close consoles where a command is still running. Then Reload |
| `no such table` or `no such column` | Run `python manage.py migrate`, then Reload |

## Sources

Checked on 15 December 2026. If a page of PythonAnywhere looks different from this guide, believe the page.

- [What a free account can do](https://help.pythonanywhere.com/pages/FreeAccountsFeatures/)
- [Free sites now run one month at a time](https://blog.pythonanywhere.com/221/)
- [The visitor's address in X-Real-IP](https://help.pythonanywhere.com/pages/WebAppClientIPAddresses/)
- [Addresses that free accounts can reach](https://www.pythonanywhere.com/whitelist/) and [how to ask for another one](https://help.pythonanywhere.com/pages/RequestingAllowlistAdditions/)
- [Force HTTPS](https://help.pythonanywhere.com/pages/ForcingHTTPS/)
