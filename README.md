# Pickle Courts

Book Life Time pickleball courts with Codex on macOS. The project includes a Codex skill, a local account sign-in window, macOS Keychain storage, live availability discovery, and a runner that submits authorized reservations for separate members concurrently.

## Requirements

- macOS and Python 3.10 or later; no third-party Python packages are required.
- Codex with local command access and a valid Life Time membership for each selected account.
- Internet access to Life Time. Timed local attempts require the Mac to remain awake and Codex to remain running.

## Install

Clone this repository into your Codex skills directory on a Mac where the skill is not already installed:

```sh
git clone https://github.com/jordanfinkle-cpu/pickle-courts.git "${CODEX_HOME:-$HOME/.codex}/skills/pickle-courts"
```

If a copy is already installed, update its source files rather than creating a second installation. Runtime data is stored separately from the source. See [INSTALL.md](INSTALL.md) for installation from a downloaded ZIP.

Reload Codex or start a new chat, then invoke `$pickle-courts` and describe the club, date, start time, duration, court preference, and accounts to use. Specify whether to book now or at the reservation release time.

## Accounts and local data

The repository contains software and documentation. Each Mac keeps account passwords in its own macOS Keychain. Account records, authenticated sessions, booking plans, journals, and results live under `~/Library/Application Support/pickle-courts`, or the directory explicitly configured with `PICKLE_COURTS_DATA_DIR`.

```sh
python3 scripts/account_login.py --list
python3 scripts/account_login.py --minutes 30
```

The second command starts a local sign-in window and prints a loopback URL. Open that URL in your browser to connect an account. Never put passwords in chat, command arguments, Git, or issue reports. The sign-in form does not book or cancel courts.

If an older installation appears to have lost its accounts, check its configured data directory and existing Keychain entries before adding accounts again. Account records may be in a different location. Preserve old journals and check existing reservations before making a new booking.

Cloning this repository onto another Mac does not transfer account credentials. Use the local sign-in window there. The optional `scripts/import_accounts.py` helper supports an existing user-provided account transfer file; keep that file outside the repository and handle it privately.

## Booking workflow

Read [SKILL.md](SKILL.md), [the workflow reference](references/workflow.md), and [the plan schema](references/plan.md) before running a booking.

1. Select verified accounts and check current club policy, eligibility, availability, fees, and terms.
2. Create a private plan for the exact authorized court, member, date, and time.
3. Run the read-only preflight:

   ```sh
   python3 scripts/book.py --plan /absolute/private/path/plan.json --check
   ```

4. For an authorized attempt within the plan's release window, run:

   ```sh
   /usr/bin/caffeinate -i python3 scripts/book.py --plan /absolute/private/path/plan.json --arm
   ```

5. Require a follow-up confirmation for the exact reservation. To reconcile an existing attempt with a saved registration ID:

   ```sh
   python3 scripts/book.py --plan /absolute/private/path/plan.json --verify
   ```

The runner supports 30-, 60-, and 90-minute reservations on half-hour boundaries. It checks member identity, court and time, fee limits, and the reviewed agreement. Per-member journals and locks guard against duplicate attempts. It does not retry reservation mutations or cancel existing bookings.

Scheduling a future release requires a host automation; the runner is not a scheduler. Life Time's web endpoints and club policies can change, and bookings are subject to availability. The reference values are historical observations that must be rechecked.

## Project files

| Path | Purpose |
| --- | --- |
| `SKILL.md`, `agents/openai.yaml` | Codex workflow and skill metadata |
| `scripts/account_login.py` | Local sign-in and account selection |
| `scripts/keychain_store.py` | Native macOS Keychain access |
| `scripts/common.py` | Authentication, identity, availability, and private storage |
| `scripts/book.py` | Plan validation, concurrent booking, journaling, and verification |
| `scripts/import_accounts.py` | Import an explicitly supplied private account transfer |
| `scripts/test_booking.py` | Offline tests with synthetic accounts and mocked services |
| `references/` | Booking workflow and private plan format |

## Tests

```sh
python3 -m unittest discover -s scripts -p 'test_*.py' -v
```

Tests use temporary synthetic account data. They do not authenticate to Life Time, access real Keychain credentials, or submit reservations.
