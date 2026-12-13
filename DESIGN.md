# LeakGuard design system, version 2

The source of truth for how every page looks, moves and reads. It replaces version 1 and Part D of `LEAKGUARD_SPEC.md`. The brief behind it is `REDESIGN.md`. Every part can be seen and tried on `/styleguide/` (staff only).

**Files.** Every page extends `templates/layout.html`, which loads `tokens.css` and `components.css`. Each area adds one file from `static/css/pages/`: `app.css` (users), `auth.css` (log in), `admin.css` (staff), `landing.css` (the public page). There is no Bootstrap.

## 1. Idea: a precision instrument for your money

LeakGuard watches deadlines so you do not have to. It should feel like a measuring instrument: exact dates, exact amounts, clear status. Trust comes from precision, not from decoration.

- **The deadline line is the signature.** It is a ruler of days with a flag for each trial. It appears in the landing hero, on the user dashboard and in the admin analytics. The logo mark is one flag of it.
- **One loud thing on each screen.** Usually the sentence with the money. Everything else stays quiet.
- **Numbers come first.** Key values are large, their labels small and muted.

## 2. Colour

All values are in `static/css/tokens.css`, the only file with raw colours. Components use role names, never the scale.

| Role | Light | Dark surface | Use |
|---|---|---|---|
| `--app` | `#F4F7F8` | `#05202A` | Page background |
| `--surface` | `#FFFFFF` | `#0A2C37` | Panels, fields |
| `--surface-raised` | `#FFFFFF` | `#123B48` | Flags, pop-ups, secondary buttons |
| `--surface-sunken` | `#EAEFF1` | `#05202A` | Segmented control, badges, skeletons |
| `--text` | `#0E1A1F` | `#FFFFFF` | Main text |
| `--text-soft` | `#36444A` | `#D5E2E6` | Explanations |
| `--text-muted` | `#5C6A71` | `#A9C0C8` | Labels, help text |
| `--line`, `--line-strong` | `#DCE3E6`, `#C3CDD1` | `#1D4754`, `#2F5C6A` | Dividers, secondary button edge |
| `--line-control` | `#7E8C92` | `#6D8E99` | Field borders, the ruler (3:1 or more) |
| `--accent` | `#00687C` | `#FFFFFF` | Main action, links, current item |
| `--focus` | `#00687C` | `#7CCBDA` | Focus ring |

**Petrol** is the brand: `--petrol-950` to `--petrol-50`. The **neutrals** are white and 9 steps (`--grey-50` to `--grey-900`) with a little petrol in them.

**Dark surface:** add the class `lg-dark`. It gives the role names their dark values, so the same components work inside it. Use it for the landing hero, the protection panel, the admin sidebar and toasts. It is not a dark mode.

**Status** has three parts each: text, mark (dots and lines) and tint.

| Status | Text | Mark | Tint | Means |
|---|---|---|---|---|
| safe | `#1E6B3A` | `#2F8F52` | `#E7F3EB` | More than 7 days left, or it worked |
| soon | `#8A5200` | `#C07A0C` | `#FBF1DF` | 2 to 7 days left |
| due | `#A8242F` | `#CF3F48` | `#FBEBEC` | 1 day or less, or it failed |

- Status colours never decorate, and always come with words.
- `--danger` is only for buttons that delete. "Cancel it" is never red, because cancelling a trial is the good outcome.

**Charts** use `--chart-1` to `--chart-5` in that order: petrol `#007F9E`, ochre `#C98211`, indigo `#4B5FA8`, moss `#6E9B3B`, rose `#B85C80`. The order was checked for colour blindness in light and dark. A sixth series becomes "Other". A series keeps its colour when a filter hides another one.

**Not allowed:** purple-to-blue gradients, cream with terracotta, near-black with neon green, rainbow charts.

## 3. Type

**Instrument Sans**, one variable font (400 to 700) in `static/fonts/`, under the SIL Open Font License. One family carries headings, text and numbers, so an amount in a sentence matches the same amount in a table. The second file holds the ₹ sign and is only downloaded when a page needs it.

