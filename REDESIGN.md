# LeakGuard – Premium redesign brief (landing page, user dashboard, admin analytics)

Read LEAKGUARD_SPEC.md first for what the product does. **This brief replaces Part D of the spec and the old DESIGN.md for all visual decisions.** Where they disagree (motion, typography, depth, layout, Bootstrap look), this file wins. Everything in Part A (Django, SQLite, server-rendered templates, privacy, no React, no build step) still applies.

The current UI looks cheap: default Bootstrap components, flat white boxes, weak hierarchy, tiny charts, no motion, generic copy. The target is a product that looks like it could ship next to Linear, Stripe Dashboard, Vercel and Mercury: precise, confident, calm, expensive. Not a student template.

---

## 0. How to work (follow exactly)

1. **Audit first.** Start the server, take screenshots of the current landing page, user dashboard, add-trial flow and admin pages at 390 px, 1280 px and 1440 px. List the 15 biggest visual problems, worst first.
2. **Skills to use:**
   - `anthropic-skills:ui-ux-pro-max` – run its search for a **fintech / personal-finance SaaS** product: get palette, font pairing, dashboard patterns, chart guidance and UX rules. Use it to build the design system (Stage 1) and to review every stage.
   - `anthropic-skills:design-taste-frontend` (tasteskill) – use it for the **landing page** (Stage 4) and use its anti-slop rules and its checker / finish gate in a real browser on **every** page you change. Ignore only the parts that need React, Tailwind, Next.js or a framework (this is Django templates + plain CSS + small vanilla JS). Its shader effects are not allowed here.
   - `frontend-design:frontend-design` – for building each screen.
   - `data:data-visualization` – for every chart.
   - `design:design-critique` and `design:accessibility-review` – at the end of each stage; fix what they find.
   - `superpowers:writing-plans` at the start, `superpowers:verification-before-completion` before saying anything is done.
3. **Screenshot loop.** After building each screen, screenshot it at 390 / 1280 / 1440 px, look at the screenshots, critique them honestly against this brief, fix, and screenshot again. Do at least two rounds per screen. Use Playwright as a dev-only tool (do not add it to requirements.txt).
4. **One checkpoint:** after Stage 1, show me the screenshots of the new `/styleguide/` page and wait for my OK before Stage 2. After that, do Stages 2–5 without stopping.
5. Do not break any feature or test. Run the full test suite at the end of every stage.

---

## 1. Stage 1 – Design system v2 (write `DESIGN.md` v2 + `static/css/`)

### Direction: "Precision instrument for your money"
LeakGuard watches deadlines so you don't have to. It should feel like a calm, precise instrument: exact dates, exact amounts, clear status. Trust comes from precision, not decoration. The signature element is still the **deadline line** (a timeline of the next 14–30 days with each trial sitting on its end day), and it appears on the landing hero, the user dashboard and in the admin analytics.

### Rules for the system (use ui-ux-pro-max to pick exact values, then write them into DESIGN.md v2)
- **Colour:** one deep, confident brand base (ink navy or deep teal family), a cool off-white app background, true white surfaces, a refined neutral grey scale (9 steps), one accent for primary actions, and the three status colours (safe / soon / due) tuned to be calm, not traffic-light bright. Also a **dark surface** variant used for the landing hero and the admin sidebar. All text at least 4.5:1 contrast. Write every colour as a CSS variable with its role.
- **Banned colour clichés:** purple-to-blue gradients, cream background with terracotta accent, near-black with neon green, rainbow chart palettes.
- **Typography:** pick a pairing from ui-ux-pro-max suited to fintech (for example a geometric/grotesk sans for headings and UI, with tabular figures for numbers). Self-host the `.woff2` files in `static/fonts/` (no Google Fonts link). Define a real type scale (12/14/16/20/24/32/48/64), weights, letter-spacing for large headings (slightly negative), and `font-variant-numeric: tabular-nums` for every number, amount, date and countdown.
- **Big numbers are the hero of every dashboard:** KPI values large (32–40 px), labels small and muted, change indicators (+12% vs last week) with an arrow icon and status colour.
- **Depth:** a proper elevation scale (0, 1, 2, 3): hairline borders plus soft, layered shadows (not one grey `rgba(0,0,0,.1)` shadow on everything). Radius scale: 6 px controls, 12 px panels, 20 px for large landing elements; not the same radius everywhere.
- **Spacing:** 4-px based scale; generous outer padding, tight inner rhythm. Consistent 24 px gutters on dashboards.
- **Icons:** one consistent stroke icon set (Lucide or Tabler SVG files saved locally in `static/icons/`, used via `{% include %}` or an SVG sprite). No emoji in the UI.
- **Components (build all on `/styleguide/`):** buttons (primary, secondary, ghost, destructive; sizes; loading state), inputs with labels/help/error, select, segmented control (used for Weekly / Monthly), tabs, badges and status pills (text + dot), KPI tile with sparkline, table (sticky header, zebra-free, row hover, right-aligned numbers), empty state, toast, modal/confirm dialog, sidebar nav, top bar, avatar/initials, service logo with fallback, progress/countdown ring, the deadline line component, skeleton loading state.
- **Stop looking like Bootstrap.** Keep Bootstrap only for the grid and utilities if useful, but restyle or replace every visible component with the new system. No default Bootstrap blue, no default `.card` look, no default navbar.
- **Motion system:** durations 150 / 250 / 400 / 700 ms, one easing curve (e.g. `cubic-bezier(.2,.8,.2,1)`), defined as CSS variables. Everything respects `prefers-reduced-motion` (no movement, instant states).
- **Copy rules (keep):** plain sentence case, specific numbers, buttons say what happens, no "Unlock", "Supercharge", "Seamless", no fake testimonials, no fake logos of companies "using" LeakGuard.

