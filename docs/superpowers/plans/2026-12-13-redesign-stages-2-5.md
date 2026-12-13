# LeakGuard redesign, stages 2 to 5

**Goal:** move every page and email to design system v2, then delete the old one.

**Spec:** `REDESIGN.md` sections 2 to 5, with the rules of `DESIGN.md`. Global constraints are the same as in the stage 1 plan. The owner approved Instrument Sans and the motion on 2026-12-13. Do not commit.

## Decisions the brief leaves open

- **What the ring counts:** the trials that end in the next 30 days, the same days as the deadline line. Decided means the user kept or cancelled it.
- **"Cancel it" does not mark a trial as cancelled.** LeakGuard cannot cancel for the user, so the button opens the cancel steps in a dialog. "I have cancelled" in that dialog changes the state.
- **A snoozed trial leaves "Needs a decision"** until its reminder goes out. It stays in the table and in the amount at risk.
- **Money in different currencies is never added.** The donut uses the currency with the most subscriptions.
- **"You avoided"** counts trials that were cancelled before they ended.
- **Decisions without a reload:** the buttons are normal forms. `ui.js` sends them with `Accept: application/json`, and the same view then answers with the message and the new HTML of each dashboard part. Without JavaScript the page reloads as before.

## Stage 2: user pages
1. `subscriptions/dashboard.py`: hero, ring, decisions, avoided amounts, categories, next 5 reminders. Tests in `test_dashboard.py`.
2. `subscriptions/views.py`: JSON answers, reminder preview, pages for trials, subscriptions and calendar. `subscriptions/month.py` builds the calendar.
3. `templates/base.html`: shell with sidebar (users) or top bar (public). Pages move one by one.
4. Add trial, detail, cancel guide, settings, profile, login, sign up, feedback, privacy, error pages.

## Stage 3: admin
1. `adminpanel/analytics.py`: periods (today, 7, 30 days, 12 months), granularity, KPIs with sparklines, activity feed, JSON.
2. `templates/adminpanel/base.html`: dark shell, search. `static/js/analytics.js`: charts.
3. Every list, form and confirm page.

## Stage 4: landing page
Hero scene, research numbers, how it works, bento, privacy comparison, questions, closing part.

## Stage 5
Emails, clean-up of Bootstrap and the old CSS, all checks, after screenshots, README.

## Review focus
- The last decision is made: the decision row disappears and the hero says so.
- Two tabs: a trial that was already decided in the other tab still gives a clear answer.
- Session expired during a background request: the browser goes to the login page, no silent failure.
- A user without a name, and a very long custom name.
- A month without events, and a renewal on the 31st in a short month.
