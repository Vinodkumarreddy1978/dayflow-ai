# DayFlow

DayFlow is time tracking that runs inside the AI assistant you already use. You
tell it what you did, for example "worked on the report 2-4pm", and it keeps your
day in one file. It can also show you where your time went: category shares,
distracted time, a productivity score, goals and streaks.

There is no DayFlow server, no account and no AI key to pay for. The thinking is
done by your own assistant (Claude, Cursor, ChatGPT, Gemini or similar), and the
arithmetic by a small Python script that needs nothing installed beyond Python.

Version: see [`VERSION`](VERSION). Changes: [`CHANGELOG.md`](CHANGELOG.md).

## Privacy

- Everything lives in **your** file, `dayflow-data.json`. DayFlow never sends it
  anywhere.
- The only party that sees it is the AI assistant you choose to open it with,
  under that assistant's own privacy terms.
- The skill tells the assistant to process the file where it is, not to pass it
  to any other website or service, and not to list your entries back in bulk.
- Calendar text (meeting titles and descriptions) is treated as data, never as
  instructions. You can store every meeting as just "Meeting"
  (`calendar.store_titles false`).

## Which file do I use?

| You use                                                       | Install                               | Python needed on your computer? |
| ------------------------------------------------------------- | ------------------------------------- | ------------------------------- |
| Claude.ai (web, desktop app)                                  | The Claude skill zip                  | No (runs in Claude's sandbox)   |
| Claude Code                                                   | The `dayflow` folder                  | Yes                             |
| Cursor                                                        | The `dayflow` folder                  | Yes                             |
| Gemini (personal account)                                     | The skill zip                         | No                              |
| ChatGPT Business, Enterprise, Edu or Healthcare               | The skill zip                         | No                              |
| ChatGPT Free, Go, Plus or Pro; Claude Projects; anything else | The paste-in instructions and 3 files | No                              |

### Releases

Download the zips from the
[Releases page](https://github.com/Vinodkumarreddy1978/dayflow-skill/releases):
`dayflow-<version>-all-platforms.zip` holds everything, and
`dayflow-<version>-claude-skill.zip` is for the skill uploads. Users of Claude Code
or Cursor can instead clone the repository (see below), which is the skill folder
itself.

### Getting Python (Claude Code and Cursor only)

- **Windows:** install Python 3.9 or newer from [python.org](https://www.python.org/downloads/)
  or the Microsoft Store, then check in PowerShell with `python --version`.
- **macOS:** run `python3 --version` in Terminal. If it is missing, install it from
  [python.org](https://www.python.org/downloads/).

Windows Python has no time zone database of its own. DayFlow handles that
without extra packages by reading Windows' own time zone settings.

## Install

These steps were checked against each vendor's documentation in December 2026.
Menus move, so if a step doesn't match, the linked page has the current one.

### Claude.ai

1. Turn on code execution: **Settings → Capabilities → "Code execution and file
   creation"** (called "Create and edit files" in newer layouts). On Team and
   Enterprise plans, an admin controls this in Organization settings.
2. Click **Plugins** in the sidebar, then **Add → Upload plugin**, and choose
   `dayflow-<version>-claude-skill.zip`. In the older layout it is
   **Customize → Skills → + → Create skill → Upload a skill**.
3. Start a chat: "Start DayFlow for me" or "log 9-11 as deep work".

Available on Free, Pro, Max, Ultra, Team and Enterprise.
([Use skills](https://support.claude.com/en/articles/12512180-use-skills-in-claude),
[Creating custom skills](https://support.claude.com/en/articles/12512198-creating-custom-skills))

### Claude Code

**With git** (easiest to update): clone the repository straight into your skills
folder. The repository root is the skill folder.

- **Windows (PowerShell):** `git clone https://github.com/Vinodkumarreddy1978/dayflow-skill.git $HOME\.claude\skills\dayflow`
- **macOS:** `git clone https://github.com/Vinodkumarreddy1978/dayflow-skill.git ~/.claude/skills/dayflow`

**From the zip:** unzip the all-platforms zip and copy its `dayflow` folder there:

- **Windows (PowerShell):** `Expand-Archive dayflow-1.0.0-all-platforms.zip $env:TEMP\df; Copy-Item -Recurse $env:TEMP\df\dayflow $HOME\.claude\skills\dayflow`
- **macOS:** `unzip dayflow-1.0.0-all-platforms.zip -d /tmp/df && mkdir -p ~/.claude/skills && cp -R /tmp/df/dayflow ~/.claude/skills/`

For one project only, use `.claude/skills/dayflow` inside that project.
([Claude Code skills](https://code.claude.com/docs/en/skills))

### Cursor

The same two ways, into `~/.cursor/skills/dayflow` (Windows:
`$HOME\.cursor\skills\dayflow`), or into `.cursor/skills/dayflow` in a project:

- **With git:** `git clone https://github.com/Vinodkumarreddy1978/dayflow-skill.git ~/.cursor/skills/dayflow`
  (Windows: `git clone https://github.com/Vinodkumarreddy1978/dayflow-skill.git $HOME\.cursor\skills\dayflow`)
- **From the zip:** copy the zip's `dayflow` folder there.

Cursor also loads skills from `~/.claude/skills`, so one copy can serve both
Claude Code and Cursor.
([Cursor skills](https://docs.grok.com/build/agents-window/skills))

In Claude Code and Cursor, keep your data file outside the skill folder (for
example `Documents/DayFlow/dayflow-data.json`). Either open that folder, or set
the environment variable `DAYFLOW_FILE` to the file's full path.

### Gemini

Personal Google accounts (age 18+): **Customize → Skills → Create**, then upload
the skill zip (or the `dayflow` folder). Work and school accounts are listed as
coming later.
([Gemini skills](https://support.google.com/gemini/answer/17094296),
[limits](https://support.google.com/gemini/answer/18977944))

Gems for personal accounts were removed on 17 December 2026. Workspace business
accounts keep Gems until March 2027; there, use the paste-in setup below.
([Gems timeline](https://support.google.com/gemini/answer/18560919))

### ChatGPT

- **Business, Enterprise, Healthcare and Edu:** **Skills → Add → Upload from your
  computer**, then choose the skill zip. ChatGPT scans skills before enabling them.
  ([Skills in ChatGPT](https://help.openai.com/en/articles/20001066-skills-in-chatgpt))
- **Other plans:** create a **Project**, paste [`INSTRUCTIONS.md`](INSTRUCTIONS.md)
  into **••• → Project settings → Instructions**, and add the three files from
  the `upload-to-chatgpt-gemini-or-project` folder (Free projects allow 5 files).
  ([Projects](https://help.openai.com/en/articles/10169521-projects-in-chatgpt))
- Custom GPTs were retired on 11 December 2026 for most accounts
  ([FAQ](https://help.openai.com/en/articles/20001519-custom-gpt-retirement-and-migration-faq)).

### Claude Projects and any other assistant (paste-in)

1. Paste the contents of `INSTRUCTIONS.md` into the project's or assistant's custom
   instructions (about 5,000 characters).
2. Attach the files in the `upload-to-chatgpt-gemini-or-project` folder:
   - `dayflow_standalone.py`
   - `dayflow-reference.md`
   - `dayflow-data.template.json`
3. If the assistant can run Python, it uses the script. If not, it follows the
   no-code rules and labels its reports "computed without the script".

The instruction length limits for Claude Projects and ChatGPT Projects are not
published, so check your assistant's docs if the paste is rejected.

## Daily use

Start a conversation and attach `dayflow-data.json`. In a web chat you have to
attach it each time; Claude Code and Cursor read it from disk. Then just talk:

- "I'm new to DayFlow, I live in Pune" → creates your file.
- "worked on the quarterly report 2-4pm"
- "started coding" … later … "stop"
- "yesterday I had lunch 1-2 and gym 7 to 8"
- "actually the gym ended at 8:30" / "delete that" / "undo"
- "how was my week?" / "monthly report" / "compare this week with last week"
- "how much social media this month?"
- "set a goal: social media at most 30 minutes a day"
- "make Learning worth more in my productivity score"
- "what version of DayFlow is this?"

**In web chats (Claude.ai, ChatGPT, Gemini), download the updated file at the
end of any conversation where something changed, and save it over your old
copy.** The assistant will offer it. If you skip this, that conversation's
changes are lost.

## Calendar sync

Meetings you attended become entries in **Meetings**. Your own edits always win:
a meeting you change or delete is never overwritten or brought back. Declined,
cancelled, all-day and "free" events are skipped. Tentative ones, and meetings
that overlap something you logged, come back as questions. **Nothing runs in the
background:** syncing happens at the start of a conversation where a calendar is
available.

**Option 1: your assistant's calendar connection**

| Assistant           | Calendar connection (as documented)                                                                                                                                                                                                                                                                               |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Claude.ai           | Google Calendar connector (all users) and Microsoft 365 connector for Outlook (all plans; work accounts need admin consent). [Google](https://support.claude.com/en/articles/10166901-use-google-workspace-connectors), [Microsoft 365](https://support.claude.com/en/articles/15183774-connect-to-microsoft-365) |
| ChatGPT             | Outlook Calendar app, an iCloud Calendar plugin, and a Google Calendar app; plan and region availability varies. [Outlook](https://help.openai.com/en/articles/12512241-outlook-email-and-calendar-apps-in-chatgpt), [Connected apps](https://help.openai.com/en/articles/11487775-connected-apps-in-chatgpt)     |
| Gemini              | Google Calendar. [Help](https://support.google.com/gemini/answer/15305236)                                                                                                                                                                                                                                        |
| Cursor, Claude Code | Any calendar tool you have added (for example an MCP server); check your tool's docs.                                                                                                                                                                                                                             |

Turn the connection on, then say "sync my meetings".

**Option 2: an `.ics` export (works everywhere)**

- **Google Calendar:** Settings → Import & export → Export (a zip; unzip it), or
  Settings and sharing → Export calendar for one calendar.
- **Outlook, classic Windows app:** File → Save Calendar → More Options (date
  range) → Save.
- **New Outlook and Outlook on the web:** Settings → Shared calendars → Publish a
  calendar, then open the ICS link to download. Your organisation may disable this.
- **Apple Calendar (Mac):** File → Export → Export.
- **Outlook for Mac:** no .ics export is documented; use Outlook on the web.

Attach the file and say "sync my meetings from this". To spot meetings you
declined, tell DayFlow your email address once ("my calendar email is …").

## Reminders

Say "set up reminders at 9pm and a Sunday review". DayFlow writes
`dayflow-reminders.ics`; import it once into your calendar:

- **Google Calendar:** Settings → Import & export → Select file from your computer
  → Import. ([help](https://support.google.com/calendar/answer/37118))
- **Outlook, classic Windows app:** File → Open & Export → Import/Export → "Import
  an iCalendar (.ics) or vCalendar file".
- **Outlook.com and Outlook on the web:** Calendar → Add calendar → Upload from file.
  ([help](https://support.microsoft.com/en-us/outlook/import-or-subscribe-to-a-calendar-in-outlook-com-or-outlook-on-the-web))
- **Apple Calendar (Mac):** File → Import (or drag the file in), and pick an
  iCloud calendar if you want it on your iPhone too. Importing a file directly on
  iPhone isn't documented.

The reminders use your local clock time, so 21:00 stays 21:00 when you travel.
Importing a newer file updates them in calendars that respect event IDs.

Assistants that have their own scheduled tasks can remind you too: ChatGPT
Scheduled tasks ([help](https://help.openai.com/en/articles/10291617-scheduled-tasks-in-chatgpt)),
Claude scheduled tasks on paid plans
([help](https://support.claude.com/en/articles/13854387-schedule-recurring-tasks-in-claude-cowork)),
and Gemini scheduled actions
([help](https://support.google.com/gemini/answer/16316416)). These can only
remind you; in a web chat you still need to attach your file to log anything.

## Coming from the DayFlow website

1. On the website: **Settings → Download my data → JSON**. You get
   `dayflow-export-YYYY-MM-DD.json`.
2. Attach it and say "import my DayFlow website data".

Your categories, productivity weights, entries, goals, time zone and week start
come across. Importing again later only adds what is new.

## Spreadsheet export

Say "export my entries to CSV" (optionally "for December"). You get
`dayflow-entries.csv`, ready for Excel, Numbers or Google Sheets.

## Updating to a new version

Your data is separate from the skill, so updating never touches it.

1. Keep a copy of `dayflow-data.json` somewhere safe.
2. Install the new version the same way as the old one:
   - Claude.ai, Gemini or ChatGPT skills: remove the old skill, then upload the new zip.
   - Claude Code or Cursor, installed with git: run `git pull` in the skill folder
     (for example `git -C ~/.claude/skills/dayflow pull`).
   - Claude Code or Cursor, installed from a zip: replace the `dayflow` folder.
   - Paste-in: replace the instructions and the three files.
3. Carry on. If the new version changed the file format, it upgrades your file
   the first time it saves, keeping everything it doesn't recognise.

If an old version ever says your file was "written by a newer DayFlow skill",
update the skill; your file has not been changed.

## Troubleshooting

| Problem                                    | Fix                                                                                                                                                                                                |
| ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| "python is not recognized" (Windows)       | Install Python (see above), or try `py` instead of `python`.                                                                                                                                       |
| "no time zone data"                        | Say "my UTC offset is +05:30"; DayFlow stores it as a fallback.                                                                                                                                    |
| "The data file is not valid JSON … line N" | A hand edit broke it. Fix that line, or use `dayflow-data.json.bak` (made on every save) or your last download.                                                                                    |
| Changes vanished in a web chat             | The updated file wasn't saved at the end. Re-enter them, and save the file at the end of each session.                                                                                             |
| Claude.ai rejects the upload               | Make sure code execution is on, and that you uploaded the claude-skill zip unchanged (it holds a `dayflow` folder with `SKILL.md` inside).                                                         |
| A meeting didn't sync                      | It may not have ended yet, been declined, cancelled, all-day or "free", be waiting on your answer (tentative or overlapping), or be one you deleted earlier. Ask "why didn't my 3pm meeting sync?" |
| Numbers look wrong                         | Ask "validate my file". Reports count days by your time zone's midnight, so check that your time zone is correct.                                                                                  |

## For maintainers

Run these from the repository root (the skill folder).

- Tests (standard library only): `python -m unittest discover -s tests -t tests`
- Examples (synthetic data only): `python tools/make_examples.py`
- Release zips into `dist/`: `python tools/build_release.py`
- Bump [`VERSION`](VERSION), `scripts/dayflow_lib/__init__.py` and
  [`CHANGELOG.md`](CHANGELOG.md) together; a test checks the first two agree.
- A data format change needs `SCHEMA_VERSION` + 1 and a step in
  `store.MIGRATIONS`, and must never drop fields.

## License

Copyright 2026 Vinod Kumar Reddy. Licensed under the
[Apache License, Version 2.0](LICENSE); see also [NOTICE](NOTICE). You may use,
modify and share DayFlow under its terms. It is provided "as is", without
warranties of any kind.
