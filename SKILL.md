---
name: pickle-courts
description: "Book Life Time pickleball courts on a Mac using saved member accounts or a secure Add account window. Use for /pickle-courts, $pickle-courts, and requests to reserve courts now or at their release time, including concurrent reservations for different members."
---

# Pickle Courts

Help the user choose, authorize, book, and verify Life Time court reservations. This package is for Codex on macOS with Python 3.10+ and native Keychain. It contains no member accounts. Use bundled helpers relative to this skill's location; never depend on another user's project or chat.

## Start with the booking request

On a bare `/pickle-courts` or `$pickle-courts` invocation, list local account labels with `python3 scripts/account_login.py --list` and begin a short intake. Do not read passwords to list accounts. Ask only for information that is missing:

- **Club:** offer Miami at The Falls as an option, or another Life Time club. Do not silently choose a new user's club.
- **Playing date and time:** calendar date including year, start time with a.m./p.m., end time or duration, and club time zone.
- **Court:** exact court number, or permission to choose any available court.
- **Account:** offer saved account labels and **Add account**. For multiple reservations, map one account to each court/time in a small table.
- **When to submit:** book now, book when reservations open, or an explicitly chosen attempt date/time. Distinguish the playing date from the booking-release date.

Use the host's user-input tool when available. Bundle related questions rather than asking one field per turn. For example: “Which club, playing date, court, and time would you like? Use a saved account or add one? Should I book now or at release?” Do not ask again for details already supplied. Resolve ambiguous dates, a.m./p.m., account labels, or release times before any booking.

Read [the workflow reference](references/workflow.md) for adding accounts, discovering courts, and scheduling. Read [the plan reference](references/plan.md) when constructing a runnable plan.

## Add or select accounts

Run `python3 scripts/account_login.py` and open its returned loopback URL in the user's browser. The user enters credentials into that window, one account at a time. The form clearly discloses saving them in macOS Keychain; it cannot book or cancel anything. Never ask for passwords in chat, shell arguments, or a text question. Do not read filled password fields or expose session headers.

List accounts again after sign-in. Use verified member identity, not a display name, to distinguish accounts. A repeated login for the same member is one account, not another reservation allowance. Use only accounts the user supplies or selects for this task. Never send account state to another recipient as part of sharing this skill.

## Prepare the exact plan

Verify current club policy, member eligibility, court IDs, supported duration, displayed fee, and release window. The Falls reference contains previously observed values, not a guarantee of current policy. The availability endpoint can silently return a different day; require the requested date before treating a slot as available.

Summarize the exact account → club → date → court → start/end mapping. A user's clear request to book or schedule these details authorizes the ordinary reservation steps; do not ask them to repeat that authorization. A bare skill invocation does not authorize inventing reservation details. Ask about material new costs, changed terms, alternatives, or substitutions when their existing request does not cover them.

Create a private plan using the schema in `references/plan.md`. Set fee limits from the current rate and the user's authorization. Review current terms before using a terms hash; do not approve a newly encountered hash merely to make a checkout pass. Run `python3 scripts/book.py --plan /absolute/path/plan.json --check`. It refreshes credentials and reads identity and existing reservations; it creates no court holds.

## Book or schedule

- **Book now:** after eligibility and availability are verified, use a release timestamp representing the authorized immediate attempt. Run the prepared plan with `--arm` within its permitted window.
- **At release:** use the host's Automations tool for a one-time preparation task about ten minutes before the verified release. Use the existing matching automation if one already exists. The task launches the bundled runner and follows it through completion. The skill itself is not a scheduler. If the host has no scheduling tool, explain that limitation and offer a user-initiated run near release; never claim an unscheduled future booking is arranged.
- **Several accounts:** run one plan. It creates one worker and connection per account and submits them concurrently at release. Do not turn this into sequential chat-controlled submissions or launch duplicate workers from other agents.

The runner refreshes logins before release and journals every mutation. It accepts only an exact matching pending checkout, ordinary deferred payment, an approved fee, and matching reviewed terms. It has no cancellation route or automatic mutation retries. Ordinary read-only/authentication timeouts may be retried a small, bounded number of times when no booking was sent.

For a local timed attempt, keep the Mac awake and Codex running; `/usr/bin/caffeinate -i` can wrap the runner. Do not promise that a booking or a particular response speed is guaranteed.

## Finish accurately

Require a follow-up registration GET with completed/confirmed status and the exact member, club, resource, start, and end. Report each result and confirmation ID separately. “Scheduled,” “armed,” or HTTP acceptance alone is not “booked.”

After a timeout or interrupted submission, inspect its journal and My Reservations before any further action. Use `--verify` for known registration IDs. Never delete a journal simply to retry; never cancel an existing reservation unless requested. Stop and use the official human flow for CAPTCHA or required verification.

Delete a completed one-time automation. Preserve the user's saved accounts for future authorized use. Keep all generated account/session/journal data outside the skill folder; package only the original skill files when sharing.
