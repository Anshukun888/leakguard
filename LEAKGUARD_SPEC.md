# LeakGuard – Build Prompt for VS Code AI Assistant

## How to use this file

1. Save this file in your project folder as `LEAKGUARD_SPEC.md`, and save `DESIGN.md` next to it.
2. In VS Code (Copilot Chat in Agent mode, Claude Code, Cursor, etc.), start every new chat with:
   > "Read LEAKGUARD_SPEC.md and DESIGN.md. Follow Part A (rules), Part D + DESIGN.md (design) and Part E (skills) always. Now do **Phase N** from Part B only. Stop when the phase checklist passes and tell me what to run."
3. Do **one phase per chat**. Run the app and tests yourself after each phase, commit to Git, then start the next phase.
4. If something breaks, paste the full error and say: "Fix this without changing anything outside the files involved."

---

# PART A – Project context and rules (the AI must always follow these)

## A1. What we are building

LeakGuard is a Django web app that **reminds users before a free trial ends so they are never unexpectedly charged, without connecting a bank account.** Regular subscriptions are a simple secondary feature. It is a college final-year project, runs **locally on one laptop** for a live demo, costs **$0**, and sends **real emails through Gmail SMTP**.

Primary user: a student or young professional who signs up for AI, streaming, design and learning-tool trials. Default time zone: **Asia/Kathmandu (UTC+5:45)**. Currencies: USD and NPR at minimum (no conversion; totals shown per currency).

## A2. Fixed technical decisions (do not change)

| Area | Decision |
|---|---|
| Language | Python 3.12+ |
| Framework | Django 5.2 LTS, server-rendered templates |
| Database | **SQLite** (`db.sqlite3`), WAL mode, timeout 20, `transaction_mode="IMMEDIATE"` |
| UI | Bootstrap 5 + small vanilla JavaScript. **No React, no npm build step.** Bootstrap and Chart.js files saved locally in `static/vendor/`, never loaded from a CDN |
| Static files | WhiteNoise |
| Email | Gmail SMTP (`smtp.gmail.com:587`, TLS, app password) via Django `EmailMultiAlternatives` (HTML + plain text) |
| Secrets | `.env` file loaded with `python-dotenv`. Never hard-code secrets. `.env` is in `.gitignore` |
| Libraries allowed | django, python-dotenv, whitenoise, dateparser, icalendar. Ask me before adding anything else |
| Users | Custom user model `accounts.User(AbstractUser)` with unique `email`, login by email. Created **before the first migrate** |
| Admin role | Django's built-in `is_staff` (no custom role field) |
| Reminders | Stored as rows in a `Reminder` table (outbox). Created by an explicit function `schedule_reminders(subscription)` called from views/services, **not Django signals** |
| Worker | Management command `send_reminders` that loops every 30 seconds |
| Time | `USE_TZ = True`, `TIME_ZONE = "Asia/Kathmandu"`, all datetimes timezone-aware |
| Tests | Django's built-in test framework (`python manage.py test`) |

## A3. Out of scope (do not build)

Bank connections, AI/LLM parsing, CSV import, live currency conversion, SMS, push notifications, hosting/deployment, login rate limiting, React, Celery, Redis, digest emails, monthly check-in, shared-plan split, Gmail test button. (Shared-plan split and check-in may be added at the very end only if I ask.)

## A4. Coding rules

