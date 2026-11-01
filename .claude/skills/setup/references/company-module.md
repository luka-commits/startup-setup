# Optional company module

Reuse the company-module and dashboard choices made before equipment in Step 2.45;
never ask them a second time. A no keeps the personal workspace unchanged. Confirm
`context/config.yaml → company_module.enabled` and `dashboard.enabled` match the answers.
For an enabled company module, the proposed simple default is `dashboard.enabled: false`;
record the owner's answer, not an inferred preference. Resume from explicit recorded choices
if setup was interrupted. The owner can enable the module later by asking in ordinary chat;
this procedure is also documented in `SETUP.md` after this skill archives itself.

If yes, fill `context/company/company.md`, `pricing.md`, `knowledge.md` and `processes.md`
from confirmed owner material. Unknown prices stay "ask the owner". Ask for owner-written
originals to establish company voice, and approved logos, colors, fonts and example
documents for `context/company/design/assets/`; record their sources in the design README.
No invented facts or brand. Ask which account mode to use, default `crm`: "CRM mode
keeps lead records in HubSpot; repo mode keeps account files here." Record
`company.accounts_source: crm` or `repo` in config. Only repo mode uses
`accounts/README.md` and its template; CRM mode creates no local lead records, mail
copies, lead lists or per-lead call notes, and keeps at most one task line in STATUS.
Generated offers/one-pagers in CRM mode go to `projects/<slug>/outputs/` or `_tmp/`.

Use the connection procedure in `reference/mcp.md`: the user connects their own Microsoft
365 account and HubSpot for CRM mode (optional in repo mode). Discover actual read/search/draft tools and verify
the mailbox identity, inbox, sent and drafts access with pagination. HubSpot is read-only;
no CRM write without explicit OK for that step. Missing access is blocked, not ready.
Record verified identity as `company_module.mailbox`; ask for the initial source window
and store its timezone-qualified timestamp as `company_module.initial_since`.

Offer a draft-only smoke test; perform it only with the owner's OK and verify its real
Outlook draft ID and readback. `/reply` does business replies; `/email` stays personal.
The owner sends. Never write the calendar.

Offer background operation separately: explain that this grants standing permission to
read business mail and create Outlook drafts when a mail arrives, plus one daily sweep. Record a yes
as `company_module.background_inbox: true`; a no leaves it false. Headless read/draft
allow rules must be configured explicitly by the user using exact tool names from
`/mcp` or ToolSearch and tested; interactive access
alone proves nothing about background access. Denied tools mean blocked.

First ask: "Is this the machine that runs in the background?" Offer any installer or
preview only on yes. The laptop runs setup normally and never installs jobs. Knowledge
flows from laptop pushes to runner pulls; follow Laptop + always-on Mac in `SETUP.md`.
The installer records `background.host` from LocalHostName and refuses another host.
Background writes only ignored state and Outlook drafts/self-mail, never tracked files.

Only on the runner Mac, offer `reference/scripts/inbox-install --dry-run`: an Apple Mail rule
starts intake on arrival, and one weekday sweep runs at `morning_mail.time` minus 00:10.
Apple Mail must be running with the business account. After explicit installation,
walk through Mail → Settings → Rules → Add Rule → Every Message → Run AppleScript →
mail-trigger, restricted to that business account. Never create the rule silently.
Only the user's explicit decision to install permits `reference/scripts/inbox-install`.
Never install silently. `--uninstall` removes this workspace's job. Other platforms keep
manual `/inbox`; name the unavailable launchd option. Logs live under `_tmp/`.
Include enabled/declined, context gaps, verified access, draft test and scheduling state
in Step 8's summary. An offered installer is not an active background run.

Offer the morning brief separately: "Would you like one morning briefing sent to your
own address on weekdays? Customer replies still stay drafts." If yes, confirm ownership
of `morning_mail.to` against `user.email` or `user.own_addresses`, record enabled/time in
config, and follow `reference/morning-mail.md` for the user's own Microsoft 365 connector.
Discover its exact read/draft/send tool names with `/mcp` or ToolSearch and configure
explicit headless allow rules. Set `MORNING_READ_TOOLS` and the single `MORNING_SEND_TOOL`
on the runner. The organisation may disable the send tool; its administrator must enable
it, otherwise the brief is blocked, never silently skipped. The one-use PreToolUse guard
still denies customer sending. On the runner only, preview both installer plists; explain that only explicitly
enabled jobs install, and only after the owner chooses to run the installer. Only that
installed morning brief may send to self; nothing else is ever sent. It reads calendar,
mail, tasks and reachable pipeline data without creating drafts or changing tasks/CRM.
Missing sources are named Not checked. Confirm schedule, consent and offline/live test
state separately in the summary; no live send is implied by setup or a dry-run.