| Class | Size | Weight | Letter-spacing | Use |
|---|---|---|---|---|
| `lg-type-64` | 64 (40 on phones) | 600 | -0.026em | Landing headline only |
| `lg-type-48` | 48 (32) | 600 | -0.026em | The money sentence, landing section headings |
| `lg-type-32` | 32 (24) | 600 | -0.018em | Page headings, amount on a decision card |
| `lg-type-24` | 24 | 600 | -0.018em | Section headings |
| `lg-type-20` | 20 | 600 | -0.01em | Dialog and empty state headings |
| `lg-type-16` | 16 | 400 | 0 | Public pages, longer explanations |
| body | 14 | 400 | 0 | The app |
| `lg-type-12` | 12 | 400 | 0 | Help text, table headings, dates |

Key numbers are 36 px. `tabular-nums` is on for the whole page. Text is at most 70 characters wide.

## 4. Space, shape and depth

- **Space:** steps of 4 px, `--space-1` (4) to `--space-24` (96). Dashboards have 24 px between panels and 24 px inside them (16 on phones).
- **Radius:** 6 for controls, 12 for panels, 20 for large landing pieces and the protection panel. Pills are round. Nothing else.
- **Depth:** `--depth-0` is only a line, for things inside a panel. `--depth-1` is a panel on the page. `--depth-2` is a menu or pop-up. `--depth-3` is a dialog or toast. Each is a thin line with soft layers in petrol, never one grey shadow.

## 5. Motion

| Variable | Time | Use |
|---|---|---|
| `--fast` | 150 ms | Hover, press, menus |
| `--normal` | 250 ms | Dialogs, toasts, the phone menu |
| `--slow` | 400 ms | A number that changes, a card that leaves |
| `--scene` | 700 ms | The deadline line drawing itself |

One curve: `--ease`, `cubic-bezier(.2, .8, .2, 1)`. Move only `transform` and `opacity`. Movement shows what changed, so nothing fades in just because the page scrolls. The landing page has the only exceptions, see section 8. With `prefers-reduced-motion` everything is in its final state at once.

## 6. Icons and logos

- Icons are Lucide, in `static/icons/lucide.svg`: `{% load ui %}{% icon "bell" %}`. An icon without text next to it needs a label: `{% icon "bell" label="Reminders" %}`. No emoji.
- Service logos always sit in the same white rounded square, 24, 36 or 48 px: `{% service_logo service %}`. A service without a logo gets its first letter on its brand colour.

## 7. Components

| Part | Class or tag | Rules |
|---|---|---|
| Button | `lg-btn` with `-primary`, `-secondary`, `-ghost` or `-danger`; `-sm`, `-lg`, `-icon` | One primary in a group. `aria-busy="true"` shows the spinner. Put the text in a `<span>` then |
| Field | `lg-field`, `lg-label`, `lg-input`, `lg-help`, `lg-error` | Label above. An error replaces the help text and says what to do |
| Select | `lg-input lg-select` in `lg-input-wrap` with a chevron | |
| Segmented control | `lg-segments` with radio inputs or links | Changes how you see the same thing: Weekly or Monthly |
| Tabs | `lg-tabs`, `role="tablist"` | Show a different thing. Arrow keys move |
| Status pill | `lg-pill lg-is-safe`, `-soon`, `-due` or `-quiet` | Words and a dot. `lg-pill-live` for the running worker |
| Badge | `lg-badge` | A count or a kind, never a status |
| Key numbers | `lg-kpis`, `lg-kpi`, `{% sparkline values %}` | One panel with thin lines between. The arrow says up or down, the colour says good or bad |
| Panel | `lg-panel`, `lg-panel-head`, `lg-panel-body` | Never a panel in a panel |
| Table | `lg-table` in `lg-table-scroll` | Headings stay in view, numbers (`lg-num`) on the right, no stripes |
| Pop-up, menu | `lg-pop`, `lg-menu`, with the browser's `popover` | Escape closes it. `data-hover` also opens it with a mouse |
| Dialog | `<dialog class="lg-dialog">`, opened with `data-dialog="id"` | The heading asks the question, the button names the action |
| Toast | `LeakGuard.toast("Spotify marked as cancelled")` | Same verb as the button. Stays 6 seconds, longer under the mouse |
| Ring | `{% ring done total %}` in `lg-ring` | One part for each trial up to 12, then one smooth ring |
| Countdown | `<time data-countdown datetime="...">` | Updates once a minute |
| Deadline line | `components/deadline.html`, data from `subscriptions/deadline.py` | See below |
| Empty state | `lg-empty` | Says what to do first, with the button |
| Skeleton | `lg-skeleton` | Only for parts that load later |
| Filter chip | `lg-chip` as a link with `aria-current` | Filters a list. Only values the page has |
| Side panel (staff) | `data-panel` on a link to a form | Opens the form next to the list. Without the script it is a normal page |
| Bulk bar (staff) | tick boxes with `form="bulk"` | Appears when a row is ticked, and says how many |
| Chart (staff) | `adminpanel/overview/_chart.html`, drawn by `analytics.js` | A rate has its own strip above the bars, never a second scale on the same plot. Always with "View as table" |
| Shell | `lg-side`, `lg-top`, `lg-bottom-tabs` | Users: light sidebar, tabs at the bottom on phones. Staff: dark sidebar |

