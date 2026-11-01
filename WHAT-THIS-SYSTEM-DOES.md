# What this system does — and what it doesn't

One page of plain talk so that you (and anyone who asks you) know exactly what happens here. If you are unsure whether you are allowed to use this: read this, and when in doubt ask whoever decides about tools and data at your place (management, IT, data protection). Better to ask beforehand than to explain afterwards.

## What it is

A **personal work folder for Claude Code**: text files with your projects, tasks and notes, plus a few instruction sets (skills) that tell Claude how to build you a briefing in the morning and how to file things.

**It is not a finished product and not a service someone runs for you.** It is a setup you received and that you hold in your own hands. The responsibility for which company data you use with AI stays with you and with your own rules, exactly as with any other Claude use. If there is a policy on this at your place, it applies; this document does not replace it.

## Where your data is processed

**Through your own accounts.** This package has no server or database of its own. It uses
your Claude access and connected services; the optional installed morning brief uses your
own Microsoft 365 connector to send only to your own configured address. Workspace backup, if enabled,
uses your private repo.

The runners execute on your machine; connected mail and CRM remain in your own services.
With `company.accounts_source: crm` (default), lead records stay in HubSpot and Outlook;
no local account files, mail copies, lead lists or per-lead call notes are created. Only
interactive task line may track a reply. Background never writes that line. Generated offers, briefs and temporary mail artifacts
use project outputs or `_tmp/`. Only `repo` mode uses `accounts/`. The dashboard remains a
local file. Your provider access and workspace backup are controlled by you.

Concretely that means: **if your Claude Code use is fine, this package changes nothing about the data situation** — it only structures what you would show Claude anyway. What is new here nonetheless: Claude routinely accesses your mailbox instead of only what you paste in piece by piece. That is exactly why the next section is here.

## What it reads

| What | When | How |
|---|---|---|
| **Your mails** | only with `/morning` or when you ask for it | Contents are only read. The only thing written back is a tag ("AI-Triaged") on the mails already gone through, so that they are not read again tomorrow. What this tag is called depends on the mail program (in Outlook a category, elsewhere a label). Nothing is moved, deleted, answered or marked as read. Can be switched off via `mail.tag_processed: false` in `context/config.yaml`. Asks for permission again in every new session — you can say no every time. |
| **Your calendar** | as above; also the explicitly installed morning mail | Read-only. Appointments only, no changes. |
| **Company mail and CRM** | optional, separately consented inbox/morning jobs | Inbox creates reply drafts. Morning mode reads only and reports missing sources as Not checked. CRM writes require explicit approval per step. |

The business inbox runs when a mail arrives through an Apple Mail rule, plus one daily
weekday safety sweep before the morning brief. Apple Mail must be running with the
business account; Claude still reads through Microsoft 365. No message content is passed
as a command, and no repeating inbox polling schedule is installed.
Only `background.host` runs the jobs. The laptop edits/pushes knowledge; the runner only
pulls a clean checkout with `--ff-only`, warning if sync is unavailable. It never publishes
or writes tracked tasks/account material in background. Local background writes are
ignored technical state and temporary artifacts; drafts and the own-address morning
brief stay in the user's mail services.
| **Documents** | only the ones YOU actively put in | e.g. transcripts, minutes, papers in `inbox/` |
| **The files in this folder** | always | Your projects, tasks, notes — that is its memory. |

**Sensitive topics are detected and left out — the typical cases.** If the system recognizes a mail as an HR, salary, bonus or performance topic (by keywords and by known HR senders), it never lands in the briefing, never in the dashboard and is never processed into a draft. It only counts them ("3 sensitive mails — have a look yourself") and keeps its hands off.

**That is not a guarantee.** The detection runs on a keyword and sender list, not on understanding: a subject line like "About your conversation next week" hits none of the keywords and is treated entirely normally. If a topic is sensitive for you, don't rely on the automatic system — you can extend the list in `reference/mail-triage-rules.md` at any time (or tell Claude to do it).

## What it NEVER does

