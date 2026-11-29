#!/usr/bin/env python3
"""Execute a reviewed Life Time plan, concurrently and without mutation retries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import fcntl
import hashlib
import http.client
import json
import math
from pathlib import Path
import re
import ssl
import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from common import STATE, HOST, Stop, private_json, now, load_account, refresh, terms_digest, require_no_challenge
from keychain_store import KeychainError

ProbeError = Stop
BASE = '/sys/registrations/V3/ux/resource'


def wait_until(target):
    while (remaining := (target - now()).total_seconds()) > 0:
        time.sleep(min(remaining, 1))


def fresh(saved):
    age = (now() - datetime.fromisoformat(saved['authenticated_at'])).total_seconds()
    if not 0 <= age <= 1800:
        raise Stop('A login authenticated within 30 minutes is required.')


def validate_plan(plan):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,79}', plan.get('plan_id', '')):
        raise Stop('Use a unique lowercase plan ID containing only letters, numbers, and hyphens.')
    if plan.get('authorized_by_user') is not True or not plan.get('authorization_note'):
        raise Stop('The requested reservation scope must be authorized by the user.')
    if not isinstance(plan.get('club_id'), int) or isinstance(plan['club_id'], bool) or plan['club_id'] <= 0:
        raise Stop('A verified numeric club ID is required.')
    if not plan.get('policy_evidence') or not re.fullmatch(r'[0-9a-f]{64}', plan.get('terms_sha256', '')):
        raise Stop('Verify booking policy and review the reservation agreement before arming.')
    zone = ZoneInfo(plan['timezone'])
    release = datetime.fromisoformat(plan['release_at'])
    if release.tzinfo is None:
        raise Stop('Release time must include its UTC offset.')
    reservation_date = datetime.strptime(plan['reservation_date'], '%Y-%m-%d').date()
    jobs = plan.get('bookings', [])
    if not 1 <= len(jobs) <= 16:
        raise Stop('A plan must contain 1 to 16 bookings.')
    members, keys, intervals = set(), set(), []
    for job in jobs:
        key = job.get('key', '')
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}', key) or key in keys:
            raise Stop('Each booking needs a unique simple key.')
        keys.add(key)
        account = load_account(job['account_id'])
        member = str(account['member_id'])
        if member in members:
            raise Stop('Only one court reservation per member per day is supported.')
        members.add(member)
        start, end = datetime.fromisoformat(job['start']), datetime.fromisoformat(job['end'])
        if start.tzinfo is None or end.tzinfo is None:
            raise Stop('Start and end times must include UTC offsets.')
        for stamp in (start, end):
            local = stamp.astimezone(zone)
            if local.replace(tzinfo=None) != stamp.replace(tzinfo=None) or local.utcoffset() != stamp.utcoffset():
                raise Stop('A time or UTC offset does not match the selected time zone.')
        if start.date() != reservation_date or end.date() != reservation_date or not release < start < end:
            raise Stop('Booking date, release, and start/end are inconsistent.')
        duration = job.get('duration_minutes')
        if duration not in (30, 60, 90) or (end - start).total_seconds() != duration * 60:
            raise Stop('The supported duration must match the exact start/end times.')
        if any(stamp.minute not in (0, 30) or stamp.second or stamp.microsecond for stamp in (start, end)):
            raise Stop('The API helper supports half-hour court boundaries only.')
        if not job.get('court') or not isinstance(job.get('resource_id'), str) or not job['resource_id']:
            raise Stop('A verified court name and resource ID are required.')
        fee = job.get('maximum_court_fee_usd')
        if isinstance(fee, bool) or not isinstance(fee, (int, float)) or not math.isfinite(fee) or fee < 0:
            raise Stop('An authorized displayed court-fee ceiling is required.')
        for resource, previous_start, previous_end in intervals:
            if resource == job['resource_id'] and start < previous_end and previous_start < end:
                raise Stop('Two requested reservations overlap on the same court.')
        intervals.append((job['resource_id'], start, end))
    return jobs


class Booking:
    def __init__(self, plan, job):
        self.job = job
        self.plan = plan
        self.account = load_account(job['account_id'])
        self.release = datetime.fromisoformat(plan['release_at'])
        self.digest = plan['terms_sha256']
        self.resource = job['resource_id']
        self.folder = STATE / 'attempts' / (job['account_id'] + '-' + plan['reservation_date'])
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.journal = self.folder / 'journal.json'
        self.saved = None
        self.conn = None
        self.report = {'account': self.account['label'], 'key': job['key'], 'court': job['court'],
                       'start': job['start'], 'end': job['end'], 'requests': [],
                       'confirmed': False, 'final_submission_sent': False, 'started_at': now().isoformat()}

    def connect(self, saved):
        if str(saved['member_id']) != str(self.account['member_id']):
            raise Stop('Session belongs to another member.')
        if self.conn:
            self.conn.close()
        self.saved = saved
        self.conn = http.client.HTTPSConnection(HOST, timeout=8, context=ssl.create_default_context())

    def request(self, method, path, body=None):
        allowed = bool(method == 'GET' and (path == '/user-profile/profile'
            or path.startswith('/ux/web-schedules/v2/reservations?')
            or re.fullmatch(re.escape(BASE) + r'/\d+', path)))
        allowed |= method == 'POST' and path == BASE
        allowed |= method == 'PUT' and bool(re.fullmatch(re.escape(BASE) + r'/\d+/complete', path))
        if not allowed:
            raise Stop('Request outside the authorized booking workflow.')
        headers = dict(self.saved['headers'])
        headers['x-timestamp'] = now().isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        began = time.perf_counter()
        self.conn.request(method, path, body=json.dumps(body, separators=(',', ':')) if body is not None else None, headers=headers)
        response = self.conn.getresponse()
        raw = response.read()
        self.report['requests'].append({'method': method, 'stage': 'complete' if path.endswith('/complete') else 'prepare' if method == 'POST' else 'read',
                                       'http': response.status, 'seconds': round(time.perf_counter() - began, 4)})
        try:
            data = json.loads(raw) if raw else {}
        except (ValueError, UnicodeError):
            raise Stop('Unexpected response. Reconcile any submitted reservation before retrying.') from None
        if not isinstance(data, dict):
            raise Stop('Unexpected response structure.')
        require_no_challenge(data)
        return response.status, data

    def preflight(self):
        status, profile = self.request('GET', '/user-profile/profile')
        if status != 200 or str(profile.get('memberDetails', {}).get('memberId')) != str(self.account['member_id']):
            raise Stop('Could not verify signed-in membership.')
        query = urlencode({'memberIds': self.account['member_id'], 'start': datetime.fromisoformat(self.job['start']).strftime('%m/%d/%Y'), 'end': (datetime.fromisoformat(self.job['start']) + timedelta(days=1)).strftime('%m/%d/%Y'), 'pageSize': 0})
        status, reservations = self.request('GET', '/ux/web-schedules/v2/reservations?' + query)
        if status != 200 or not isinstance(reservations.get('results'), list):
            raise Stop('Could not verify existing reservations.')
        if reservations['results']:
            raise Stop('A reservation already exists on the requested date. Inspect before adding another.')

    def validate_identity(self, data):
        if (data.get('regMode') != 'resource' or str(data.get('clubId')) != str(self.plan['club_id'])
                or data.get('resource', {}).get('resourceIndexId') != self.resource
                or datetime.fromisoformat(data.get('start', '')) != datetime.fromisoformat(self.job['start'])
                or datetime.fromisoformat(data.get('end', '')) != datetime.fromisoformat(self.job['end'])):
            raise Stop('Returned reservation is not the exact authorized court, date and time.')
        participants = data.get('participants', [])
        if len(participants) != 1 or str(participants[0].get('memberId')) != str(self.account['member_id']):
            raise Stop('Returned reservation is for a different member.')

    def validate_pending(self, data):
        require_no_challenge(data)
        self.validate_identity(data)
        if data.get('duration') != self.job['duration_minutes'] or data.get('regStatus') != 'pending':
            raise Stop('Pending reservation has the wrong duration or status.')
        validation = data.get('validation', {})
        if validation.get('isFatal') or validation.get('notification') or validation.get('fields'):
            raise Stop('Checkout has a validation message requiring inspection.')
        if data.get('paymentMode') != 'deferred':
            raise Stop('Checkout requires a different payment flow.')
        cost = data.get('cost')
        if isinstance(cost, bool) or not isinstance(cost, (float, int)) or not math.isfinite(cost) or not 0 <= cost <= self.job['maximum_court_fee_usd']:
            raise Stop('Displayed court fee is invalid or exceeds the expected court rate.')
        agreement = data.get('agreement') or {}
        if terms_digest(agreement.get('content', '')) != self.digest:
            raise Stop('Reservation agreement changed; inspect before accepting.')
        reg_id, agreement_id = int(data['regId']), int(agreement['agreementId'])
        if reg_id <= 0 or agreement_id <= 0:
            raise Stop('Invalid reservation or agreement identifier.')
        return reg_id, agreement_id

    def verify(self, reg_id):
        status, data = self.request('GET', f'{BASE}/{reg_id}')
        private_json(self.folder / 'confirmation.json', data)
        self.validate_identity(data)
        if status != 200 or data.get('regStatus') not in ('completed', 'confirmed'):
            raise Stop('A confirmed reservation is not yet verified. Do not resubmit blindly.')
        self.report.update(confirmed=True, confirmation_id=reg_id, displayed_court_fee=data.get('cost'),
                           result='Exact reservation confirmed.', verified_at=now().isoformat(),
                           verified_after_release_seconds=round((now() - self.release).total_seconds(), 4))
        private_json(self.journal, {'phase': 'confirmed', 'reg_id': reg_id, 'target': self.job['start'], 'plan_id': self.plan['plan_id'], 'resource_id': self.resource})

    def run(self, mode):
        lock = None
        try:
            self.report['mode'] = mode
            if mode == 'arm':
                if not self.release - timedelta(minutes=10) <= now() <= self.release + timedelta(minutes=5):
                    raise Stop('Outside the authorized release window (10 minutes before through 5 minutes after).')
                lock_path = Path(self.account['session_path']).parent / (self.plan['reservation_date'] + '.lock')
                lock = lock_path.open('a')
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Stop('Another runner is active for this member and date.') from None
                if self.journal.exists():
                    raise Stop('A prior request may exist. Inspect its outcome before another attempt.')
            # Always test each saved Keychain login during preflight, not just an old token.
            self.connect(refresh(self.account))
            fresh(self.saved)
            if mode == 'verify':
                journal = json.loads(self.journal.read_text())
                if not journal.get('reg_id'):
                    raise Stop('No saved registration ID; inspect My Reservations before retrying.')
                self.verify(int(journal['reg_id']))
                return self.report
            self.preflight()
            if datetime.fromisoformat(self.job['start']) <= now():
                raise Stop('The requested court start time has passed.')
            if mode == 'check':
                self.report.update(preflight_passed=True, result='Read-only preflight passed. No reservation requests sent.')
                return self.report
            print(json.dumps({'event': 'armed', 'account': self.account['label'], 'court': self.job['court'],
                              'start': self.job['start'], 'end': self.job['end']}), flush=True)
            wait_until(self.release - timedelta(seconds=60))
            self.connect(refresh(self.account))
            self.report['login_refreshed_before_release'] = True
            wait_until(self.release - timedelta(seconds=10))
            fresh(self.saved)
            self.preflight()
            wait_until(self.release)
            if now() > self.release + timedelta(minutes=5):
                raise Stop('Release window has expired.')
            self.report['dispatch_delay_seconds'] = round((now() - self.release).total_seconds(), 4)
            private_json(self.journal, {'phase': 'prepare_sending', 'target': self.job['start'], 'plan_id': self.plan['plan_id'], 'resource_id': self.resource, 'sent_at': now().isoformat()})
            began = time.perf_counter()
            status, pending = self.request('POST', BASE, {'resourceId': self.resource, 'start': self.job['start'],
                                                        'service': None, 'duration': str(self.job['duration_minutes'])})
            private_json(self.folder / 'pending.json', pending)
            if pending.get('regId'):
                private_json(self.journal, {'phase': 'prepare_returned', 'reg_id': pending['regId'], 'target': self.job['start'], 'plan_id': self.plan['plan_id'], 'resource_id': self.resource})
            if status != 200:
                self.report['service_message'] = pending.get('validation', {}).get('notification')
                raise Stop(f'Preparation returned HTTP {status}; no automatic retry.')
            reg_id, agreement_id = self.validate_pending(pending)
            self.report['displayed_court_fee'] = pending['cost']
            private_json(self.journal, {'phase': 'complete_sending', 'reg_id': reg_id, 'target': self.job['start'], 'plan_id': self.plan['plan_id'], 'resource_id': self.resource, 'sent_at': now().isoformat()})
            self.report['final_submission_sent'] = True
            status, completed = self.request('PUT', f'{BASE}/{reg_id}/complete', {'acceptedDocuments': [agreement_id]})
            self.report['prepare_through_submit_response_seconds'] = round(time.perf_counter() - began, 4)
            self.report['submit_response_at'] = now().isoformat()
            private_json(self.folder / 'completed.json', completed)
            if status not in (200, 204):
                self.report['service_message'] = completed.get('validation', {}).get('notification')
                raise Stop(f'Completion returned HTTP {status}; inspect before any further action.')
            self.verify(reg_id)
        except (Stop, KeychainError, ProbeError) as error:
            self.report['result'] = str(error)
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
            self.report['result'] = f'{type(error).__name__}: stopped. If a request was sent, inspect reservations before retrying.'
        finally:
            if self.conn:
                self.conn.close()
            if lock:
                lock.close()
            self.report['ended_at'] = now().isoformat()
            private_json(self.folder / f'{mode}-result.json', self.report)
        return self.report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--arm', action='store_true')
    mode.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    selected = 'arm' if args.arm else 'verify' if args.verify else 'check'
    plan_bytes = args.plan.read_bytes()
    plan = json.loads(plan_bytes)
    jobs = validate_plan(plan)
    run_folder = STATE / 'runs' / plan['plan_id']
    # Preserve the exact reviewed snapshot rather than reporting a later file edit.
    private_json(run_folder / 'plan.json', plan)
    with ThreadPoolExecutor(max_workers=len(jobs)) as executor:
        futures = [executor.submit(Booking(plan, job).run, selected) for job in jobs]
        outcomes = [future.result() for future in futures]
    report = {'mode': selected, 'plan_id': plan['plan_id'], 'release_at': plan['release_at'],
              'plan_sha256': hashlib.sha256(plan_bytes).hexdigest(), 'bookings': outcomes,
              'all_confirmed': all(r.get('confirmed') for r in outcomes), 'finished_at': now().isoformat()}
    private_json(run_folder / f'{selected}-results.json', report)
    print(json.dumps(report, indent=2))
    return 0 if report['all_confirmed'] or (selected == 'check' and all(r.get('preflight_passed') for r in outcomes)) else 1


if __name__ == '__main__':
    raise SystemExit(main())
