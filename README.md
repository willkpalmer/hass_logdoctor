# Log Doctor

A Home Assistant custom integration that periodically reads your Home
Assistant log, groups the warnings/errors it finds into anomalies, checks
them against a built-in knowledge base, and reports everything it finds
once a day - as plain data, not a guess at what it means. When you give it
an OpenAI API key, it then automatically runs an
[investigation stage](#investigation-stage) against that report, right
after every scan. A separate [companion app](#companion-app) offers the
same research on demand instead, against any report file, whenever you
want it.

**Log Doctor never modifies your configuration, restarts anything, or
applies any fix automatically.** It is strictly read-only / report-only,
in the same spirit as [Spook](https://github.com/frenck/spook) — it looks
inward at your Home Assistant instance, but every action it takes is a
report, never a change.

## What it does

1. On a schedule you choose - at one or more set times of day, or every
   so many minutes or hours (default: daily at 08:00) - it reads your
   `home-assistant.log` file in full. Home Assistant starts a new log on
   every restart and keeps the old one as `home-assistant.log.1`; when
   that was written to after the last scan, the lines since then are read
   from it too, so nothing logged between a scan and a restart (the
   shutdown included) is missed.
2. **On Home Assistant OS or Supervised installs**, it also checks every
   other log source shown in the dropdown on **Settings → System → Logs**
   - Supervisor, Host, DNS, Audio, CLI, Multicast, and every installed
   add-on - by talking to the Supervisor API directly (the same mechanism
   that page itself uses). Home Assistant Core can't read those as plain
   files; they only exist in separate containers/journald. This is
   automatic and needs no setup, and is silently skipped on a Core-only
   install (Docker/Container/venv) where there's no Supervisor to ask. It
   can be turned off in configuration if you'd rather it only checked
   `home-assistant.log`.
3. Warning/error/critical lines are grouped into "anomalies" by a
   normalized signature, so 50 occurrences of the same underlying problem
   show up as one entry with a count, not 50 separate reports.
4. Each anomaly is checked against a bundled knowledge base of common,
   well-known Home Assistant issues (database locks, blocking calls,
   deprecated config, SSL errors, MQTT/Zigbee/Z-Wave network issues, auth
   failures, etc.) for an instant explanation and suggested fix - this is
   fast, local, and offline, with no external requests involved.
5. **Every scan produces a full report, even when nothing is wrong** — it
   always states what log file was read, the time window covered, how many
   lines/entries were checked, and how many matched the knowledge base, so
   a clean run is evidence of a real check rather than a blank "no errors"
   message. It reaches you as:
   - The **Last scan** section of the [Settings](#settings) view in the
     sidebar's Log Doctor page: what was checked (log file and lines read,
     time window, other sources and their line counts) and what was found
     (matching lines, distinct anomalies, new vs. still occurring,
     knowledge-base matches, and the review file). Kept with the scan
     history, so it's still there after a restart.
   - A **persistent notification** in Home Assistant (Settings bell icon) -
     **only when the scan finds new anomalies** - with just the totals of
     new vs. still-occurring anomalies (e.g. "New anomalies: 2", "Still
     occurring: 1") and a link to the Log review. A scan that finds nothing
     new stays quiet.
   - The **full** report - every anomaly's logger, level, count, first/last
     seen, and every one of its raw matching log lines (including
     tracebacks) - written to disk as a Markdown file each run, so it
     survives past the notification being dismissed or overwritten by the
     next scan (see [Retained reports](#retained-reports) below), and
     exposed in full on `sensor.log_doctor_anomalies`'s attributes for
     dashboards/automations.
   - Optionally, a short push notification via any `notify.*` mobile app
     service - likewise only when there's something new.
6. **Separately from the daily scan, it watches every automation run in
   real time** and posts a persistent notification the moment one fails -
   see [Automation failure alerts](#automation-failure-alerts) below.
7. **After every restart, it checks for scheduled automations that were
   missed while Home Assistant was offline** - see
   [Missed schedule alerts](#missed-schedule-alerts) below - **and it
   notices automations that usually run regularly but have stopped** - see
   [Stopped automation alerts](#stopped-automation-alerts).
8. **Everything it reports - log anomalies, automation failures, device
   and integration problems (flapping devices included), and backups - is
   collected on a "Log Doctor" page in the sidebar**, where you can sort,
   filter, archive, ignore and export them - see
   [Log Doctor panel](#log-doctor-panel) below - with an
   [Insights](#insights) page charting warnings and errors over time, and a
   [weekly digest](#weekly-digest) of the week, the noisiest integrations
   included.
9. **If you've configured an OpenAI API key**, the scan's report then
   automatically goes through the
   [investigation stage](#investigation-stage): every anomaly gets
   researched by an OpenAI model, and a **second, separate persistent
   notification** appears once that finishes - independent of the scan's
   own notification, since investigating can take a while. Without a key,
   Log Doctor never guesses at what an anomaly means or how to fix it
   beyond the built-in knowledge base - run the
   [companion app](#companion-app) by hand instead whenever you want that
   diagnosis.

## Installation

### HACS (custom repository)

1. In HACS, go to the three-dot menu → **Custom repositories**.
2. Add `https://github.com/willkpalmer/hass_logdoctor` as category
   **Integration**.
3. Install **Log Doctor**, then restart Home Assistant.

The brand icon (`custom_components/log_doctor/brand/`) shows up correctly on
the Settings → Devices & Services page (HA 2026.3+ reads it directly from
the installed integration), but HACS's own repository list/download panel
currently shows "icon not available" for all custom integrations that ship
icons this way - `home-assistant/brands` no longer accepts new custom
integration submissions, and HACS's dashboard hasn't yet switched to reading
the local icon. This is a known HACS bug
([hacs/integration#5223](https://github.com/hacs/integration/issues/5223)),
not something wrong with this repository; a fix is up as
[hacs/integration#5228](https://github.com/hacs/integration/pull/5228) and
[hacs/frontend#937](https://github.com/hacs/frontend/pull/937).

### Manual

1. Copy `custom_components/log_doctor` into your Home Assistant
   `config/custom_components/` directory.
2. Restart Home Assistant.

## Setup

1. Go to **Settings → Devices & Services → Add Integration** and search for
   **Log Doctor**.
2. Configure:
   - **Log file path** — defaults to your instance's
     `home-assistant.log`.
   - **Scheduled scans** — **At set times**: one or more times of day,
     separated by commas (e.g. `08:00, 13:30, 20:00`); or **Every …**: a
     number of minutes or hours (at least every 5 minutes, at most once a
     week), counted from when Log Doctor starts.
   - **Minimum severity to report** — `WARNING`, `ERROR`, or `CRITICAL`.
   - **Lookback window** — how far back to look on the very first scan.
   - **Mobile notify service** — e.g. `mobile_app_pixel_10_pro_xl`, to also
     get a push notification summary whenever a scan finds new anomalies.
     Leave blank to skip.
   - **Report retention** — how many days of past report files to keep on
     disk before they're pruned.
   - **Check Supervisor/Host/add-on logs** — on by default; only has any
     effect on Home Assistant OS/Supervised installs (see
     [Supervisor-managed logs](#supervisor-managed-logs) below).
   - **Notify me when any automation fails** — on by default; see
     [Automation failure alerts](#automation-failure-alerts) below.
   - **After a restart, tell me about missed schedules** — on by default;
     see [Missed schedule alerts](#missed-schedule-alerts) below.
   - **Tell me when an automation that usually runs regularly stops
     running** — on by default; see
     [Stopped automation alerts](#stopped-automation-alerts).
   - **Report devices that go unavailable at least … times within …
     hours** — default 3 times in 24 hours (0 turns it off); see
     [Devices & integrations](#devices--integrations).
   - **Send a weekly digest** and **Weekly digest day** — on, Monday by
     default; see [Weekly digest](#weekly-digest).
   - **Skip time pattern triggers that repeat more often than every …
     minutes** — default 15; 0 checks every pattern. See
     [Missed schedule alerts](#missed-schedule-alerts).
   - **Also push automation failures and missed schedules to this phone** —
     optional; pick a device from the Mobile App integration to also get a
     push notification for each automation failure and missed schedule.
   - **OpenAI API key** — optional; set this to turn on the automatic
     [investigation stage](#investigation-stage) after every scan. Leave
     it blank to skip investigation entirely (the companion app remains
     available on demand either way).
   - **OpenAI model** — the model the investigation stage uses (default
     `gpt-6-astra`); change it if OpenAI retires that one.
   - **Max anomalies investigated per scan** — a per-scan cap on OpenAI
     calls, so one very noisy scan can't run away with your API bill. Only
     used when an OpenAI API key is set.

All of these can be changed later from the **Settings** view of the
[Log Doctor panel](#settings) in the sidebar, or from the integration's
**Configure** button.

## Automation failure alerts

With **Notify me when any automation or script fails** on (the default),
Log Doctor watches every automation and script run as it happens - not
just at the daily scan - and posts a persistent notification within a
couple of seconds of any run failing: an action that raised an error, a
service that doesn't exist, a template that couldn't be rendered, invalid
service data, and so on. Scripts get the same notifications, titled
"Script failed: <name>" and linking to the script's traces.

- There's **one notification per automation**
  (`log_doctor_automation_failure_<object_id>`), titled
  "Automation failed: <name>". If the same automation fails again, its
  notification is replaced with the latest failure (and a count of how many
  times it has failed since Home Assistant started) rather than stacking up
  a new one each time.
- Each notification lists the error(s) from that run and links straight to
  the automation's trace, when the automation has an `id` (every automation
  created in the UI does).
- **Optionally, a push notification to your phone too.** Choose a device
  under **Also push automation failures to this phone** (the list shows
  every phone/tablet registered with the Home Assistant Companion app, via
  the Mobile App integration). Each push carries the automation's name and
  its first error; tapping it opens the automation's trace. Repeat
  failures of the same automation replace the earlier push rather than
  stacking up. This is separate from the **Mobile notify service** setting,
  which only receives the daily scan summary. If the chosen device is later
  removed or can't receive notifications, the persistent notification is
  still posted and a warning is logged.
- Every failure is also added to the
  [Log Doctor panel](#automation-failures) and the
  [automation failure log](#automation-failure-log) file; each
  notification links to it.
- Like everything else here it's report-only: the automation itself is
  never touched.

How it works: Home Assistant doesn't fire an event when an automation
fails, but every automation logs its failures at `ERROR` through its own
logger (`homeassistant.components.automation.<object_id>`). Log Doctor
listens on that logger directly, so it sees failures immediately without
reading the log file. That also means:

- Runs that stop on purpose - conditions not met, a `stop` action (even
  with `error: true`), or a run skipped because the automation is already
  running in `single` mode - aren't reported, since none of those log an
  error.
- A step marked `continue_on_error: true` that fails *is* reported, even
  though the rest of the run carries on - Home Assistant still logs the
  step's error.
- If you've raised the log level of `homeassistant.components.automation`
  above `ERROR` in your `logger:` configuration, failures won't be seen.

## Missed schedule alerts

Home Assistant never catches up on a time trigger that passed while it was
offline: if an automation is set for 03:00 and Home Assistant is restarting,
updating, crashed, or without power from 02:55 to 03:10, that run is
silently skipped. With **After a restart, tell me about missed schedules**
on (the default), Log Doctor works out which runs were skipped and posts a
persistent notification ("Automations missed while Home Assistant was
offline") listing each automation, linked to its editor, and the times it
should have run. If a phone is chosen for pushes, it gets a short summary
too. Each missed time is also added to the
[Log Doctor panel](#automation-failures) and the
[automation failure log](#automation-failure-log).

How it works:

- While running, Log Doctor saves a heartbeat timestamp every **30
  seconds** (a tiny file under `.storage/`), plus once more on a clean
  shutdown. After a restart, the last heartbeat and the moment Home
  Assistant finished starting (when automations re-attach their triggers)
  give the offline window - exact for a clean restart, and to within 30
  seconds for a crash or power cut.
- Each enabled automation's triggers are checked against that window:
  - **Time triggers** - fixed times (`at: "03:00"`), several times, and
    times taken from an `input_datetime` helper (time-only or date+time) or
    a timestamp `sensor`, including offsets and weekday limits.
  - **Sun triggers** - sunrise/sunset, including offsets.
  - **Time pattern triggers** - `hours`/`minutes`/`seconds` patterns such
    as `minutes: "/15"` or `hours: 3`, matched exactly the way Home
    Assistant does. Patterns that repeat more often than the **Skip time
    pattern triggers that repeat more often than every … minutes** setting
    (default **15**) are left out: a restart usually takes a few minutes,
    so a pattern firing every minute or five would be reported after
    almost every restart. Quarter-hourly, hourly and less frequent patterns
    are still checked. The gap is measured between consecutive matches,
    including from the last match of one day to the first of the next, so
    e.g. `minutes: "/50"` (at :00 and :50) counts as every 10 minutes. Set
    it to 0 to check every pattern. Up to 10,000 missed times per trigger
    are counted; any more are shown as "N+ more".
- Any time at or before the automation's `last_triggered` is dropped: it
  actually ran (e.g. just before the shutdown).

Limits:

- It only reports; missed automations are never re-run.
- Conditions can't be checked after the fact, so "missed" means "was
  scheduled but never attempted" - some might not have done anything.
- Other trigger types - calendar events, state changes, and so on -
  aren't checked.
- Times from a helper or sensor use its current value, which is normally
  what it was during the outage.
- Nothing is checked after the first restart following installation (there
  was no heartbeat yet), or when only the integration is reloaded (Home
  Assistant itself never went down).

## Stopped automation alerts

An automation whose trigger has stopped working - a renamed entity, a
sensor that no longer updates, a webhook nothing calls any more - doesn't
fail: it just never runs again, and nothing says so. With **Tell me when
an automation that usually runs regularly stops running** on (the
default), Log Doctor looks at the runs it records for the
[History](#history) list every 30 minutes and reports an automation as stopped
when it hasn't run for much longer than it ever has before:

- It needs at least 8 recorded runs, so there's a pattern to go by.
- "Much longer" is the longest of: three times its usual (median) time
  between runs, one and a half times the longest gap on record, and an
  hour. So an automation that runs irregularly - on motion or presence -
  isn't reported for a quiet spell like ones it's had before.
- Automations that are turned off, not monitored on the History list, or gone
  aren't checked.

Each one is reported once per quiet spell: as an entry on
[Failures](#failures) ("Stopped: hasn't run for 9 h - it usually runs
every 1 h (longest gap before: 2 h)"), with a persistent notification
("Automations that stopped running") and, if a phone is chosen for
automation failures, a push. It's reported again only after it has run
again and gone quiet again. Runs are only recorded while Home Assistant is
running, so a long outage can look like a quiet spell.

## Log Doctor panel

A **Log Doctor** page in Home Assistant's sidebar (admins only; it also
works in the Companion app) collects everything Log Doctor reports into
lists you can work through. Switch between them with the buttons at the top
(or go straight to `/log-doctor#logs`, `#restarts`, `#failures` or
`#runs` (the Automations page's two sections), `#health`, `#backups`,
`#reboots`, `#search`, `#insights` or `#settings`). Each list's button shows how many
entries are open, in red when any of them is an error (an error or
critical log message, an automation failure, an offline device or a
failed integration, a backup problem).
**Scan now**, at the end of that row, runs a scan straight away (as the
daily scan does) from any page; the lists update as soon as it's done, and
the button briefly shows how many new anomalies it found. The header shows
when the last scan ran, how many new anomalies it found and how many lines
it read - with a warning when it failed or a log source couldn't be read
(hover for which); click it for the details on Settings. The scan's
notification links to the Log review (and to Backups when it found new
backup problems), and each automation failure notification to the failures
list.

The lists work the same way, with the same buttons; a line under the tabs
says what the current tab holds:

- **Open** tab: everything not yet dealt with. Click a column header to
  sort by it; click again to reverse. Filter by text, or with the drop-down.
  Tick one or more rows (or the header box for everything shown) and
  **Archive** them once they're dealt with.
- **Archived** tab: archived entries, with when they were archived.
  **Restore** moves selected ones back to Open; **Delete** (after a
  confirmation) permanently deletes the selected ones, and **Delete all
  archived** every one.
- **Ignored** tab (all but Automations and Restart history; see
  [Devices & integrations](#devices--integrations) for how it works there): for entries that keep
  coming back but aren't a problem, or that you can't do anything about.
  **Ignore** moves selected open or archived entries here so they stop
  appearing in the open list (and its count) on every scan. Scans keep
  them up to date: the tab shows each one's **Last logged**, total
  **Count**, when it was **Ignored** and how many times it's been logged
  **Since ignored**, with its latest log lines under ▸. Ignored entries
  never come back by themselves and aren't pruned; **Stop ignoring**
  moves them back to the open list. (Also on Startup & shutdown.)
- **Not monitored** tab (Devices & integrations, and Automations → History):
  devices and automations you've told Log Doctor to stop watching with
  **Stop monitoring**; **Monitor again** brings them back.
- **Undo**: after Archive, Restore, Ignore, Stop ignoring or a move
  between the Log review and Startup & shutdown, a bar at the bottom offers
  **Undo** for a few seconds.
- **Export** saves the selected entries - or, with none selected, every
  entry on the tab that matches the filters (collapsed groups included) -
  as **CSV** (for a spreadsheet) or **Markdown** (a table to paste into a
  GitHub issue or forum post).
- **Keyboard**: <kbd>Tab</kbd> to a row, <kbd>↑</kbd>/<kbd>↓</kbd> to move,
  <kbd>Space</kbd> to select, <kbd>Enter</kbd> to show its details (or
  collapse a heading, or sort by a column heading); <kbd>/</kbd> jumps to
  the filter and <kbd>Esc</kbd> clears the selection.
- Each list's filter, drop-downs and sort are remembered in your browser.
  Pages always open on their first tab (**Open**, or **History**), whichever
  tab you were on last.
- New entries appear live, without refreshing. On a phone, each entry shows
  as a card and the column names become sort buttons.
- The view buttons, tabs, filters, buttons and column headings stay in
  place while you scroll; only the list scrolls. On a screen too short for
  that (a phone held sideways), the whole page scrolls instead.

### Log review

One entry per anomaly the daily scans report - the same grouping the scan
reports use, so repeated occurrences of one problem are a single entry
whose **Count** keeps growing. Columns: **Level**, **Last logged**, **Last found**,
**Logger**, **Message** and **Count**; filter by level. Click the ▸ next to
a message to see when it was first and last seen, how many scans found it,
the built-in knowledge base's explanation and suggested fix when it
recognizes the message (marked **Known issue**), and the raw log lines
(with tracebacks) from the latest scan that found it.

**Copy investigation prompt** copies, for the selected entries, the prompt
the investigation stage would send the AI model - its instructions plus
each entry's logger, level, count, first/last seen and raw log lines - to
the clipboard, so you can paste it into any AI chat. Several entries go
into one prompt, numbered, in the order they're listed, and you choose how
the AI should look at them:

- **Each separately** - an answer for each entry, in turn.
- **Together, as one problem** - a single answer for the whole group: what
  connects them (a shared cause, or one error leading to the others), the
  likely cause and how to fix it. Only entries that turn out to be
  unrelated to the rest get an answer of their own, after the main one.

It doesn't need an OpenAI API key and sends nothing anywhere itself.

If an anomaly you've archived is logged again *after* you archived it,
the next scan moves it back to **Open**, marked **Recurred**, so a fix
that didn't hold doesn't go unnoticed. Entries not seen within the report
retention window (default 30 days) are pruned after each scan; at most
5,000 are kept.

The per-scan Markdown reports in `logdoctor/reviews/` are unchanged -
they're a record of each scan, while this list is what's still open.

**Setup failures** - Home Assistant's messages about an integration
failing to set up ("Setup failed for 'zha': …", "Error setting up entry …
for hue", "Error while setting up tuya platform for sensor", "… not ready
yet; Retrying in background") - are marked **Setup failure**, and the
level drop-down has a **Setup failures** filter. They're logged through
Home Assistant's own loggers (`homeassistant.setup`,
`homeassistant.config_entries`, the entity platforms), not the
integration's, so look for the integration's name in the message. Though
they're logged while Home Assistant starts, they stay here rather than on
Startup & shutdown - a failed integration is a fault, not startup noise -
unless you move one there yourself; ones filed there before 0.43.0 are
moved back. Each is also listed under the integration's problem on
[Devices & integrations](#devices--integrations).

Backup warnings and errors aren't in this list - they're in
[Backups](#backups) instead, so a failing backup is only listed once.
Anomalies logged only while Home Assistant was starting or shutting down
are on [Startup & shutdown](#startup--shutdown) instead.

**Last logged** is the time the newest of an entry's log lines itself
says it was logged (the default sort, newest first); **Last found** is when
the scan that last found it ran, which can be much later. Some Supervisor
log lines carry no time of their own; an entry with only those shows "—"
under Last logged. Lines from the Supervisor's journal (Host, add-ons,
plugins such as DNS) start with the time in UTC; under ▸ that time is
shown in your local time, like every other time on the page. The same two columns are on Startup & shutdown and
Backups.

### Startup & shutdown

Messages that are a direct result of Home Assistant starting or stopping -
an integration still connecting at startup, devices unreachable while it
shuts down - kept apart from the ones logged while it's running
(`/log-doctor#restarts`).

Log Doctor records every start and stop of Home Assistant: when it began
starting, when it had finished starting, and when a clean shutdown began.
A log line is a **startup** message if it was logged from the start until
a grace period after Home Assistant finished starting (**3 minutes** by
default, set in [Settings](#settings)), and a **shutdown** message if it
was logged after a shutdown began (including the lines only in the
previous log file). Everything else was logged while running.

- A new anomaly whose lines were **all** logged during startups or
  shutdowns goes here instead of the Log review.
- If one of these is later logged while Home Assistant is running
  normally, it moves to the Log review, marked **Also while running**, so
  a real fault that also shows at startup isn't hidden. Anomalies never
  move this way by themselves the other way round.
- **Move to Startup & shutdown** (on the Log review) and **Move to Log
  review** (here) move selected entries by hand.
- Anomalies already on the Log review before 0.29.0 stay there, and
  classifying starts with the first restart after installing 0.29.0
  (restarts before then weren't recorded).

Columns as on the Log review plus **Phase** (Startup, Shutdown or both)
and **Restarts** (how many restarts it was logged during); filter by phase
or level. Open, Archived and Ignored work as on the Log review, and so does
**Copy investigation prompt**. New ones are counted on one line of the
scan's notification ("New startup/shutdown messages: 2"), with a link
here, and listed in the scan's report file after the others (so the
investigation stage gets to them last).

### Automations

One page, `/log-doctor#failures`, with two sections - switch between
them at the top: **Failures** and **History** (automation runs and scene
activations).

#### Failures

Failed automation and script runs, automation runs missed while Home
Assistant was offline, and automations that
[stopped running](#stopped-automation-alerts). Columns: **Date**, **Time**
(sorts by time of day, so everything that fails around 03:00 sorts
together), **Automation / script** (links to its traces; scripts are marked
**Script**) and **Reason**; filter to failed, missed or stopped runs, or
scripts only. A script
that fails when called from an automation appears twice - once for each,
since both runs failed.

#### History

Every automation run and every scene activation, in the order they
happened, as they happen (`/log-doctor#runs`), newest first:

- **When** - when an automation's actions started (runs stopped by their
  conditions aren't included) or a scene was activated.
- **Automation / scene** - links to the automation's traces, or the
  scene's editor; scenes are marked **Scene**. A run that failed has a red
  **!** in front of it - one with an entry on **Failures** (on any tab but
  Not monitored) - and the **!** opens that entry there; its reason is in
  the **!**'s tooltip.
- **Triggered / activated by** - for an automation, which of its triggers
  started it: its name, if you've renamed it in the automation editor, or
  otherwise a short description of it such as "Sunset +00:15:00", "At
  07:30", "Time pattern: every 15 minutes" or "Front door → on for
  00:02:00" - with Home Assistant's own, more general description ("sun
  event sunset") under it - or **Manual** when it was run by hand (the Run
  button or the `automation.trigger` action). Under that, **by** whom or
  what, when it can be told: the person who pressed Run, or whose action
  caused the trigger (turning on a light that triggers it, say), or the
  automation or script that started it. For a scene, who or what
  activated it: **By Will** (a person, in the app or a dashboard), **By
  automation Dusk** or **By script Bedtime** (linking to its traces), or
  "—" when it can't be told (a device, an integration, or Home Assistant
  itself). Which trigger it was comes from the run's trace; for an
  automation that keeps no traces (`stored_traces: 0`) it's only known
  when the automation has one trigger of that kind.

Who or what started something is worked out from Home Assistant's
"context", which every action carries: who started it, and what it came
from, followed back through automations and scripts.

Filter by name, trigger or who in the filter box; to one automation or
scene with the drop-down next to it; to automation runs, scene
activations, triggered or manual runs, failed runs, or what a person started; and by
time: **Last hour**, **Last 6 hours**, **Last 12 hours** or **Last 24
hours** (or everything recorded).

Entries are grouped by day, newest first - **Today**, **Yesterday**, then
the weekday and date - with each one's time. Click a day's heading to
collapse it, or **Collapse all**; its checkbox selects all of that day's
entries.

Entries are kept for the same time as reports and list entries (Settings,
default 30 days), up to 10,000; older ones are removed with each scan.

**Stop monitoring** removes the selected entries' automations or scenes
from the list - what was recorded for them is deleted and no more is
recorded (nor are automations checked for
[stopping](#stopped-automation-alerts)) - and lists them on the **Not
monitored** tab with their last entry and when that started. **Monitor
again** starts recording them again. Nothing here is archived, so this
section has no Archived tab.

Only what's changed is sent to the page as things happen (new entries,
and the oldest dropped to make room), not the whole list each time, so the
page stays quick on a busy system.

### Devices & integrations

Things that have stopped working, checked every 5 minutes (and 5 minutes
after Home Assistant starts, once things have had time to come up):

- **Offline** - a device whose main entities have all been unavailable
  for at least the time set in Settings (default 1 hour), or an entity
  with no device.
- **Unavailable** - a device with some unavailable entities (diagnostic
  and config ones included) that isn't offline as a whole, e.g. "2 of 5
  entities unavailable", so every device with entities to tidy up gets a
  row. Entities the integration no longer provides (Home Assistant keeps
  them as unavailable "restored" entities) are listed straight away,
  without waiting for the offline time, and called out as "no longer
  provided". Click the device's name to open it and remove them.
- **Integration** - an integration that failed to set up, is retrying
  setup, or failed to migrate, with the reason Home Assistant gives; one
  that **wasn't loaded** at all (typically because the integration itself
  failed to set up, so its entries were never tried - reported once it's
  still not loaded at the next check, so a reload in progress isn't); and
  one of whose **platforms** didn't load ("sensor platform not loaded")
  while the rest of it did. Each says how many devices are affected; ▸
  lists them, the entities that aren't loaded, and the **log messages**
  about it from the Log review or Startup & shutdown - Home Assistant's
  setup failure first (marked **Setup failure**), then the integration's
  own warnings and errors. Click one to open it there. Disabled
  integrations, and ones you've told Home Assistant to ignore, aren't
  checked.
- **Repair** - an issue from Home Assistant's own **Repairs** page that
  hasn't been ignored there, with its severity and, if it has one, the
  version it breaks in.
- **Flapping** - a device (or an entity with no device) that keeps going
  unavailable and coming back - typically a weak Zigbee or Wi-Fi link or a
  failing power supply - however briefly, so it's usually back before the
  5-minute check would see it offline: by default, unavailable **3 times
  within 24 hours** ("Unavailable 5 times in the last 24 hours · last
  10:12"), set in [Settings](#settings) (0 turns it off). Every entity
  becoming unavailable is watched as it happens; several of a device's
  entities going within 10 seconds count as one drop, and changes while
  Home Assistant starts or stops, or while the integration is being
  reloaded, don't count. ▸ lists the entities that went. It clears (and is
  archived) once the device has dropped fewer times than that within the
  window.

Devices of an integration that failed to load are left to that
integration's entry, so one broken integration isn't reported as dozens
of devices. Entities of a platform that didn't load are still shown on
their device, but as "not loaded (integration problem)" rather than "no
longer provided" - they're still there, Home Assistant just couldn't set
them up - and the integration's heading gets a **Not loaded · N devices
affected ↗** link (to its page) ahead of the others.

Batteries aren't checked: battery data is too inconsistent across
integrations to report reliably. (Before 0.23.0 they were; any battery
entries left from then are removed on upgrade.)

Entries are grouped under a heading for the integration they belong to
(for example "Philips Hue", with how many entries it has), so one
integration's problems appear together; sorting applies within each group.
Home Assistant's own parts - automations, scripts, scenes, helpers,
templates, groups and the like (built-in integrations of type system,
helper or entity) - come first, then the integrations for your devices and
services, each alphabetically. Entries that don't belong to an integration
are grouped under "Other", at the end.

Each integration heading starts with a link to its page: **Integration ↗**
opens the integration's page under Settings → Devices & services, and Home
Assistant's own parts link to their own pages instead - **Automations ↗**,
**Scripts ↗**, **Scenes ↗**, **Helpers ↗** (input helpers, counters,
timers, schedules), **People ↗** and **Zones ↗**.

Headings of integrations with offline devices or unavailable entities also
have an **Unavailable entities ↗** link: it opens Home Assistant's **Settings →
Entities** filtered to that integration, with "Unavailable" in the search
box, so you can remove entities that are gone. Entities Home Assistant
keeps only because they're registered - ones the integration no longer
provides - are listed there as "Not provided" rather than "Unavailable";
when there are some, a **Not provided ↗** link searches for those instead.
(The search is passed the way Home Assistant's own pages pass one; if a
future version of the entities page ignores it, the link still filters to
the integration.)

The checkbox at the start of an integration's heading selects (or
deselects) all of its entries at once - a dash means some are selected.
It's disabled while the integration is collapsed, so nothing hidden gets
selected.

Click an integration's heading to collapse it (▸) or expand it again (▾);
**Collapse all** / **Expand all** does every integration at once. Which
integrations are collapsed is remembered in your browser. Collapsing an
integration deselects its entries, and **Select all** skips collapsed
ones, so nothing hidden gets archived by accident.

Columns: **Type**, **Name** (with its area and integration; links to the
device, integration or Repairs page), **Problem** and **Since**; filter by
type (**Not provided** shows the entries with entities their integration no
longer provides, whether the device is offline or only partly unavailable), or by integration name in the filter box. Click ▸ to see which
entities are affected; each opens the device it belongs to (where you can
remove it), or, for an entity with no device, the entity's own dialog.

These problems end by themselves, so this list keeps up with them:

- When a problem clears up - the device comes back, the integration
  loads, the repair is fixed - it moves to
  **Archived** automatically, marked **Cleared**.
- **Archive** on a problem that's still there archives it as
  acknowledged; it stays archived for as long as it lasts.
- If an archived problem comes back after it had cleared, it returns to
  **Open**, marked **Recurred**.
- **Delete** / **Delete all archived** delete archived entries; one that's
  still a problem reappears on the next check.
- **Ignore** moves selected problems to the **Ignored** tab - for entities
  that are unavailable on purpose but still needed, so they don't clog up
  the list. They keep being checked: the tab shows when each was ignored
  and whether it's **Still there** or **Cleared**, and they stay there
  either way (and aren't pruned). Ignoring remembers which entities were
  unavailable at the time: if another of the device's entities becomes
  unavailable, the entry returns to **Open**, marked **Recurred**, so a
  new problem isn't hidden. **Stop ignoring** moves entries back to Open
  (or to Archived, if they've cleared).
- **Stop monitoring** goes further, for a device you don't want reported at
  all (or an entity with no device): Log Doctor stops reporting it,
  whatever becomes unavailable or isn't provided any more and however often
  it flaps, and lists it on
  the **Not monitored** tab with when that started (the problem shown is
  the last one reported). Integrations and Repairs issues aren't devices,
  so they can be ignored but not left unmonitored. **Monitor again**
  removes a device from that tab and checks straight away, so one that's
  still unavailable is back on **Open** as a new problem.
- **Stop monitoring** on an integration's heading does the same for the
  whole integration, full stop: nothing about it or any of its devices
  and entities - unavailable, not provided, offline, flapping, or the
  integration failing to load - is reported. Its open and archived
  entries are removed (ignored ones, and devices you'd already stopped
  monitoring, are kept as they are), and it's listed on **Not monitored**
  as an Integration entry; **Monitor again** there (or Undo straight
  away) checks it straight away.

Home Assistant resets every entity's "last changed" time when it restarts,
so a device that was already offline before a restart counts from the
restart - unless it was already on this list, which keeps its original
**Since**. Nothing here sends notifications; it's a list to check.

### Backups

Everything about backups, in one place, from three sources:

- **Home Assistant** - its built-in backup: the backup integration, the
  backup platforms of integrations that store backups (Home Assistant
  Cloud, Google Drive, OneDrive, the Supervisor's local storage, ...) and,
  on Home Assistant OS/Supervised, the Supervisor's backup manager.
- **GDrive Backup** - the
  [GDrive Backup Utility](https://github.com/willkpalmer/hass_gdrive_backup)
  add-on, recognized by its `hass_gdrive_backup` logger names, in both
  `home-assistant.log` and the add-on's own log (the add-on's own log is
  read through the Supervisor, so only on Home Assistant OS/Supervised
  with **Check Supervisor/Host/add-on logs** on). From the add-on's own
  log, only lines in Home Assistant's log format are read, so lines from
  add-on versions before 0.9.0 (which used another format) are ignored.
- **Uptime Kuma** - backups that run outside Home Assistant and report to
  an [Uptime Kuma](https://www.home-assistant.io/integrations/uptime_kuma/)
  push monitor, such as a script on another machine cloning its disk to
  an NVMe drive (e.g. the monitor "utils.camelot NVMe Backup"). Every
  Uptime Kuma monitor with "backup" in its name is watched through its
  **Status** sensor: when it goes **down** - the backup failed, or didn't
  report in time (a missed run, which logs no error anywhere) - a problem
  is added straight away; when it goes **up**, a success. Uptime Kuma only
  says whether the backup is OK, not each run, so only changes are added
  (a restart or a reload of the integration adds nothing); *pending*
  (Uptime Kuma retrying) and *maintenance* are left alone. The monitor's
  name is shown under the source.

Two kinds of entry:

- **Problems** - every warning or error (at or above the minimum severity)
  from either source. Each scan moves them here **instead of** the Log
  review, and they get the same grouping, known-issue matching,
  **Recurred** handling and retention. They're still in the scan's report
  file (under "Backup problems", so the investigation stage looks at them
  too), and new ones are counted in the scan's notification with a link
  here. The add-on sends its warnings and errors to `home-assistant.log`
  as well as its own log; a copy logged within a minute of the original
  is only counted once. Backup problems the Log review listed before this
  view existed are moved here on startup.
- **Successes** - the add-on's "Backup finished" and "Uploaded ... to
  Google Drive" lines (from its own log, found by each scan), and every
  backup Home Assistant's backup manager completes, added the moment it
  finishes - manual, automatic, or asked for by the add-on. A backup the
  manager fails is added the same way as a problem ("Backup failed:
  upload failed"). Like anomalies, successes are grouped, so each kind is
  one entry: its **Last logged** is the latest successful backup, **Count**
  how many there have been. Archiving one archives it until the next
  success brings it back.

Columns: **Status** (Success or the problem's level), **Last logged**, **Last found**,
**Source** (with the logger), **Message** and **Count**; filter to
problems, successes or one source. Click ▸ for the details and latest log
lines.

**Backup failure notifications** (Settings → Notifications & weekly
digest, on by default): a notification - and a push to the phone chosen
there - when a backup fails:

- Home Assistant's own backup, the moment it fails, or an error in its
  backup log messages found by a scan (e.g. an upload to a backup
  location failing);
- the GDrive Backup Utility: its errors as they reach Home Assistant's
  log (the add-on forwards them), or found by a scan in either log -
  e.g. an upload to Google Drive failing;
- a backup watched by Uptime Kuma going down: failed, or missed.

Errors only, not warnings. There's one notification per source (one per
Uptime Kuma monitor), replaced by the next failure, each linking here; the
same failure seen as it happens and again by the next scan is only
notified once, as are failures more than a day old when found (the first
scan's look back).

### Restart history

Every Home Assistant restart Log Doctor has recorded (from 0.29.0 on),
newest first, with the times [Startup & shutdown](#startup--shutdown) goes
by (`/log-doctor#reboots`):

- **Shutdown began** - when the previous run's clean shutdown began;
  shutdown messages are those from then until the restart. **Not clean**
  when Home Assistant didn't shut down cleanly (a crash, power cut or
  forced stop), **Not recorded** for a shutdown before Log Doctor
  recorded them.
- **Started** - when Home Assistant began starting (the first line of its
  new log). **Current** marks the run it's in now.
- **Finished starting** - when Home Assistant reported it had started.
- **Startup messages until** - finished starting plus the startup grace
  period; messages up to then are startup messages.
- **Startup took** - from the start until Home Assistant had finished
  starting; marked **Slow** when it took much longer than usual (over half
  as long again as the median of the restarts listed, and over 30
  seconds) - after an update that slowed startup down, say.
- **Down for** - from the shutdown (or the start, if no shutdown was
  recorded) until Home Assistant had finished starting.
- **Messages** - how many log lines at or above the minimum severity were
  logged during the restart's shutdown and startup windows, with how many
  were errors. Click the number to see them: Startup & shutdown opens
  showing just that restart's messages (**Only the restart of …** - click
  it to show them all again). Counted by the scans after each restart, from
  0.40.0 on; earlier restarts show "—".

Filter by date or time, or to clean or unclean shutdowns. **Archive**
moves selected restarts to the Archived tab; only the newest 20 (set in
[Settings](#settings)) stay open, and older ones are archived
automatically (marked **Auto**) - one you restore may be archived again
at the next restart if it's still beyond that number. On the Archived tab,
**Delete** (after a confirmation) permanently deletes the selected
entries, and **Delete all archived** all of them. Deleted entries don't
come back.

This page is a record for you: archiving or deleting entries doesn't
change how log messages are classified, which always uses the restarts
Log Doctor keeps internally.

### Search

Search all of Home Assistant's logs for some text (`/log-doctor#search`):
an IP address, an entity id, a device's name, an error message - anything.
Every line containing it is found, not only warnings and errors, in:

- `home-assistant.log`, and `home-assistant.log.1` (the previous run's);
- on Home Assistant OS / Supervised, every log on Settings → System →
  Logs: Supervisor, Host, DNS, Audio, CLI, Multicast and each add-on's
  (the newest 20,000 lines of each - as much as the Supervisor keeps for
  most). These are searched whether or not the scans check them.

The search ignores case unless you tick **Match case**; tick **Regular
expression** to search with one (Python syntax, e.g. `timeout|timed out`).
Matches are listed newest first, across all the logs, with the text
highlighted, the line's time and level (a traceback line gets its log
entry's), and which log it's in; click one to see the lines around it. The
buttons above the list show how many matches each log has - click one to
see only that log's (a log that couldn't be read is marked ⚠). Up to 500
matches per log (the newest) are shown, and **Download matches** saves
those shown as a text file. Your last search is remembered in the browser.

### Insights

How much is being logged, and what's logging it (`/log-doctor#insights`):

- **Warnings and errors logged** - a chart of the warnings and errors
  logged per hour over the last **24 hours** or **7 days**, or per day
  over the last **30 days**, errors (critical included) at the bottom of
  each column and warnings on top. Hover over a column (or focus the chart
  and use <kbd>←</kbd>/<kbd>→</kbd>) for its numbers, or **Show as table**.
  Each scan counts the lines logged since the previous one, by the time
  they say they were logged - every source it reads, backups included, at
  warning level or above whatever the minimum severity setting - from
  0.40.0 on, kept for the report retention window.
- **Weekly digest** - a preview of the [weekly digest](#weekly-digest) as
  it would be sent now, with **Send digest now**, **Copy as Markdown** and
  **Download .md**.

### Settings

Every setting from the integration's **Configure** dialog, plus what its
entities do, on one page (`/log-doctor#settings`), in sections - each with
a line saying what it covers, and links to each at the top:

- **Scanning** - when scheduled scans run - **At set times** (one or more,
  separated by commas, e.g. `08:00, 20:00`) or **Every …** so many minutes
  or hours; only the fields for the choice made are shown - minimum
  severity, first-scan lookback, log file path, Supervisor/Host/add-on
  logs.
- **Startup & shutdown** - the startup grace period (how long after
  starting messages still count as startup messages, for
  [Startup & shutdown](#startup--shutdown)) and how many restarts stay
  open on [Restart history](#restart-history) (default 20).
- **Keeping history** - how long reports, list entries, automation runs
  and the Insights counts are kept.
- **Automations & scripts** - failure alerts, missed-schedule alerts and
  which time patterns to skip, and
  [stopped automation alerts](#stopped-automation-alerts).
- **Devices & integrations** - turn the checks on or off, how long a
  device must be offline before it's reported, and when a device counts as
  flapping.
- **Notifications & weekly digest** - whether to be notified when a
  backup fails (see [Backups](#backups)), the phone to push automation
  failures, missed and stopped runs, and backup failures to (picked from
  your Companion app devices), the notify service for the daily scan summary and weekly digest
  (with suggestions), and whether and on which day to send the
  [weekly digest](#weekly-digest).
- **Investigation (OpenAI)** - the API key, the model, the per-scan cap,
  and the **Auto-investigate** switch. The key is never shown or sent to
  the browser: the page only says whether one is set. Type a new one to
  replace it, or tick **Remove key**.
- **Last scan** - what the last scan checked (log file and lines read,
  time window, each other source and its lines) and found (matching lines,
  distinct anomalies, new vs. still occurring, knowledge-base matches, the
  review file), where the files are, **Scan now** (the button entity), and **Clear history**
  (the `log_doctor.clear_history` service; asks you to click twice).

Changed fields are marked with a dot until you **Save** (or **Discard
changes**). Saving is checked against the same limits as the Configure
dialog - an out-of-range value is refused with a message and nothing is
saved - and, like saving that dialog, restarts WP Log Doctor for a moment.
The Auto-investigate switch, Scan now and Clear history take effect
straight away. The entities and the Configure dialog still work and stay in
step with this page.

## Weekly digest

A summary of the last seven days, sent after the daily scan on the day you
choose (Monday by default; turn it off in [Settings](#settings)), and any
time from [Insights](#insights) (**Send digest now**) or the
`log_doctor.send_weekly_digest` action. It goes out as a persistent
notification ("Log Doctor weekly digest · 29 Sep - 06 Oct 2026"), as a
short push to the **Mobile notify service** if one is set, and as a
Markdown file in `logdoctor/reviews/` (`weekly_digest.md`, plus a dated
copy pruned with the scan reports). It covers:

- **At a glance** - new anomalies and how many are open, errors and
  warnings logged against the week before, automation runs and failures
  (failed, missed, stopped), open device and integration problems and how
  many cleared by themselves, restarts (and how many weren't clean), and
  the last successful backup.
- **Noisiest integrations** - the ten integrations (or add-ons, Host and
  other log sources) that logged the most errors and warnings this week,
  with the week before and the change, so you can see what to update, fix
  or remove. Integrations link to their page on Insights.
- **New in the log** - the week's new anomalies, worst first.
- **Automations** - the ones failing most, ones that stopped running, and
  the busiest.
- **Devices & integrations** - open problems by type, and flapping devices.
- **Restarts** - how long startup took on average and at the slowest, and
  how much was logged while starting and stopping.

It's built from what Log Doctor keeps anyway, so the log isn't read again.

## Automation failure log

The automation failures list (Automations → Failures) is also written to the Markdown file
`<config>/logdoctor/automation_failures.md` - Log Doctor's main folder,
whose `reviews/` subfolder holds the [retained reports](#retained-reports) -
so it can be read outside Home Assistant too. It's rewritten to match the
Log Doctor panel after every change (a few seconds later, so a burst of failures is
one write), with an **Open** table and an **Archived** table:

| Date | Time | Automation | Reason |
| --- | --- | --- | --- |
| 2026-09-26 | 03:00:00 | Nightly backup (`automation.nightly_backup`) | **Failed:** Error executing script. Service not found for call_service at pos 1: Service backup.create not found. |
| 2026-09-26 | 06:30:00 | Morning lights (`automation.morning_lights`) | **Missed:** Home Assistant was offline from 06:28:41 to 06:31:05 |

- **Failed runs** (see [Automation failure alerts](#automation-failure-alerts))
  are recorded with the time the run was *triggered* - for an automation on
  a time schedule, its scheduled time - even if the error came later in the
  run (e.g. after a delay). The reason is **Failed:** followed by the
  error(s) from that run.
- **Missed runs** (see [Missed schedule alerts](#missed-schedule-alerts))
  are recorded one row per missed time, with the time it was scheduled for
  and **Missed:** plus the offline window.
- Each failure stays one row: multi-line errors are folded onto it, very
  long reasons are cut at 1,000 characters, and characters that would break
  the table (`|`) or be hidden by a viewer (`<`) are escaped.
- The list itself lives in Home Assistant's storage
  (`.storage/log_doctor.failures`); editing the Markdown file by hand has
  no effect and is overwritten on the next change - use the Log Doctor
  panel instead.
- Failures (open and archived) older than the report retention window
  (default 30 days) are pruned after each daily scan, like old report
  files. At most 10,000 are kept; beyond that the oldest are dropped.
- Upgrading: failures already in the Markdown file from version 0.16.0, or
  in the plain-text `automation_failures.log` from 0.14.0-0.15.x, are
  imported into the list (as open) on the first start after updating.

## Supervisor-managed logs

On Home Assistant OS or Supervised, the Settings → System → Logs page
covers more than just Home Assistant Core - Supervisor, Host, the DNS/
Audio/CLI/Multicast plugins, and each add-on all keep their own separate
logs, none of which are plain files Home Assistant Core can read. Log
Doctor reaches them the same way that Settings page does: through the
Supervisor's API, using Home Assistant's own connection to the Supervisor
(from its Supervisor integration - over the Supervisor's Unix socket on
current releases). There's no token or extra setup needed on your end, and
Log Doctor never uses the `SUPERVISOR_TOKEN` itself, whose use is
deprecated (Home Assistant raises a Repairs issue when something calls the
Supervisor with it).

That connection is internal to Home Assistant, so if a release changes it
(or the Supervisor integration isn't set up), Log Doctor skips these logs
rather than failing: the scan carries on with `home-assistant.log`, the
header warns that a log source couldn't be read, the last scan's details on
Settings say why ("Supervisor, Host and add-on logs: unavailable"), and the
Search page says these logs couldn't be searched.

A couple of things are different for these sources compared to
`home-assistant.log`:

- Each fetch only returns a bounded tail of recent log lines (up to the
  last 1000, via Supervisor's `lines` parameter - its own default without
  that is just 100), not a full history, so there's no separate "lookback
  window" for them - Log Doctor just checks the current tail every scan.
  Log Doctor asks for every source's lines with the time each was logged
  (the Supervisor's `verbose` format - in UTC from older Supervisors, with
  its offset such as `+01:00` from newer ones), converts that to your local
  time and, like `home-assistant.log`, only counts lines logged since the
  last scan, so a line still in the tail isn't counted again on every scan
  (and restart messages among them land on
  [Startup & shutdown](#startup--shutdown)). A line that still comes with
  no time of its own (an older Supervisor, or an add-on's own lines) is
  counted at the scan's time, and never moves an entry between the Log
  review and Startup & shutdown, since when it was really logged is
  unknown. Such lines are only counted once: lines already in the source's
  previous fetch are skipped (matched by their text, as many times as they
  appeared then, so a line logged again since is still counted). Repeat
  entries are still deduped by the same "already reported" tracking as
  everything else, so you won't get renotified for the same ongoing issue
  every day.
- Home Assistant Core's own structured `LEVEL (thread) [logger] message`
  format is only guaranteed for Core and Supervisor (which uses the same
  logger; recognized with or without a journal time in front). Host,
  plugin, and add-on logs can be formatted however that process chooses,
  so Log Doctor goes by the level a line states itself where it has one -
  `level=warning` (containerd, Docker and other Go programs),
  `"level": "error"` (JSON), or a leading `INFO:` / `[WARNING]` (add-ons
  using bashio, Python) - so an info line that merely mentions "warning"
  or "error" isn't flagged. Only lines without a level fall back to a
  best-effort scan for the words `ERROR`, `WARNING`, `CRITICAL` or
  `FATAL`, as standalone words: `Warning:` counts, but a name like
  `io.containerd.warning.v1` or `error-handler` doesn't. The exception is the
  [GDrive Backup Utility](#backups) add-on (slug ending `hass_gdrive_backup`,
  or named "GDrive Backup Utility"): it always logs in the structured format
  from v0.9.0 on, so only structured lines are read from it and anything
  else - such as lines from older versions - is ignored.
- Home Assistant Core's own log entry is deliberately skipped here, since
  Log Doctor already reads the complete `home-assistant.log` file directly
  (a fuller history than this endpoint's bounded tail).

The scan summary in every report lists exactly which sources were checked
and how many lines each returned, so you can always see what was covered.

## Retained reports

Every scan writes its full Markdown report to
`<config>/logdoctor/reviews/` — one timestamped file per run
(`log_doctor_report_2026-09-15_080000.md`), plus a `latest.md` that always
mirrors the most recent one. This is what survives after the persistent
notification is dismissed or gets overwritten by tomorrow's scan: open the
folder with the Studio Code Server / File editor add-on, Samba, or SSH to
see the full history, including every "nothing found" run and exactly what
was checked. Files older than the configured retention window (default 30
days) are pruned automatically; `latest.md` is never pruned. When scans
run **every** so many minutes or hours, a scan that finds nothing only
updates `latest.md` rather than each leaving a file of its own. This is also
the file the [investigation stage](#investigation-stage) and the
[companion app](#companion-app) both read.

Log Doctor's files are laid out like this:

```
<config>/logdoctor/
├── automation_failures.md       (see Automation failure log)
└── reviews/
    ├── log_doctor_report_2026-09-15_080000.md
    ├── latest.md
    ├── latest.findings.md       (from the investigation stage)
    ├── weekly_digest_2026-09-15.md
    └── weekly_digest.md         (the latest weekly digest)
```

Before version 0.15.0 everything was kept flat in
`<config>/log_doctor_reports/`. On the first start after updating, those
files are moved into the layout above automatically and the old folder is
removed. A file is never overwritten: if one with the same name already
exists in the new place, the old copy is left where it was (and a warning
is logged).

## Investigation stage

When an OpenAI API key is configured **and** the `switch.log_doctor_auto_
investigate` entity is on (on by default), Log Doctor automatically
researches every anomaly in each scan's report - right after the scan
finishes, against the report it just wrote - using the same approach as
the [companion app](#companion-app): an OpenAI model (`gpt-6-astra` unless
you choose another in [Settings](#settings)) with web search enabled, asked to explain what each error means, what's likely
causing it, and how to troubleshoot or resolve it.

Investigating isn't free - it's one OpenAI call per anomaly, every scan.
The **Auto-investigate** switch lets you pause that without clearing the
API key: flip it off to stop automatic runs (e.g. while iterating on
something noisy that's generating lots of anomalies), then back on when
you want them again. Its state persists across restarts. This is separate
from the OpenAI API key setting: the key is what makes investigation
*possible*, the switch is whether it *actually runs* right now.

This runs as its own background step, separate from the scan itself, so a
slow investigation (one OpenAI call per anomaly) never delays the scan's
own notification or the `scan_now` service call returning. When it
finishes, it posts its **own persistent notification** - distinct from the
scan's - whether it found something, had nothing to investigate, or
failed (e.g. a bad API key, or a model OpenAI no longer offers - choose
another in Settings), so you always know the stage ran. Findings
are written to disk next to the report, the same way the report itself is:
`log_doctor_report_*.findings.md` per run, plus a `latest.findings.md` that
always mirrors the most recent one, pruned on the same retention window as
reports.

The **max anomalies investigated per scan** setting (default 15) caps how
many OpenAI calls one scan can trigger - anomalies beyond the cap are
simply skipped for that run (noted in the notification), not queued or
carried over.

This is entirely optional - leave the OpenAI API key blank and Log Doctor
behaves exactly as it does without it, reporting only raw data and its
built-in knowledge-base matches. Automatic investigation and the companion
app are independent of each other; use one, the other, or both.

## Companion app

`companion/log_doctor_companion.py` is a separate command-line script -
not part of the Home Assistant integration, and not installed by it. Run
it on your own machine, whenever you want, against a report Log Doctor
wrote. There's a command-line version and a desktop GUI version - both
share the same research logic.

```bash
cd companion
pip install -r requirements.txt
```

### GUI

```bash
python log_doctor_companion_gui.py
```

A small window (built with Tk, part of the Python standard library - no
extra install) with:

- **Input report** — **Browse...** opens a file picker for the markdown
  report (starts in `logdoctor/reviews/` if that exists next to where
  you ran it from, or the older `log_doctor_reports/`). Picking a report
  lists its anomalies below as checkboxes.
- **Output file** — defaults to the input file's own folder (e.g.
  `latest.md` → `latest.findings.md`), with its own **Browse...** to save
  somewhere else instead.
- **Anomalies** — every anomaly in the report, each with its own
  checkbox (checked by default), plus **Select all** / **Select none**.
  Uncheck anything you've already investigated or don't care about, so
  you only spend OpenAI credits on the ones you actually want researched.
- **Investigate selected** — researches only the checked anomalies,
  showing progress and a running log as it goes.
- **View output** — enabled once processing finishes; opens the findings
  file in your system's default app for it.

### Command line

```bash
python log_doctor_companion.py
```

With no argument it prompts for a report path (defaulting to
`logdoctor/reviews/latest.md` if that exists), or pass one directly:

```bash
python log_doctor_companion.py /path/to/logdoctor/reviews/latest.md
```

### What it does

For each anomaly in the report, it asks an OpenAI model (`gpt-6-astra`,
OpenAI's flagship reasoning model) - with web search enabled, so it can
check the Home Assistant docs, GitHub issues, the Community forum, and
anywhere else that's relevant - to explain what the error means, what's
likely causing it, and how to troubleshoot or resolve it. Results are
written to a findings file next to the report (e.g. `latest.findings.md`),
one section per anomaly.

It needs an OpenAI API key, set as the `OPENAI_API_KEY` environment
variable:

- **Get a key**: [platform.openai.com](https://platform.openai.com) →
  **Settings → API Keys** → Create new secret key.
- **Temporary (current PowerShell window only)**:
  ```powershell
  $env:OPENAI_API_KEY = "sk-your-key-here"
  ```
- **Permanent (persists across reboots/new terminals)**:
  ```powershell
  setx OPENAI_API_KEY "sk-your-key-here"
  ```
  `setx` doesn't affect terminals/apps already open - close and reopen
  them afterward. You can also set it via **Start menu → "environment
  variables" → Edit environment variables for your account → New...**
  under "User variables".

Each run calls the OpenAI API once per anomaly in the report (with web
search) - cost scales with how many distinct anomalies are in the report,
not with log size.

## Entities

| Entity | Description |
| --- | --- |
| `sensor.log_doctor_anomalies` | State = number of anomalies found in the last scan, not counting backup problems (those are in `backup_problems` and the panel's [Backups](#backups) view). Attributes include the full anomaly list (message, count, level, known fix if matched in the built-in knowledge base, first/last seen), scan stats (lines read, knowledge-base matches), which log sources were checked and how many lines each returned (`sources_checked`), the full report text (`last_report`), and the path to that run's retained report file (`report_file`). |
| `button.log_doctor_scan_now` | Triggers an immediate scan outside the daily schedule. |
| `switch.log_doctor_auto_investigate` | On by default. Turns the automatic [investigation stage](#investigation-stage) on or off after each scan; only has any effect when an OpenAI API key is configured. State persists across restarts. |

## Services

- `log_doctor.scan_now` — run a scan immediately.
- `log_doctor.clear_history` — forget which anomalies have already been
  reported, so the next scan reports everything as new.
- `log_doctor.send_weekly_digest` — send the [weekly digest](#weekly-digest)
  now.

## Diagnostics

**Settings → Devices & services → WP Log Doctor → ⋮ → Download
diagnostics** saves what Log Doctor is set to and the state of what it
keeps - list sizes by tab and type, the last scan's summary, the recent
restarts, the Insights counts kept, flapping devices - for troubleshooting
Log Doctor itself (for example to attach to a GitHub issue). The OpenAI API
key is redacted, and no log messages, names or entity ids are included.

## Tests (for maintainers)

`tests/` holds a pytest suite for the parts that are easiest to get wrong -
log parsing, restart classification, the lists' pruning and ignore/monitor
rules, automation run updates, untimed Supervisor lines, the Insights
counts, stopped automations, flapping devices, the weekly digest and
diagnostics. It runs against Home Assistant itself (no
pytest-homeassistant-custom-component needed):

```bash
pip install -r requirements_test.txt
pytest
```

The [Tests workflow](.github/workflows/tests.yml) runs it on every push and
pull request.

## Releasing updates (for maintainers)

HACS tracks updates for this integration via GitHub Releases, not just
commits to `main` — it compares the latest release tag against the
`version` in the installed `manifest.json` to decide whether to show an
update. Releases are created automatically by the
[Release workflow](.github/workflows/release.yml): on every push to
`main`, it reads `"version"` from `manifest.json` and, if there's no
matching `v<version>` release yet, creates one (with auto-generated notes).
So each time a change should be installable as an update:

1. Bump `"version"` in `custom_components/log_doctor/manifest.json`
   (semantic versioning, e.g. `0.2.0` → `0.3.0`).
2. Push to `main`.

Pushes that don't change the version are a no-op for the workflow. It can
also be run by hand from the repository's **Actions** tab. If it fails
with a permissions error, allow "Read and write permissions" under
**Settings → Actions → General → Workflow permissions**.

Without a release, HACS still sees the repository but has nothing to
compare against, so it won't surface a clean "update available".

## Why "report only"

Automatically "fixing" a Home Assistant issue found in a log is risky:
the same error message can have different root causes, and the wrong
automated change could take your home automation offline. Log Doctor is
designed to save you the time of *finding* a problem in a sea of log
lines, and the companion app to save you the time of *researching* it —
while leaving the judgment call of *whether and how* to act on every fix
entirely up to you.
