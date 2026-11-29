#!/usr/bin/env python3
"""Import user-provided logins from an unlocked transfer image into Keychain."""
import argparse
import json
from pathlib import Path
import sys

from common import Client, Stop, now
from account_login import accounts, save_account
from keychain_store import KeychainError


def import_one(entry):
    label = str(entry.get('label', '')).strip()
    username, password = entry.get('username'), entry.get('password')
    expected_member = str(entry.get('member_id', ''))
    if not label or len(label) > 60 or not isinstance(username, str) or not username or not isinstance(password, str) or not password or not expected_member:
        raise Stop('Incomplete transfer entry.')
    client = Client()
    try:
        client.login(username, password)
        member, _ = client.profile()
        repeated, _ = client.profile()
        if str(member) != expected_member or str(repeated) != expected_member:
            raise Stop('Transferred login does not match the expected membership; no account saved.')
        if any(a['label'].casefold() == label.casefold() and str(a['member_id']) != expected_member for a in accounts()):
            raise Stop('This label belongs to another saved member. Resolve the label before importing.')
        save_account(client, member, label, username, password, now().isoformat())
        return label
    finally:
        client.connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--file', type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != 'darwin':
        raise SystemExit('Account import requires macOS Keychain.')
    if args.file.stat().st_size > 100000:
        raise SystemExit('Transfer file is unexpectedly large.')
    payload = json.loads(args.file.read_text())
    if payload.get('format') != 'pickle-courts-accounts-v1' or not isinstance(payload.get('accounts'), list) or not 1 <= len(payload['accounts']) <= 16:
        raise SystemExit('Unrecognized account-transfer format.')
    successes, failures = [], []
    for entry in payload['accounts']:
        try:
            successes.append(import_one(entry))
        except (Stop, KeychainError) as error:
            failures.append({'label': str(entry.get('label', 'Account')), 'error': str(error)})
        except Exception:
            failures.append({'label': str(entry.get('label', 'Account')), 'error': 'Connection or local save failed; no booking attempted.'})
    print(json.dumps({'imported': successes, 'failed': failures, 'booking_attempted': False}, indent=2))
    return 0 if not failures else 1


if __name__ == '__main__':
    raise SystemExit(main())