- Keep code simple and readable; a student must be able to explain every file.
- Business logic goes in `services.py` modules, not in views or templates.
- Every model gets `__str__`, sensible `ordering`, and is registered in the Django admin **except `Subscription`** (privacy rule: admin must never browse users' subscription lists).
- Every view that shows user data filters by `request.user`. Use `get_object_or_404(Model, pk=pk, user=request.user)`.
- Admin pages require `is_staff` and show **aggregates only**.
- All forms validate input server-side. Use Django forms / ModelForms with CSRF.
- Never show a Django error page: custom `404.html` and `500.html`.
- Write tests for every piece of logic in the phase. All tests must pass before the phase is finished.
- Do not rename or restructure code from earlier phases unless the phase says so.
- After each phase, print: files created/changed, commands to run, and how to check it manually.

## A5. Project structure

```
leakguard/            (project settings, urls)
accounts/             sign up, login, logout, profile, delete account, User model
subscriptions/        Subscription model, add/edit/delete, dashboard, quick add, decision card, .ics export
reminders/            ReminderSettings, Reminder, EmailLog, WorkerHeartbeat, schedule_reminders, send_reminders command
guides/               Service, CancelGuide, service picker, seed_services command, services.json
adminpanel/           custom aggregated admin dashboard, AuditLog
feedback/             Feedback model, form, CSV export
core/                 seed_demo, reset_demo commands, shared templates (base.html, 404, 500)
static/vendor/        bootstrap, chart.js (local copies)
static/logos/         <slug>.svg or .png
templates/
```

## A6. Final data model

**accounts.User** (AbstractUser): `email` (unique, used to log in), `is_active`, `is_suspended` (bool, default False), `created_at`.

**reminders.ReminderSettings** (one-to-one with User, created automatically on sign up): `email_enabled` (True), `trial_3d` (True), `trial_1d` (True), `trial_day_of` (True), `renewal_days` (choices 0/1/3/7, default 3), `send_time` (default 08:00), `timezone` (default "Asia/Kathmandu"), `reminder_email` (blank = account email).

**guides.Service**: `name`, `slug` (unique), `category`, `region` (global/local), `logo_file` (path under static/logos, blank allowed), `brand_color` (hex), `aliases` (comma-separated), `default_cycle` (monthly/yearly), `website`, `typical_price` (nullable), `currency` (nullable), `sort_order`, `is_active`.

**guides.CancelGuide**: `service` (FK), `steps` (text, one step per line), `official_url`, `last_verified` (date). Property `needs_review` = last_verified older than 90 days.

**subscriptions.Subscription**: `user`, `kind` (trial/regular), `service` (FK, nullable), `custom_name`, `custom_category`, `price` (Decimal; for trials = price after trial), `currency` (USD/NPR/INR/EUR/GBP), `billing_cycle` (monthly/yearly), `trial_end_at` (aware datetime, required if trial), `next_charge_date` (date, required if regular), `state` (active/cancelled/kept/ended), `decision_at`, `snoozed_until`, `mute_reminders` (bool), `cancelled_at`, `created_at`, `updated_at`.
Rules: exactly one of `service` / `custom_name` is filled (validate in `clean()`). Property `display_name`. Index on `(user, state, trial_end_at)`.

**reminders.Reminder**: `subscription`, `user`, `type` (trial_3d, trial_1d, trial_day_of, renewal, snooze), `remind_at` (aware datetime), `deadline_at` (the trial end or charge time), `dedupe_key` (**unique**), `status` (pending, sending, sent, failed, skipped, cancelled, missed), `attempts`, `next_attempt_at`, `last_error`, `sent_at`, `created_at`. Index on `(status, remind_at)`.

**reminders.EmailLog**: `user`, `reminder` (nullable), `subject`, `to_address`, `status` (sent/failed), `error`, `attempt_number`, `created_at`.

**reminders.WorkerHeartbeat**: single row: `last_check_at`, `last_sent_count`, `last_error`.

**adminpanel.AuditLog**: `admin` (User), `action`, `target`, `created_at`. Append-only (no edit/delete in admin).

**feedback.Feedback**: `user`, `rating` (1–5), `message`, `created_at`.

## A7. Core reminder rules (must be exact)

- Trial reminders: **3 days before**, **1 day before**, **on the final day**, each only if enabled in the user's settings.
- `remind_at` for 3-day and 1-day = that calendar day at the user's `send_time` in the user's time zone.
- Final-day reminder = final day at `send_time`, **or 2 hours before `trial_end_at` if that is earlier**, so it never arrives after the trial ends.
- **Never create a reminder whose `remind_at` is in the past.** (A 2-day trial gets 1-day + final-day; a trial ending in under 24 h gets final-day only.)
- Regular subscription: one `renewal` reminder `renewal_days` before `next_charge_date` (none if 0).
- `dedupe_key = f"{subscription.id}:{type}:{deadline_at.isoformat()}"`. Use `get_or_create` so saving twice never duplicates.
- Editing the end date: cancel pending reminders whose deadline changed, then create new ones. Sent reminders are never touched.
- Changing state to cancelled/kept/ended, muting, or deleting: all pending reminders for that subscription → `cancelled`.

## A8. Worker rules (`python manage.py send_reminders`)

Every 30 seconds:
1. Update the heartbeat.
2. Reset reminders stuck in `sending` for more than 10 minutes back to `pending`.
3. Select `pending` reminders with `remind_at <= now` (and `next_attempt_at` empty or `<= now`), ordered by `remind_at`.
4. For each: **claim** with `Reminder.objects.filter(pk=r.pk, status="pending").update(status="sending")`. Only continue if the result is 1.
5. If `deadline_at <= now` → `missed`, no email.
6. If user suspended/inactive, reminders off, subscription muted or not active → `skipped` with reason in `last_error`.
7. Render and send the email (HTML + plain text). On success → `sent`, `sent_at`, EmailLog row.
8. On failure → attempts += 1, EmailLog row with error. Retry after 20 s, then 60 s; after 3 attempts → `failed`.
9. If Gmail rejects the login (`SMTPAuthenticationError`), stop the run, log the error once, write it to the heartbeat.
10. Sleep 1 second between emails. Print one line per sent email only.

Options: `--once` (single pass, used by tests and the admin "Send due reminders now" button).

---

# PART B – Build phases

## Phase 1 – Project setup and accounts

Build:
- Django project `leakguard` and all apps from A5.
- `settings.py`: read `SECRET_KEY`, `DEBUG`, email settings from `.env`; SQLite config from A2; `TIME_ZONE`, `USE_TZ`; WhiteNoise; `ALLOWED_HOSTS=["localhost","127.0.0.1"]`; `LOGIN_URL`, `LOGIN_REDIRECT_URL="/"`.
- `.env.example` (no real values), `.gitignore` (venv, `.env`, `db.sqlite3*`, `__pycache__`, `staticfiles/`), `requirements.txt`, `README.md` with setup steps.
- Custom `User` model with email login (custom authentication backend or `USERNAME_FIELD="email"`), **then** first migrations.
- Sign up, log in, log out, profile page, "Delete my account and data" (with confirmation page).
- `base.html` with Bootstrap navbar, messages, footer, privacy note page. Local Bootstrap in `static/vendor/`.
- Design foundation from Part D: `static/css/leakguard.css` with all D2 colour variables and Bootstrap overrides, Atkinson Hyperlegible in `static/fonts/` with `@font-face`, focus ring, and a simple `/styleguide/` page (staff only) showing colours, type scale, buttons, form fields, an urgency badge of each kind and an example decision panel.
- Custom `404.html` and `500.html`.
- Management command `send_test_email --to someone@gmail.com`.

Checklist: `python manage.py check` passes; sign up/login/logout works; deleting an account removes the user; `send_test_email` delivers to Gmail; tests for sign up, login by email, and account deletion pass.

## Phase 2 – Services catalog and service picker

Build:
- `Service` and `CancelGuide` models + admin (add/edit, hide with `is_active`, ordering by `sort_order`).
- `guides/data/services.json` with these 28 services (name, slug, category, region, aliases, brand_color, default_cycle, logo_file):
  Netflix; Spotify; YouTube Premium; Disney+; Amazon Prime; JioHotstar (aliases: hotstar, jiocinema, jio cinema, disney hotstar); ChatGPT Plus (chatgpt, gpt, openai); Claude AI (claude, claude pro, anthropic); Midjourney (mj); GitHub Copilot (copilot, github); Canva Pro; Figma; Adobe Creative Cloud (adobe, photoshop, premiere, illustrator, cc); Notion; Microsoft 365 (microsoft, office, word, excel, office 365); Google One (google, gdrive); Apple One (apple, apple music, apple tv); iCloud+ (icloud, apple storage); Dropbox; Zoom; Slack; LinkedIn Premium (linkedin); Coursera (coursera plus); Udemy; Grammarly; NordVPN (nord, vpn); ExpressVPN (express, vpn); Daraz (optional, region local).
- Command `seed_services` (idempotent: update or create by slug).
- `guides/data/cancel_guides.json` with placeholder guides for Spotify, Netflix, ChatGPT Plus, Canva Pro, Adobe Creative Cloud, YouTube Premium (steps marked "verify before demo") + loaded by `seed_services`.
- Reusable picker template partial: search box, category chips, Bootstrap grid (4 columns desktop, 2 mobile), logo tiles, "Can't find it? Add manually" tile last. If no search results: "Add 'xyz' manually" with the text carried over.
- Logo fallback: circle in `brand_color` with the first letter (template tag `service_logo`). Never a broken image (`onerror` fallback too). Alt text on every logo. Tiles keyboard-focusable (Tab + Enter).
- Search runs in the browser: services passed with `json_script`, filtered by name + aliases in a small JS file.
- Python helper `match_service(text)` in `guides/services.py` using name + aliases + `difflib` (cutoff ~0.8).

Checklist: 28 tiles render with logo or fallback; "prime" → Amazon Prime, "gpt" → ChatGPT Plus, "hotstar" → JioHotstar; made-up name shows the manual option; works with internet off; tests for `match_service` (at least 15 queries) pass.

## Phase 3 – Add a trial and regular subscription

Build:
- `Subscription` model (A6) with `clean()` validation.
- Add page: picker first, then form. A switch at the top: "This is a free trial / This is a regular subscription".
- Trial form fields: trial end date + time, price after trial, currency, billing cycle. Length shortcut buttons "3 days / 7 days / 14 days / 30 days" that fill the end date at the current time (JS), editable.
- Regular form fields: price, currency, billing cycle, next renewal date.
- Manual entry: name + category dropdown when no service is picked.
- Edit and delete (with confirmation). All views restricted to the owner.
- Mark state: Cancelled / Kept / Not using (ended) buttons with POST forms.

Checklist: add trial from picker in under 20 seconds; manual entry works; another user cannot open my subscription URL (test returns 404); validation tests pass.

## Phase 4 – Reminder engine and Gmail sending

Build:
- `ReminderSettings` (auto-created on sign up), `Reminder`, `EmailLog`, `WorkerHeartbeat`.
- `reminders/services.py`: `schedule_reminders(subscription)`, `cancel_pending(subscription)`, following A7 exactly. Call them from the add/edit/delete/state-change views.
- After saving a trial, the confirmation page lists the future reminder times in plain words: "We will remind you on Mon 8:00 AM (3 days before), …".
- `send_reminders` command following A8 exactly, with `--once`.
- Email templates (`reminders/email/trial_reminder.html` + `.txt`, `renewal_reminder.html` + `.txt`). Subject example: "Your Spotify trial ends in 3 days (LeakGuard)". Body: service name, "Your trial ends Fri 7 Nov, 9:00 AM", amount that will be charged + cycle, buttons/links: Cancel guide, Add to calendar, Mark as not using; footer: Manage reminders, Turn off all reminders. Links use `SITE_URL` from `.env` (default `http://localhost:8000`).
- User settings page (A6 fields) and a per-subscription mute switch.

Tests (all must pass): 7-day trial creates 3 reminders; saving twice still 3; 2-day trial creates 2; trial ending in 20 h creates final-day only, before the end time; editing the end date moves pending and keeps sent; cancelling stops pending; due reminder sent once; two claims → only one succeeds; past-deadline → missed; reminders off → skipped; failed send retries then becomes failed (mock the email backend to raise); stuck `sending` > 10 min → pending. Use `django.core.mail.outbox` (locmem backend) in tests.

## Phase 5 – Trial-first dashboard, decision card, Quick Add, calendar

Build:
- The **deadline line** from Part D1 (server-rendered HTML/CSS grid of 14 days, trial markers with logo + amount, today at the left, accessible text list for screen readers). On phones it scrolls horizontally.
- Dashboard order: (1) "Add a free trial" button + Quick Add box; (2) protection summary card: "3 free trials end this week. You could be charged $X if you do nothing. 2 trials need a decision." (totals per currency, one line each); (3) decision cards for trials ending within 3 days, most urgent first; (4) active trials list with logo, name, time left, amount, urgency badge (green > 7 days, amber 2–7, red ≤ 1) **with a text label**, not colour only; (5) next scheduled reminder + last sent; (6) compact regular subscriptions card with monthly and yearly totals per currency, upcoming renewals and one Chart.js chart (local file).
- Empty state: "Add a free trial before you forget it" + button.
- Decision card: "Your Spotify trial ends in 2 days. You will be charged $11.99/month unless you cancel." Buttons:
  - **Keep it** → kind=regular, state=kept, next_charge_date = trial end date, trial reminders cancelled, renewal reminder scheduled.
  - **Cancel it** → opens the cancel guide; button "I have cancelled" sets state=cancelled, cancelled_at, cancels reminders.
  - **Remind me later** → one `snooze` reminder at min(now + 12 h, trial_end_at − 1 h); only if still in the future.
- Trials past their end with no decision → state `ended`; on next login show "Did this trial end? Did you keep it or cancel it?"
- Quick Add: parse "Spotify, trial ends Friday, $11.99" / "Netflix trial ends 20 Dec Rs 650" with `dateparser` (settings: `PREFER_DATES_FROM="future"`, Asia/Kathmandu) + regex for amount and currency ($, USD, Rs, NPR, ₹) + `match_service`. Show a pre-filled form for the user to confirm; never save without confirmation.
- `.ics` export per trial (event at trial end + VALARM 1 day before) using `icalendar`, and an "Add to calendar" link.
- Cancel guide page: steps, official link, "last verified" date.
- Keep dashboard queries low with `select_related("service")`.

Checklist: Quick Add recognises at least 25 of 30 sample lines (write the 30 as a test and print the rate); decision buttons do the right thing (tests); `.ics` opens in Google/Apple Calendar; dashboard loads under 1 second with 20 seeded items.

## Phase 6 – Admin dashboard, audit log, feedback

Build:
- `/manage/` custom admin overview (requires `is_staff`), separate from `/admin/`:
  - Stats: total users, trials added, reminders sent / failed, trials cancelled before charge, trials kept.
  - **Reminder health card**: worker status ("running, last check 3 s ago" green if < 2 min, else red "stopped"), counts by status, next 10 scheduled reminders (service name + time only), failed list with error text and **Retry** button, **Send due reminders now** button (calls the `--once` logic).
  - Email log page with filters (status, date).
  - User management: search by email, suspend / reactivate, delete on request.
  - Service and cancel-guide manager (can use Django admin), with a "needs review" flag for guides older than 90 days.
  - Top custom service names (aggregated count only).
- `AuditLog` written for every admin action (retry, send now, suspend, reactivate, delete, service/guide edits). Read-only in admin.
- Feedback form (rating 1–5 + message) for users; staff CSV export.
- Confirm `Subscription` is **not** registered in Django admin (add a test).

Checklist: non-staff users get 403/redirect on `/manage/`; every admin action creates an AuditLog row (tests); CSV downloads.

## Phase 7 – Demo data and demo-day hardening

Build:
- `seed_demo --demo-time "YYYY-MM-DD HH:MM"`: runs `seed_services`; creates demo admin + demo user (credentials from `.env`); creates 6–8 realistic subscriptions with logos (Netflix, Canva Pro, ChatGPT Plus, Google One, YouTube Premium, Adobe CC, one regular renewing in 12 days); **Trial A** ending 3 days after demo time with its 3-day reminder `remind_at` set to demo time + 2 minutes; **Trial B** ending on demo day shortly after the demo with its final-day reminder at demo time + 4 minutes. Seed sets these `remind_at` values directly (overrides the 8:00 rule).
- `reset_demo`: deletes demo users' data, reminders and email logs, then re-runs `seed_demo` with the given time.
- `DEBUG=False` build works: WhiteNoise serves static, custom 404/500 show, `collectstatic` documented.
- Email sending wrapped so a failure is logged and retried, never shown as a crash.
- README "Demo day" section: start order (Terminal 1 `runserver`, Terminal 2 `send_reminders`), backup = copy `db.sqlite3`, troubleshooting steps.

Checklist: run `reset_demo` then watch both emails arrive in Gmail at the seeded times; with `DEBUG=False` no yellow error page appears anywhere; full test suite passes.

## Phase 8 (optional, only if I ask) – Extras

Shared-plan split field (your share = price / shared_with_count, used in totals); monthly "still using?" check-in; more cancel guides; signups-per-week and top-services charts.

---

# PART D – Visual design system (follow on every page and email)

The goal is a calm, trustworthy tool that looks like it was designed for this product, not a generic AI template. **Every template must follow this part. Do not invent new colours, fonts, shadows or decorative effects.**

**The full token list and component rules are in `DESIGN.md` at the project root. `DESIGN.md` is the source of truth; this part is the summary.** Put every token from DESIGN.md into `static/css/leakguard.css` as CSS variables and use the variable names in templates, never raw hex values.

## D1. Design idea: "the deadline line"

LeakGuard is about **dates you must not miss**. The one memorable element is the **deadline line** at the top of the dashboard: a horizontal strip of the next 14 days where each active trial sits as a small marker (logo + amount) on its end day. Today is at the left edge. Days with a charge are clearly marked. **Everything else stays quiet, plain and disciplined.** Spend boldness only on that strip and on the amount you could be charged.

## D2. Colours (CSS variables in `static/css/leakguard.css`, loaded after Bootstrap)

| Name | Hex | Use |
|---|---|---|
| `--lg-ink` | `#16324F` | Main text, primary buttons, navbar text, deadline line |
| `--lg-paper` | `#F5F8FA` | Page background (cool, not cream) |
| `--lg-surface` | `#FFFFFF` | Panels, forms, the deadline strip |
| `--lg-rule` | `#D3DCE4` | Borders and dividers |
| `--lg-muted` | `#5B6B7A` | Secondary text (must pass 4.5:1 contrast on white) |
| `--lg-safe` | `#2E7D5B` | More than 7 days left |
| `--lg-soon` | `#A86A12` | 2 to 7 days left |
| `--lg-due` | `#B3261E` | 1 day or less / charge today |

Rules:
- Override Bootstrap with these variables (`--bs-primary`, `--bs-body-bg`, `--bs-body-color`, `--bs-border-color`, etc.). No other colours anywhere.
- **No gradients, no glow, no coloured page backgrounds, no dark mode** in this version.
- Urgency colours appear only on urgency (badges, the left edge of decision panels, markers on the deadline line), always **with a text label** ("Ends today", "2 days left", "12 days left").

## D3. Typography

- One family: **Atkinson Hyperlegible** (free, SIL Open Font License, designed for readability). Download the `.woff2` files (regular, bold, italic) and store them in `static/fonts/`; declare with `@font-face` and `font-display: swap`. Fall back to the system font stack. **Never load fonts from Google or a CDN.**
- Scale (rem, 16 px base): 0.875 small · 1 body · 1.25 card titles · 1.5 page titles · 2.25 the main charge amount. Line-height 1.5 for body, 1.2 for headings.
- Money and countdowns use `font-variant-numeric: tabular-nums` so numbers line up.
- **Sentence case everywhere.** No ALL CAPS labels, no small "eyebrow" labels above headings, no highlighting one word in a headline with a different colour or italics.
- Keep text blocks under about 70 characters wide.

## D4. Layout

Left-aligned throughout. One column on phones; on laptops the dashboard is a main column (about 2/3) and a side column (about 1/3).

```
+--------------------------------------------------------------+
| LeakGuard            Dashboard  Add a trial  Settings  [Log out] |
+--------------------------------------------------------------+
| You could be charged $26.98 and Rs 650 this week if you do nothing.   <- largest text on the page
| 2 trials need a decision.                    [Add a free trial] [Quick Add.....]
+--------------------------------------------------------------+
| DEADLINE LINE  today | . | . | Spotify $11.99 | . | . | Netflix $15.49 | ... (14 days)
+-----------------------------------------+--------------------+
| Needs a decision                        | Reminders          |
| |red| Spotify ends in 2 days             |  Next: Mon 8:00 AM |
|      $11.99/month unless you cancel      |  Last sent: ...    |
|      [Keep it] [Cancel it] [Remind me later]                  |
|                                         | Regular            |
| Active trials (list rows, not cards)    | subscriptions      |
|  logo  Canva Pro    12 days left  $14.99|  $48.20 / month    |
|  logo  ChatGPT Plus  5 days left  $20.00|  $578.40 / year    |
|                                         |  small chart       |
+-----------------------------------------+--------------------+
```

- **Not everything is a card.** Active trials and subscriptions are simple list rows separated by `--lg-rule` lines. Only decision panels and the deadline line sit on `--lg-surface` panels.
- Corner radius: 4 px on inputs and buttons, 8 px on panels. Shadows: none, or at most one subtle shadow on the deadline strip only.
- Decision panels: white background, 4 px left border in the urgency colour, no shadow.
- Spacing scale: 4, 8, 16, 24, 40 px. Generous space between sections, tight space inside rows.
- Service picker: plain tile grid (logo + name), 1 px rule border, focus ring clearly visible, selected tile gets an `--lg-ink` 2 px border.
- Navbar: white with a bottom rule, ink text, wordmark "LeakGuard" in bold Atkinson (no icon logo needed).

## D5. Motion

- No entrance animations, no hover lift or scale on cards, no animated counters.
- Allowed: the decision panel collapses smoothly after Keep/Cancel (shows what changed), and a short highlight on a newly added trial row. Respect `prefers-reduced-motion` (no motion at all then).

## D6. Words on screen

- Plain, specific, sentence case. "You could be charged $11.99" not "Pending conversion event".
- Buttons say exactly what happens: "Add trial", "Save changes", "Keep it", "Cancel it", "Remind me later", "Send due reminders now". The success message repeats the same verb ("Trial added", "Reminder snoozed").
- No arrows (→) on buttons or links, no emojis in the interface, no middle-dot lists ("A · B · C").
- Empty states tell the user what to do: "No trials yet. Add one before you forget it." with the button.
- Errors say what is wrong and how to fix it: "Pick an end date in the future." Never "Oops" or "Something went wrong".

## D7. Emails

- Same palette and font stack (system fonts in email; web fonts are unreliable in Gmail).
- Max width 560 px, white background, ink text, one primary button ("Open cancel guide") in `--lg-ink`, secondary links as plain underlined text.
- The first line states the fact: "Your Spotify trial ends Friday 7 Nov at 9:00 AM. You will be charged $11.99/month unless you cancel."
- Inline CSS only (Gmail strips `<style>` blocks partly). Always send the plain-text version too.

## D8. Admin pages

Same system, denser: tables with rule lines, status shown as text plus a small coloured dot. Worker status: "Running, last check 3 s ago" (safe colour) or "Stopped" (due colour). No decorative charts beyond what Phase 6 asks for.

## D9. Accessibility floor (required)

Contrast at least 4.5:1 for text; visible focus ring (2 px `--lg-ink` outline, offset 2 px) on every interactive element; every input has a `<label>`; colour is never the only signal; all pages usable with keyboard only; layout works at 360 px width.

## D10. Self-check before finishing any page

Open it at 360 px and 1280 px wide. Ask: does it use only the D2 colours and D3 font? Is the charge amount the most noticeable thing? Is anything decorative that could be removed? If yes, remove it.

---

# PART E – Skills and plugins to use

The user has these Claude Code plugins installed: Superpowers, Frontend Design, Design, Design Skills, Website Design, ui-ux-pro-max, design-taste-frontend (tasteskill), Data, Claude Code Setup, Claude Security. Use them as below.

## E1. Rules (most important)

1. **This spec is the plan and Part D is the design system.** If any skill suggests a different colour, font, layout, animation or tech (React, Tailwind, Next.js, shaders, stock photos, dark mode, gradients), **Part D and Part A win.** Use design skills to *check and improve* work within Part D, never to replace it.
2. **Never use `website-design:landing-page` or `design-taste-frontend` to restyle the app itself**; they are for marketing websites. The only exception is the public landing page in E4.
3. **Skip brainstorming.** The product is already designed. Do not run `superpowers:brainstorming` or ask design-direction questions; go straight to the phase.
4. Before finishing a phase, run the review skills listed for it and **fix what they find**, then report the fixes in a short list.
5. Do not let skills add new libraries, files outside A5, or out-of-scope features (A3).

## E2. Every phase

| When | Skill | Why |
|---|---|---|
| Start of phase | `superpowers:writing-plans` | Short plan of files and steps for this phase only, shown before coding |
| While coding logic | `superpowers:test-driven-development` | Write the test first for models, services, parser, reminder rules |
| Any error or failing test | `superpowers:systematic-debugging` | Find the cause before changing code |
| End of phase | `superpowers:requesting-code-review` | Review own diff against this spec |
| Before saying "done" | `superpowers:verification-before-completion` | Actually run `python manage.py test` and `check`, show the output |

## E3. Phase-specific skills

| Phase | Skills | How to use them |
|---|---|---|
| 1 Setup | `website-design:web-design-system` | If `DESIGN.md` already exists in the project root, **use it as is**. If not, write it **copied from Part D** (colours with roles, type scale, spacing, radius, components). Do not choose a new direction or use UXKIN |
| 1 Setup | `design-skills:design-systems` | Turn DESIGN.md into the CSS variables and the `/styleguide/` page |
| 1 Setup (after it works) | `claude-code-setup:claude-automation-recommender` | Suggest hooks/settings for this repo (for example run tests before commit). Show suggestions, apply only what I approve |
| 2 Service picker | `ui-ux-pro-max` | Review the picker grid, search and keyboard use against Part D |
| 3 Add trial | `design-skills:ux-writing` or `design:ux-copy` | Labels, help text, errors, empty states (Part D6 rules) |
| 3 Add trial | `design-skills:interaction-design` | Form states: default, focus, error, success, length shortcuts |
| 4 Reminders | `design:ux-copy` | Email subject lines and body text |
| 5 Dashboard | `frontend-design:frontend-design` | Build the deadline line (D1) and dashboard within Part D |
| 5 Dashboard | `design:design-critique` + `design-skills:design-critique` | Critique the dashboard: is "Am I about to be charged?" answered in 3 seconds? Fix hierarchy issues |
| 6 Admin | `data:data-visualization` | Only for the small Chart.js charts: right chart type, labelled axes, Part D colours |
| 7 Demo + landing page | `anthropic-skills:design-taste-frontend` | **Only for the public landing page** (`/`, logged out): use its anti-slop checks (copy, spacing, one section per screen). **Ignore** its shaders, 3D, stock photos and framework parts. Show a real screenshot of the LeakGuard dashboard instead of photos |
| 7 Demo + landing page | `website-design:web-review` | Review the landing page and fix the top issues |
| 7 Final | `design:accessibility-review` or `design-skills:accessibility-audit` | WCAG 2.1 AA check on all main pages (D9) and fix issues |
| 7 Final | `claude-security:claude-security` | Security scan of the whole repo; fix high and medium findings; explain the rest |
| 7 Final | `design:design-handoff` | Not needed for coding; optional for writing the report's design section |

Not used for building: Data plugin SQL skills (Django ORM is used), Vercel, Supabase, and other unrelated plugins.

## E4. Public landing page (add in Phase 7)

Logged-out home page `/`: one-line pitch as the heading ("Get reminded before a free trial charges you"), one plain sentence under it, buttons "Create free account" and "Log in", a real screenshot of the dashboard with the deadline line, three short facts (no bank connection, email and calendar reminders, free), and a footer with the privacy note and the logo disclaimer. Follows Part D exactly. Logged-in users go straight to the dashboard.

---

# PART C – Definition of done (final check)

- `python manage.py test` passes with no failures.
- `python manage.py check --deploy` warnings reviewed (HTTPS ones are expected locally).
- No secrets in Git (`git log -p | grep -i password` shows nothing real).
- Every user-data view filters by the logged-in user.
- Admin sees aggregates only; `Subscription` not in Django admin.
- Accessibility review and Claude Security scan done, with high and medium issues fixed.
- Every page passes the Part D10 self-check at 360 px and 1280 px.
- Both live demo emails arrive in the Gmail inbox (not spam) in a full rehearsal.
- README explains setup, `.env`, seeding, running the worker and demo day.