- **Never send customer replies.** They stay drafts; you press send. One explicit exception:
  the morning information brief can send to the configured own address only, after you
  enable and install it. Other recipients are refused. It never creates drafts or changes
  tasks/CRM/calendar. A send guard and daily ledger block other recipients, duplicate and
  unresolved sends. Your organisation may disable the connector's send tool; your admin
  must enable it, otherwise the brief is blocked. Headless read, draft and send tools need
  explicit allow rules using their exact names, found through `/mcp` or ToolSearch.
- **Never create, change or cancel appointments.** The calendar is read only.
- **Never touch files that have nothing to do with this folder.** Writing happens in four places: into this folder, into your **drafts folder in the mail program** (the draft you check), as a **tag on mails gone through** (see the table above, can be switched off), and for the draft mechanism itself into the subfolder **`_tmp/`** — that is where Claude puts the short script that opens the draft in the mail program. Always the same file name, overwritten with every draft: never more than one such script is left lying around. Anything beyond that Claude asks about first.
- **Nothing of yours is deleted behind your back.** "Gone" means moved to the archive, and you can always go back. If you genuinely want something deleted, you say so and get asked once with the consequence spelled out. Only its own leftovers (temporary scripts, failed attempts) does the system tidy away by itself.
- **Never upload data to outside services.** No export, no database of its own, no service run by the package author. The ONE exception, which you set up yourself: at the end of the day the system backs up the state of this folder into **your own private GitHub repo** — created during the setup, under your account, your access, switchable off at any time (remove the repo connection). Nowhere else.
- **Never look into your mailbox without permission.** Interactive access needs your yes
  in the session. Optional inbox drafts and the installed self-only morning brief require
  separate standing consent; neither starts silently. Missing sources are Not checked.

## What you should keep in mind

- **Who besides you may enter your repo:** during the setup you are asked whether the contact person from `VERSION.md` should get access to your backup repo, so they can help you with problems and roll in improvements. If you say yes, they can also read whatever lands in there over time: your projects, notes and mail summaries. If you say no, everything works exactly the same, they just have to look over your shoulder with problems instead of reaching in themselves. You can check and change this at any time: repo on GitHub → Settings → Collaborators.
- **Client data:** project notes and mail summaries land in this folder — depending on the project, that is client information. Treat the folder like any other folder with project material: on the machine you use for work, in a place your rules provide for, not on other people's devices or in private clouds.
- **Several clients in one folder:** the briefing presents side by side what belongs to different projects. Everything stays on your machine and in your own Claude session in the process; for the vast majority of work that is unproblematic. If a project has stricter confidentiality requirements, or the client or your project lead demands it: keep a separate folder for that project only (a fresh copy of the package).
- **After a project ends:** what may stay, the system archives (`projects/_archive/`). What has to be deleted under the agreement, you delete yourself in Explorer or Finder — the system deletes nothing on its own, as a matter of principle.
- **Passing it on:** if you pass the folder on to someone, pass on the empty version — not yours. Otherwise you are distributing your project notes with it.
- **The folder is unencrypted.** These are normal text files. Whoever has access to your machine can read them (just like your Word documents).

## The short version, if someone asks you

> "It's a local work folder that helps my Claude summarize my calendar, mailbox and tasks.
> Customer replies stay drafts and appointments are never changed. If I explicitly install
> it, a morning information brief goes only to my own address. My connected services and
> access stay under my control."

Morning mail setup, connector permissions, schedule, daily send evidence and offline checks:
[`reference/morning-mail.md`](reference/morning-mail.md).

## Who to ask

| Question | Contact |
|---|---|
| Are we allowed to use it like this? | whoever decides about tools at your place (management, IT) |
| What about personal data? | your data protection people, internal or external |
| Which connections to mail and calendar exist and what they may do | [`reference/mcp.md`](reference/mcp.md) |
| Claude Code is technically stuck | your IT, plus the official Claude Code documentation |
| Questions about this package itself | see [`VERSION.md`](VERSION.md) |

_Which connectors exist, how you connect them and what they may do is described in [`reference/mcp.md`](reference/mcp.md)._
