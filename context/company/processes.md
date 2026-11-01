# Company processes

Describe the actual process and responsible role for each step; leave unknown steps open.

## Sales
[Record qualification, handoffs, follow-up and evidence needed to advance.]

## Service
[Record intake, ownership, escalation and response commitments.]

## Offers
[Record scope confirmation, commercial approval, document review and human sending.]

## Inbox operation
[Record the mailbox identity, approved source window and standing permission for business-mail reading and draft creation. Background operation remains disabled until the owner explicitly opts in.]

## Account context mode
`company.accounts_source: crm` is the default: read contact, company, deal and recent
notes/emails/tasks from HubSpot plus the Outlook thread. Do not create local account
files, mail copies, lead lists or per-lead call notes. Interactive runs keep at most one task line in
STATUS; reply drafts stay in Outlook. Generated offers/one-pagers go to
`projects/<slug>/outputs/` or `_tmp/`. Only `accounts_source: repo` uses `accounts/`.
Missing HubSpot access is a named gap, never a guessed account context.
Background on `background.host` writes no task line or tracked account material;
the morning brief reads waiting drafts from Outlook.

HubSpot is read-only. Every CRM write needs an explicit OK for that step. Drafts never prove sending or completion of a promise.
