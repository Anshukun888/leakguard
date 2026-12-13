# LeakGuard design system

Source of truth for every page and email. Copied from Part D of LEAKGUARD_SPEC.md. Tokens live in `static/css/leakguard.css`; templates use class names or variables, never raw hex values. Live examples: `/styleguide/` (staff only).

## D1. Design idea: "the deadline line"

LeakGuard is about **dates you must not miss**. The one memorable element is the **deadline line** at the top of the dashboard: a horizontal strip of the next 14 days where each active trial sits as a small marker (logo + amount) on its end day. Today is at the left edge. Days with a charge are clearly marked. **Everything else stays quiet, plain and disciplined.** Spend boldness only on that strip and on the amount you could be charged.

## D2. Colours (CSS variables in `static/css/leakguard.css`, loaded after Bootstrap)

| Name | Hex | Use |
|---|---|---|
| `--lg-ink` | `#16324F` | Main text, primary buttons, navbar text, deadline line |
| `--lg-ink-deep` | `#0B1F33` | End of the ink gradient, hover on filled buttons |
| `--lg-paper` | `#F5F8FA` | Page background (cool, not cream) |
| `--lg-surface` | `#FFFFFF` | Panels, forms, the deadline strip |
| `--lg-rule` | `#D3DCE4` | Borders and dividers |
| `--lg-muted` | `#5B6B7A` | Secondary text (must pass 4.5:1 contrast on white) |
| `--lg-safe` | `#2E7D5B` | More than 7 days left |
| `--lg-soon` | `#A86A12` | 2 to 7 days left |
| `--lg-due` | `#B3261E` | 1 day or less / charge today |

Rules:
- Override Bootstrap with these variables (`--bs-primary`, `--bs-body-bg`, `--bs-body-color`, `--bs-border-color`, etc.). No other colours anywhere.
- One gradient only: ink areas go from `--lg-ink` to `--lg-ink-deep`. No glow, no other coloured page backgrounds, no dark mode in this version.
- Urgency colours appear only on urgency (badges, the left edge of decision panels, markers on the deadline line), always **with a text label** ("Ends today", "2 days left", "12 days left").

## D3. Typography

- One family: **Atkinson Hyperlegible** (free, SIL Open Font License, designed for readability). Download the `.woff2` files (regular, bold, italic) and store them in `static/fonts/`; declare with `@font-face` and `font-display: swap`. Fall back to the system font stack. **Never load fonts from Google or a CDN.**
- Scale (rem, 16 px base): 0.875 small · 1 body · 1.25 card titles · 1.5 page titles · 2.25 the main charge amount and 3.75 the landing page heading only. Line-height 1.5 for body, 1.2 for headings.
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
- Corner radius: 8 px on inputs and buttons, 12 px on panels. Shadows: `--lg-shadow` on panels, `--lg-shadow-raised` for the one main thing on a page. Both are ink, never black or coloured.
- Decision panels: white background, 4 px left border in the urgency colour, soft shadow.
- Spacing scale: 4, 8, 16, 24, 40 px. Generous space between sections, tight space inside rows.
- Service picker: plain tile grid (logo + name), 1 px rule border, focus ring clearly visible, selected tile gets an `--lg-ink` 2 px border.
- Navbar: white, stays at the top, bottom rule, ink text, the icon (`static/img/icon.svg`) and the wordmark "LeakGuard" in bold Atkinson.

## D5. Motion

Changed at the owner's request: the first version allowed no entrance animation. All movement is in `static/css/motion.css` and `static/js/motion.js`.

- **Landing page:** on load the words rise, then the example, and its deadline line draws from left to right while each trial drops onto its day. The email plan, the cancel steps and the service tiles play once when they come into view. Other sections do not move.
- **Analytics:** the numbers count up and the panels rise on load. Each chart grows when it comes into view. This happens once.
- **Everywhere:** pages fade into each other (180 ms), buttons press in a little, and service tiles that are links lift 2px. Only things that can be clicked react to the pointer.
- **Dashboard and forms:** nothing enters, because people open these to act quickly.
- Every animation ends in the normal place and nothing loops. With `prefers-reduced-motion` nothing moves, and without JavaScript nothing is hidden.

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

## Tokens in code

| Group | Variables |
|---|---|
| Colour | `--lg-ink`, `--lg-paper`, `--lg-surface`, `--lg-rule`, `--lg-muted`, `--lg-safe`, `--lg-soon`, `--lg-due` |
| Type | `--lg-text-small` 0.875rem, `--lg-text-body` 1rem, `--lg-text-card` 1.25rem, `--lg-text-page` 1.5rem, `--lg-text-charge` 2.25rem, `--lg-text-hero` 3.75rem |
| Spacing | `--lg-space-1` 4px, `--lg-space-2` 8px, `--lg-space-3` 16px, `--lg-space-4` 24px, `--lg-space-5` 40px, `--lg-space-6` 72px (landing page sections only) |
| Radius | `--lg-radius-control` 8px, `--lg-radius-panel` 12px |
| Depth | `--lg-shadow`, `--lg-shadow-raised` |
| Motion | `--lg-ease` |

## Component rules

