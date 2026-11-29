# Runtime workflow

## Environment and account storage

Resolve the installed skill directory from the provided SKILL.md location. Commands below are relative to that directory. Python 3.10+ on macOS is required for the bundled helpers; no pip dependencies are needed. Native Keychain access may require the user's normal macOS approval. Do not change OS permissions to avoid a denied Keychain request.

Runtime state defaults to `~/Library/Application Support/pickle-courts`, separate from the skill. `PICKLE_COURTS_DATA_DIR` can select a private test or user-approved storage directory. Use the same setting throughout a task and in its scheduled automation. Files are written with mode 0600 and newly created state directories with mode 0700.

```bash
python3 scripts/account_login.py --list
python3 scripts/account_login.py --minutes 30
```

The second command starts a random-port, loopback-only form and prints its URL. Open it using a browser-opening tool. It checks Host, Origin, and a random form token, has no third-party scripts, and sends the login only to `api.lifetimefitness.com` over HTTPS. Passwords are stored in per-member native Keychain entries. The form accepts several accounts and closes automatically after its lifetime. It does not submit court requests.

The list command returns account IDs and labels, never usernames or passwords. Account IDs are the first 24 hexadecimal characters of a hash of the verified member ID. Do not manufacture IDs. Re-authentication must match the saved member before replacing a session. Account labels are for convenience, not authentication.

## Read current availability

Prefer a connected Life Time tool if one becomes available. The bundled adapter reflects the official web application's observed endpoints; it is not a published, guaranteed-stable Life Time API. It never impersonates a mobile client. If the service changes or requires verification, use the official website/app and update the adapter only from observed legitimate behavior.

```bash
python3 scripts/common.py --account ACCOUNT_ID --club CLUB_ID --date YYYY-MM-DD --duration 60
```

This performs authentication and a read-only availability search. Confirm the account's membership, club identity, and returned `exact_date`. A disabled future date can silently fall back to an earlier date. Such results can identify courts but are not evidence that the requested future slot is free.

For a new club, identify its numeric club ID and resource IDs from its official booking page or returned resources. Check the current reservation policy for that membership. Do not use The Falls' resource IDs at another club. The adapter supports indoor pickleball in half-hour increments with 30/60/90-minute durations; use the official UI for an unsupported workflow.

## Miami at The Falls: previously observed values

These values were observed in the official service and successful bookings on November 27, 2026. Recheck current policy and account eligibility before preparing a new request.

- Club ID: `290`; time zone: `America/New_York`.
- Booking page: https://my.lifetime.life/clubs/fl/miami/resource-booking.html
- Club page: https://www.lifetime.life/locations/fl/miami.html
- Court 1 resource: `ZXhlcnA6MjkwYnIzMDAxOjcwMTU5MTE0MTUwOA==`
- Court 2 resource: `ZXhlcnA6MjkwYnIzMDAyOjcwMTU5MTE0MTUwOA==`
- Court 3 resource: `ZXhlcnA6MjkwYnIzMjAxOjcwMTU5MTE0MTUwOA==`
- Observed release: eight calendar days before the playing date at 9:00 a.m. Eastern. Calculate in the club's IANA time zone, including DST; never copy an old release date or UTC offset.
- Observed limit: one court reservation per member per day, up to 90 minutes.
- Observed displayed rate: $10 per 30 minutes. Membership benefits can affect actual charges; a displayed fee is not proof of a final charge.
- Observed payment mode: `deferred`.
- Observed agreement fingerprint: `61aab706fd40181a77dc2668ef828cad39a7ace0e54da541a5c441add4bb24b8`.

The fingerprint strips HTML, normalizes whitespace, and hashes from `RACQUET SPORT COURT RESERVATION AGREEMENT` onward, excluding the personalized header. No member information or agreement text is bundled. It is a change detector, not a substitute for inspecting current booking terms. A changed agreement stops the runner before confirmation. Read the saved pending agreement locally, determine whether the change is within authorization, and reconcile the existing hold before proceeding; do not delete the journal or create another hold merely to accept changed terms.

## Scheduling template

When the user requests a future release attempt, discover the host's Automations tool. Create one one-time task in the current chat, in the user's time zone, preparing ten minutes before the verified release. The prompt must contain concrete absolute paths and dates calculated for this request, not placeholder text. Include:

1. Each authorized account label, club, playing date, court, local start/end, and fee scope.
2. The plan path, installed `scripts/book.py` path, state directory, release timestamp, and the instruction to read the latest chat for changes or cancellations.
3. Before launching, inspect active processes, per-member/date journals, and prior results. Never duplicate an active or ambiguous attempt.
4. Run `--check`; resolve read-only failures without court mutations. Once checks pass, run `/usr/bin/caffeinate -i python3 /absolute/skill/scripts/book.py --plan /absolute/plan.json --arm` within the ten-minute preparation window.
5. Keep the process alive and follow it to completion with bounded waits. The runner itself releases all accounts concurrently. No additional schedulers or competing submissions.
6. Reconcile failures using saved registration IDs and official My Reservations; never retry a final submission blindly or bypass a verification challenge.
7. Report confirmed results and IDs, clearly separate any failure, and delete the completed one-time automation.

Record the returned automation ID. Do not claim the attempt is scheduled until the tool confirms it. If preparation is already due and the current time is still within the runner's ten-minutes-before through five-minutes-after release window, start the authorized runner in the current task and monitor it; do not schedule a preparation time in the past.

If the release was missed by more than five minutes, explain that it has passed and resolve whether the user wants an immediate attempt for that playing date or a later playing date. Do not silently replace “at release” with “now.” For an authorized immediate attempt, check current availability and create a new reviewed plan with the current attempt timestamp; preserve and inspect any existing member/date journal before doing anything. A revised plan ID never clears an old journal.

## Results and recovery

Each member/date has a lock and journal under `STATE/attempts/ACCOUNT_ID-YYYY-MM-DD/`, shared across plans to prevent duplicate attempts. Private raw responses remain there for reconciliation. Sanitized aggregate results and the exact plan snapshot are under `STATE/runs/PLAN_ID/`.

```bash
python3 scripts/book.py --plan /absolute/plan.json --verify
```

Verification reads the existing registration; it cannot create another booking. A missing registration ID requires checking My Reservations for that member. A completed response may report `duration: 0`; exact start and end still determine the confirmed duration. No helper cancels reservations.
