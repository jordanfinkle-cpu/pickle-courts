# Private booking plan

Write the completed plan to the runtime state directory or a private task work directory. Never put real plans inside the shareable skill. Resolve relative dates into explicit calendar dates in the club's time zone; distinguish release day from playing day.

Example shape (the account and resource values must come from verified local accounts and official court discovery):

```json
{
  "plan_id": "falls-2030-12-18-morning",
  "club_id": 290,
  "club_name": "Miami at The Falls",
  "reservation_date": "2030-12-18",
  "timezone": "America/New_York",
  "release_at": "2030-12-10T09:00:00-05:00",
  "authorized_by_user": true,
  "authorization_note": "User requested this exact court and time using the selected account, including the quoted normal court fee.",
  "policy_evidence": "Record when and where the actual membership's release time, limits, and current rate were verified.",
  "terms_sha256": "61aab706fd40181a77dc2668ef828cad39a7ace0e54da541a5c441add4bb24b8",
  "bookings": [
    {
      "key": "morning-court-2",
      "account_id": "ACCOUNT_ID_FROM_LOCAL_LIST",
      "court": "Court 2",
      "resource_id": "RESOURCE_ID_FROM_OFFICIAL_SEARCH",
      "start": "2030-12-18T08:30:00-05:00",
      "end": "2030-12-18T10:00:00-05:00",
      "duration_minutes": 90,
      "maximum_court_fee_usd": 30
    }
  ]
}
```

The dates above are illustrative. Do not use them unless requested. The terms hash is the previously observed Falls fingerprint; consult `workflow.md` before using it. `maximum_court_fee_usd` is an authorized ceiling on the displayed court fee, not a fabricated prediction of the final charge. The helper stops for an unexpected payment flow or additional checkout validation.

Requirements enforced by the runner:

- One explicit playing date and release time per plan; 1–16 independent jobs.
- Unique simple plan/job keys and one verified member per daily booking.
- A start and end with explicit UTC offsets consistent with the IANA time zone, on the playing date and after release.
- Exact 30/60/90-minute durations and half-hour boundaries.
- No overlapping jobs on the same resource; adjacent reservations are allowed.
- A real saved account, verified court resource, finite authorized fee ceiling, and reviewed terms fingerprint.

The runner reads a plan snapshot once and keeps all account sessions separate. All jobs start as concurrent workers; collecting their reports in order does not serialize their requests.

```bash
python3 scripts/book.py --plan /absolute/plan.json --check
python3 scripts/book.py --plan /absolute/plan.json --arm
```

`--check` performs live authentication and reservation reads only. `--arm` can create and confirm reservations, and is allowed only from ten minutes before release through five minutes afterward. Prepare the user-approved plan before scheduling; never modify it during an active run. To change an active request, coordinate and stop the relevant runner before rebuilding a plan, then reconcile any sent requests.