- **Urgency badge** (`.lg-badge` + `.lg-badge-safe`, `-soon` or `-due`): ink text with a coloured dot and border. The text is ink because `--lg-soon` is only 4.4:1 on white, below the 4.5:1 that D9 requires for text.
- **Decision panel** (`.lg-decision` + `-safe`, `-soon` or `-due`): white, 12px radius, 4px left border in the urgency colour, soft shadow.
- **Deadline line** (`.lg-line`): 14 equal days from today on a white panel. A 2px ink line runs under the markers (logo, name, amount). A day with a charge has a 6px line in the urgency colour and a bold date. It scrolls sideways on phones. Screen readers get a text list.
- **Charge headline** (`.lg-headline`): the largest text on the dashboard, 2.25rem from 768px and 1.5rem on phones.
- **Ink area** (`.lg-ink`): solid `--lg-ink` with white text, only at the top and bottom of the landing page and behind the login and sign up box. Added at the owner's request, as the one exception to "no coloured page backgrounds". Buttons swap colours there, and the focus ring is white.
- **Landing page sections** (`.lg-band`, `.lg-band-surface`): full width. The heading is `.lg-hero-title`, 3.75rem from 768px. Section headings are `.lg-band-title`, 2.25rem from 768px.
- **Dashboard top** (`.lg-top`): the charge headline and the add buttons on an ink area, so the amount is the first thing people see. Lists use `.lg-list-panel` and the side column `.lg-panel`.
- **Steps** (`.lg-steps`): numbers in filled ink circles, with a rule line between the steps.
- **Email plan** (`.lg-plan`): the four emails with a 6px line in the urgency colour, like the deadline line. Next to the example email it is one column, with the line on the left.
- **Login and sign up** (`.lg-auth-box`, `.lg-auth-card`): one white box, 26rem wide, in the middle of an ink page. The email form comes first, then "or" and the Google button. A second small box links to the other page. The box has an 8px strip in the three urgency colours, the main button is `--lg-safe` green, and from 768px the page behind shows rows of the deadline line (`static/img/login-lines.svg`). These two pages are the only place where urgency colours are decoration. The only pages that are centred and not left-aligned.
- **Landing page example** (`core/landing.py`, `.lg-example`, `.lg-mail`, `.lg-guide`): the deadline line, one email and one cancel guide, made with the app's own code, catalog and today's date. The same trial (Netflix) is in all three. It says that it is an example. Keep the words in `.lg-mail` the same as `trial_reminder.html`. Nothing in the email can be clicked. `static/img/dashboard.png` is only the picture for shared links.
- **Buttons**: `.btn-primary` is filled ink, `.btn-outline-primary` is white with an ink border. Hover makes the fill darker, or light on a white button. There is no red button, because red means urgency only.
- **Form fields**: label above, help text below. Borders use `--lg-muted`, because `--lg-rule` is too faint to mark a control. An error gets a 2px ink border and a bold message, not an urgency colour.
- **Service tile** (`.lg-tile` in `.lg-tiles`): logo and name, 1px rule border, 2 columns on phones and 4 from 768px. The chosen tile gets a 2px ink border.
- **Service logo** (`{% service_logo service %}`): the logo file, or a circle in the brand colour with the first letter. These and the Google logo on the "Continue with Google" button are the only brand colours allowed.
- **Category filter**: `.btn-outline-primary` with `aria-pressed`. The pressed one is filled ink.
- **Admin table** (`.lg-table` in `.table-responsive`): small text, rule lines. It scrolls sideways on phones. In `/manage/` it scrolls inside its own box, at most 75% of the screen high, with the header fixed at the top. There the box is a white panel.
- **Admin menu** (`.lg-admin`, `.lg-admin-menu` in `static/css/admin.css`): a white panel, 12rem wide on the left from 992px, grouped. It stays in view while the page scrolls. The current page has a 4px ink line, a paper background and bold text. On smaller screens it folds in behind the "Admin menu" button.
- **Admin panel** (`.lg-admin-panel`): white, 1px rule border, 12px radius, soft shadow. Groups of numbers, charts and tables sit on panels, because these pages are dense. Admin pages are up to 1560px wide.
- **Needs attention** (`templates/adminpanel/_attention.html`, `services.attention()`): the first thing on the analytics page. Only things staff can act on now, each with a button. A red dot means reminders are at risk.
- **Confirm page** (`templates/adminpanel/confirm.html`): a question as the heading, one sentence on what happens, a filled button named after the action, and "Go back".
- **Analytics charts** (`templates/adminpanel/_chart.html`, `static/js/analytics.js`): bars in ink. Trial outcomes are stacked: cancelled in time in safe green at the bottom, kept in ink, no decision in due red with white stripes, so the parts also differ without colour. A line (total users, delivery rate) is `--lg-soon` with its own labelled axis on the right. Every chart has "View as table" under it. The outcome chart is the largest.
- **Header for staff**: only the name and "Log out". All links are in the admin menu.
- **Status** (`.lg-status` + `-sent`, `-running`, `-failed` or `-stopped`): a word with a small dot. Safe green means it works, due red means it needs attention, any other status is grey.
- **Focus**: 2px ink outline, 2px offset, on every interactive element.