Deliver: `DESIGN.md` v2, `static/css/tokens.css`, `static/css/components.css`, `static/css/pages/*.css`, updated `/styleguide/`. **Stop and show me screenshots.**

---

## 2. Stage 2 – User dashboard (the main product screen)

Goal: in 3 seconds the user knows **"Am I about to be charged, how much, and what should I do?"**

Layout (desktop): left sidebar (logo, Dashboard, Trials, Subscriptions, Calendar, Settings; user menu at bottom) + main area. Mobile: top bar + bottom tab bar.

Main area, top to bottom:
1. **Greeting bar:** "Good evening, Anshu" + today's date, primary button "Add a free trial", Quick Add input with a keyboard hint (press `/` to focus).
2. **Protection hero panel** (the most important element, dark or brand surface): big sentence "You could be charged **$26.98** and **Rs 650** in the next 7 days." Under it: "2 trials need a decision" with a button "Review now". Right side: a small ring showing how many trials are protected (decided) vs undecided.
3. **Deadline line** (full width): next 30 days, today marked, each trial as a logo chip on its end day with the amount; colour by urgency; hover/focus shows a tooltip (service, end time, amount, "Decide" button). Scrolls horizontally on mobile with snap.
4. **Needs a decision:** decision cards in a row (most urgent first): logo, name, live countdown ("1 day 4 h left", updates every minute with JS), amount, three actions (Keep it / Cancel it / Remind me later). Clicking an action animates the card out and updates the hero numbers without a full reload (fetch + small JSON view, with a normal POST fallback).
5. **Two columns:**
   - Left (wide): **Active trials table** with logo, name, ends, countdown pill, amount, status, row actions menu.
   - Right: **Upcoming reminders** timeline (next 5, with type and time) and **Your money** panel: monthly and yearly totals per currency, a small donut by category, and "You avoided $X in charges so far" (sum of cancelled-before-charge trials).
6. **Empty state** for new users: an illustrated (SVG, on-brand, simple) panel with "Add your first free trial" and three example service logos to pick from.

Polish: skeletons on async parts, toasts on actions ("Spotify marked as cancelled"), keyboard focus visible everywhere, numbers animate briefly when they change (count transition 400 ms, reduced-motion = instant).

Also restyle: add-trial flow (service picker as a polished command-palette style grid with search, then a clean form with the length shortcuts as a segmented control and a live preview "We'll remind you on…"), trial detail page, settings page, login/sign-up pages (split layout with the brand panel showing the deadline line).

---

## 3. Stage 3 – Admin analytics dashboard (a proper dashboard)

Admin is staff-only, manages the system, and **never** sees individual users' trials (counts and totals only). Keep all existing admin CRUD pages and logic; this stage redesigns the admin shell and builds the analytics home.

**Admin shell:** dark left sidebar (sections: Overview, Users, Services, Categories, Cancel guides, Reminders, Email log, Feedback, Settings, Audit log), top bar with page title, global search (users by email, services by name), period control, and admin avatar. Content on the light app background.

**Analytics home (`/manage/`):**
- **Header:** title "Overview", segmented control **Today / 7 days / 30 days / 12 months**, granularity switch **Weekly / Monthly** for the charts, date-range picker, "Export CSV" button, "Last updated 2 min ago".
- **KPI strip (6 tiles):** New users, Active users, Trials added, Cancelled before charge (%), Reminder delivery rate (%), Failed reminders. Each tile: big number, change vs previous period (arrow + colour + "vs previous 7 days"), and a sparkline of the period.
- **Main chart (full width, tall):** Users growth: bars for new users per week/month + line for total users, with hover tooltip, gridlines very faint, formatted axes.
- **Row of two:**
  - **Trial outcomes** stacked bars per week/month (cancelled before charge / kept / ended with no decision) + the success rate line. This is the product's success measure; title it "Trials decided before the charge".
  - **Reminder delivery**: sent vs failed per week/month + delivery rate, and a live worker status pill ("Worker running · last check 3 s ago" / "Stopped").
- **Row of three:**
  - **Top services** (horizontal bars with logos, count of trials added).
  - **Trials by category** (donut with centre total + legend with %).
  - **Money users were warned about** per currency (big numbers + small bar per month).