### The deadline line

- 30 equal days. Today is on the left, the next 7 days have a tint with their total, Sundays have a longer tick (weeks start on Sunday).
- The pole of a flag stands exactly on the day the trial ends. Pole and dot have the urgency colour.
- Flags that would touch go into different lanes. The earlier one is higher, so no pole crosses another flag. Near the end of the line a flag opens to the left.
- On narrow screens the line scrolls sideways and stops at a flag.
- A flag is a button. Its label says the name, the amount and the time left. Its pop-up has the end time and "Decide".

## 8. The landing page

Its classes start with `lp-` and are used nowhere else. The made-up trials come from `core/landing.py` and real services, with dates that count from today.

- **One scene.** The hero is a deadline line that plays a 10 second story: the trials land on their days, today moves, the email arrives, the trial is cancelled, the saved amount goes up. It is one CSS timeline. It rests off screen and in a hidden tab, and has a pause button.
- **Three scroll moments:** the numbers count up once, the picture of "How it works" changes with the step, and each feature tile plays its picture once. Nothing else moves.
- **Every moving part rests in its last moment**, so the page is complete without motion or without the script.
- **Every number names its source and year**, with a link. A number without a source does not go on the page.
- The comparison with bank-linked apps names the app and the month the facts were checked. Check them again before you change the date.

## 9. Words

- Plain, specific, sentence case. "You could be charged $11.99", not "Pending conversion event".
- A button says what happens: "Add a free trial", "Cancel it", "Remind me later". The message after it uses the same verb.
- Errors say what is wrong and how to fix it: "Pick an end date in the future."
- No "Unlock", "Supercharge" or "Seamless". No small label above a heading. No arrows in buttons. No emoji.
- No made-up quotes, customers or company logos.

## 10. Accessibility floor

- Text has 4.5:1 contrast or more. Field borders, dots and lines have 3:1 or more.
- Everything works with the keyboard and shows a 2 px focus ring with a 2 px gap (fields show it as a thicker border with a tint).
- On touch screens every control is at least 44 px high.
- Colour is never the only signal.
- No sideways scrolling of the page from 320 px up. Tables and the deadline line scroll inside their own box.

## 11. Emails

Tables, inline styles and system fonts, at most 560 px wide. All extend `templates/core/email/_base.html`: a petrol bar with the name, then the fact in one sentence, the amount large on a tint (amber, red on the last two days), one primary button, then plain links. There is always a plain-text version with the same facts.

## 12. Check before a page is finished

Open it at 390, 1280 and 1440 px. Is the money or the deadline the first thing you see? Can you use everything with the keyboard? Is any status shown by colour alone? Is there a panel, line or label you can remove?
