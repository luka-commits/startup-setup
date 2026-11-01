Used only with `company.accounts_source: repo` (`accounts_source: repo`).

# Accounts

The default `accounts_source: crm` keeps lead/customer records in HubSpot, read-only.
Do not create account files, mail copies, lead lists or per-lead call notes in the repo.
The only local lead tracking is at most one task line in `context/STATUS.md`, such as
"reply draft ready: <company>, <subject>"; draft details stay in Outlook. Generated
offers and one-pagers belong in `projects/<slug>/outputs/` or `_tmp/`, not `accounts/`.
Missing CRM access is a named gap; no CRM write without explicit OK for that step.
The rest of this document applies only to repo mode.

Create a file when there is real material: a conversation, research or a deliverable.
A CRM record alone does not create a folder. An unanswered possible lead still gets a
task and draft immediately; an account file is not a prerequisite.

Copy `_template/` to `accounts/<pipeline>/<slug>/` and rename `account.md` to `<slug>.md`.
Only the pipeline becomes a folder, never the changing stage. Keep stable deal IDs;
company name or domain alone cannot distinguish multiple deals.

## One file per case

The account file holds current state, contacts, open promises and curated history.
Use separate linked files or clearly separate deal sections when one company has several
deals. Never merge their stages, prices, promises or sources by name alone.
Current actionable tasks live only in `context/STATUS.md`; link them from the account.
Replace current state instead of growing a diary. Keep history concise and link originals.

Store immutable mail originals in `mails/`, transcripts in `calls/`, and source documents
and versioned deliverables in `documents/`. Preserve message/thread IDs, direction,
participants, timestamps, source links and attachment completeness. Technical thread IDs
win over subject matching; label any uncertain assignment. Drafts are preparation,
not contact. Future appointments do not count as completed contact.

## Evidence and authority

Each status, price, owner and last substantive contact needs a source and timestamp.
Classify work as active, dormant (with a resumption condition), or unresolved; missing
evidence does not prove inactivity. Keep originals unchanged and distinguish draft,
reviewed, and actually sent output. Never delete customer material on your initiative.
HubSpot may fill a concrete source gap read-only; no CRM write without explicit OK.