- **Activity feed:** recent system events (new signups count per day, failed emails, guides needing review, admin actions from the audit log), each with an icon and relative time.
- **Health row:** cancel guides needing review (count + link), failed reminders (count + Retry all), custom services users typed most (counts + "Add to catalog").

Charts: Chart.js (local file), custom-styled to the design system: brand colours from tokens, rounded bar tops, faint gridlines, no chart borders, custom HTML tooltips, legends as clickable pills, responsive, animated on first load only (600 ms), "View as table" toggle under each chart for accessibility. Data comes from aggregate queries in `adminpanel/analytics.py` (TruncWeek / TruncMonth, Asia/Kathmandu, weeks start Sunday) returned as JSON via `json_script`; switching period re-fetches JSON without a full page reload. Page loads under 1 second.

Also restyle all admin CRUD pages with the new shell: polished data tables (search, filters as chips, pagination, row actions menu, bulk select where useful), side-panel or modal forms, confirm dialogs for destructive actions, toasts, empty states.

If there is not enough data, create/update `seed_analytics` (12 months of realistic demo history, demo emails @demo.leakguard.local, `--clear` option) so the dashboard looks real.

---

## 4. Stage 4 – Landing page (with animation)

Use `anthropic-skills:design-taste-frontend` as the main guide here, plus ui-ux-pro-max for landing patterns. Logged-out `/` only; logged-in users go to their dashboard (staff to `/manage/`).

**Sections (one idea per screen):**
1. **Nav:** wordmark, links (How it works, Features, Privacy, FAQ), "Log in", primary "Create free account". Becomes solid with a hairline border after scrolling.
2. **Hero (dark brand surface):**
   - Headline (large, tight tracking), for example: "Cancel before the charge, not after." Sub line: "LeakGuard reminds you before every free trial ends. No bank connection. Free."
   - Buttons: "Create free account" and "See how it works".
   - **Hero animation (the signature moment):** a live, built-in-HTML/CSS/SVG product scene, not a screenshot: the deadline line draws itself from left to right, service logo chips (Netflix, Spotify, ChatGPT, Canva) drop onto their end days, the "today" marker moves, an email notification card slides in ("Your Spotify trial ends in 3 days · $11.99"), then a cursor clicks "Cancel it" and the chip turns to a "Cancelled · $11.99 saved" state, and a counter "Saved this month" ticks up. Loops gently every ~10 s; pauses when off-screen and when the tab is hidden.
3. **The problem, with real numbers:** three large statistics from the spec's research (with source names and years under each), counted up once when they scroll into view.
4. **How it works (a real sequence, so numbered steps are fine):** 1 Add a trial in 10 seconds (animated mini service picker), 2 Get reminded 3 days, 1 day and on the day (animated email stack), 3 Decide: keep or cancel (animated decision card). Use a sticky scroll section on desktop: the left column text changes step by step while the right visual updates; stacked on mobile.
5. **Features grid (bento layout, varied tile sizes, not identical cards):** Deadline line, Gmail + calendar reminders, Quick Add, Cancel guides, Works on any device, Privacy first. Each tile has a small live UI fragment, not stock icons.
6. **Privacy section:** "We never ask for your bank login." with a simple comparison: LeakGuard vs bank-linked apps (bank access, cost, platform, trial reminders) using honest facts from the spec.
7. **FAQ** (accordion, accessible).
8. **Final call to action** on the brand surface + footer (privacy note, logo disclaimer, college project credit: "Built by Anshu Kunwar").

**Animation rules:** one orchestrated hero moment + two or three scroll moments (stats count-up, how-it-works steps, bento tiles that animate their UI fragment when visible). No fade-up on every section, no parallax spam. Use CSS animations/transitions and IntersectionObserver; if you need a timeline library, you may use **GSAP + ScrollTrigger downloaded into `static/vendor/`** (no CDN). 60 fps (animate only transform and opacity), `prefers-reduced-motion` shows the final static state. No layout shift.

**Quality bar:** Lighthouse on the landing page: Performance ≥ 90, Accessibility ≥ 95 (run it via Playwright/Chrome if available, otherwise check manually). Works offline (all assets local).

---

## 5. Stage 5 – Final QA and finish gate

- Run the design-taste-frontend checker / finish gate and ui-ux-pro-max review on: landing, login, user dashboard, add trial, admin analytics, one admin CRUD page. Fix everything they flag that does not conflict with this brief.
- Screenshot every main page at 390 / 1280 / 1440 px and look at them. No overflow, no cut-off text, no misaligned edges, no default Bootstrap look left anywhere.
- Keyboard-only pass and contrast pass (`design:accessibility-review`).
- Reminder emails restyled to match (table-based HTML, inline CSS, system fonts, brand header bar, big amount, one primary button, plain-text version kept).
- `DEBUG=False` check: static files, fonts, icons and animations all load through WhiteNoise.
- `python manage.py makemigrations --check`, `check`, and the **full test suite** pass; show the output.
- Report: what changed per page, before/after screenshots saved in `docs/screenshots/`, new files, and anything you could not do. **Do not commit**; I will review and commit.
