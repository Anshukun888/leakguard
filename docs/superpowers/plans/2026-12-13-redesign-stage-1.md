# LeakGuard redesign, stage 1: design system v2

**Goal:** a new design system (tokens, components, icons, deadline line) shown on `/styleguide/`, without changing any other page yet.

**Architecture:** New pages load `tokens.css` and `components.css` and no Bootstrap. Old pages keep `leakguard.css` and Bootstrap until their own stage moves them, so every page works at every moment. The old files are deleted in stage 5.

**Tech stack:** Django 5.2 templates, plain CSS, small vanilla JavaScript. No build step.

**Spec:** `REDESIGN.md` (visual decisions), `LEAKGUARD_SPEC.md` (everything else).

## Audit of the current pages (worst first)

Screenshots: `docs/screenshots/before/` (390, 1280 and 1440 px).

1. The dashboard's main message is plain text on the page background. The amount at risk has the same weight as the words around it.
2. Everything is one navy on pale grey. Buttons, headings, links, chart bars and lines all look equally important.
3. The admin overview has no headline numbers. Its figures are 14 px text in rows, the size of a table cell.
4. The default Bootstrap shapes show everywhere: outline buttons, plain navbar, full-width inputs, default date pickers.
5. No depth. White boxes with a 1 px line on grey, with the same radius and border on every one.
6. Decision cards are stacked full width with their right half empty, so three trials take a whole screen.
7. The landing page is static and shows no product moment. Its sections are text next to a box.
8. The deadline line hides names ("YouTube ...") and cannot be clicked or hovered.
9. The menu is a row of text links, without icons or a clear current page. The phone menu is a "Menu" button.
10. Admin charts use two y-axes, dark solid bars, axis titles everywhere and no tooltips in our style.
11. Logos have no common frame: circles, bare marks and letters of different visual size sit next to each other.
12. Underlined headings and links everywhere read as an unstyled page.
13. The add-trial form is a bare column on an empty page. Nothing shows what the choice leads to.
14. Login repeats the timeline as wallpaper, in the three alarm colours and with a green button used nowhere else.
15. On phones the pages are very long (admin: 5,000 px). The most useful part is not on the first screen.

## Global constraints

- Server-rendered, no React, no build step, no CDN, no new Python packages.
- Text at least 4.5:1 contrast, control borders and status dots at least 3:1.
- Type scale 12/14/16/20/24/32/48/64. Radius 6/12/20. Motion 150/250/400/700 ms with `cubic-bezier(.2,.8,.2,1)`.
- Sentence case, no emoji, no arrows in buttons, tabular figures for all numbers and dates.
- Do not commit. The owner reviews and commits.

## Review focus

- Several trials on the same day: their flags stack and stay readable.
- A trial on the last days of the line: its flag opens to the left and is not cut off.
- A sparkline where every value is the same, or with one value: a flat line, no division by zero.
- A ring with no trials: empty, no division by zero.
- A very long custom name: cut with an ellipsis, with the full name in the pop-up.

## Tasks

### Task 1: Template tags
Files: `core/templatetags/ui.py`, `templates/components/icon.html`, `sparkline.html`, `ring.html`, `core/test_ui.py`.
Produces: `{% icon name label="" %}`, `{% sparkline values label %}`, `{% ring done total %}`.

### Task 2: Deadline line
Files: `subscriptions/deadline.py`, `templates/components/deadline.html`, `subscriptions/test_deadline.py`.
Produces: `deadline(trials, days=30) -> {"days", "flags", "lanes", "week_amounts", "week_count"}`.

### Task 3: Tokens, fonts, icons, components, behaviour
Files: `static/css/tokens.css`, `static/css/components.css`, `static/js/ui.js`, `static/fonts/`, `static/icons/`, `templates/layout.html`.

### Task 4: Style guide
Files: `templates/core/styleguide.html`, `core/styleguide.py`, `static/css/pages/styleguide.css`, `static/js/styleguide.js`, `DESIGN.md`.
Check: no console errors, no sideways scroll at 390/1280/1440 px, keyboard pass, contrast pass, full test suite.

## Later stages

2. User dashboard, add trial, detail, settings, login. 3. Admin shell and analytics. 4. Landing page. 5. Emails, clean-up (delete Bootstrap, `leakguard.css`, `admin.css`, Atkinson), final checks.
