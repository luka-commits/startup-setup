---
name: design
description: "Builds company decks, one-pagers and documents from a message map and the company's supplied design package, with a screenshot check of every page. Use for visible business material; prose replies stay with reply."
---

# Design — message to checked page

User-facing text follows `context/config.yaml → language`. Read `company.accounts_source`:
default `crm` reads the target context from HubSpot read-only plus the Outlook thread;
only `repo` reads local account files. Missing CRM access is a named gap, never a guess.
Read the original request and `context/company/design/README.md` before proposing a layout.
Use the supplied assets and approved example documents in `context/company/design/`.
If that folder contains only instructions/placeholders or lacks the assets needed for
the requested format, say what is missing and ask for it. **Do not invent a brand.**

## Message map, then one approval

Before building, show one row per page:

| Message | Evidence | Reader's next step | Blocks |
|---|---|---|---|
| One complete sentence explaining the page's point | Source or original artefact | What this page enables | Up to four named blocks |

Read relevant company context and originals from the selected source to substantiate each message.
Missing evidence stays an open question, not an invented number or customer quote.
Titles state the conclusion; read in sequence, they tell the story. Ask for one approval
of the whole message map. An already approved map does not need another approval.
Build only the approved pages and format; material changes to the message need a
decision before rebuilding the affected page.

## Build from the company package

Choose the visual form that explains the relationship: comparison, sequence, threshold,
flow or composition. An image must carry information rather than decorate it. Use real
supported data and assets; keep source links with claims. Company colors, fonts, spacing,
logo use and approved document examples have one source: the design package. Do not
copy another account's claims or create a second palette. Embed required local design
assets in shareable HTML/PDF rather than leaving references that break elsewhere.

In CRM mode keep generated documents and screenshots in `projects/<slug>/outputs/` or
`_tmp/`, with a version in the filename; no account files, mail copies, lead lists or
per-lead call notes. Only repo mode uses the account's `documents/` or project `work/`.
Customer-owned material uses the approved customer brand if
the owner supplied it for this assignment; resolve conflicting brand instructions first.

## Look at every finished page

Render and open the requested final format, then capture and inspect a screenshot of
**every page**. Check message/title agreement, evidence, logo/fonts, alignment, readable
type, clipping, overflow and page breaks. Fix detected defects and inspect again; split
overflowing content rather than shrinking it until unreadable. Record page count,
screenshots and outstanding defects. A renderer exit code alone is no visual proof.

Only repo mode links account history; CRM mode keeps at most one task line in STATUS,
with no copied lead context or JOURNAL entry. No CRM write without explicit OK for that step.
Report the deliverable and screenshots, files,
format, pages inspected and gaps. If a viewer or renderer is unavailable, say which
check is blocked; do not claim the material is finished. No publication or sending.
