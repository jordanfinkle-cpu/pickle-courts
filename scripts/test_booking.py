"""Offline tests with synthetic accounts. No Life Time or Keychain requests."""
import copy
from datetime import datetime, timedelta
import http.client
import io
import json
from pathlib import Path
import stat
import tempfile
import threading
import unittest
from unittest.mock import patch, MagicMock

import common as c
import book as b
import account_login as a
import import_accounts as importer

RELEASE = datetime.fromisoformat('2030-12-10T09:00:00-05:00')
TERMS = 'RACQUET SPORT COURT RESERVATION AGREEMENT Synthetic test terms.'


class BookingGuards(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.patches = [patch.object(module, field, value) for module, field, value in [
            (b, 'STATE', self.root), (c, 'STATE', self.root), (a, 'PROFILES', self.root / 'accounts'),
            (b, 'now', lambda: RELEASE), (c, 'now', lambda: RELEASE)]]
        for item in self.patches: item.start()
        self.jobs = []
        slots = [('alpha', 3, '07:30', '08:30', 60, 20), ('beta', 2, '08:30', '10:00', 90, 30),
                 ('gamma', 3, '08:30', '10:00', 90, 30), ('delta', 2, '07:30', '08:30', 60, 20)]
        for index, (key, court, start, end, minutes, fee) in enumerate(slots):
            member = f'synthetic-{index}'
            identifier = c.account_id(member)
            folder = self.root / 'accounts' / identifier
            c.private_json(folder / 'account.json', {'account_id': identifier, 'label': key,
                'member_id': member, 'keychain_service': 'synthetic.' + identifier})
            self.jobs.append({'key': key, 'court': f'Court {court}', 'resource_id': f'synthetic-court-{court}',
                             'start': f'2030-12-18T{start}:00-05:00', 'end': f'2030-12-18T{end}:00-05:00',
                             'duration_minutes': minutes, 'maximum_court_fee_usd': fee, 'account_id': identifier})
        self.plan = {'plan_id': 'synthetic-test', 'club_id': 290, 'reservation_date': '2030-12-18',
                     'timezone': 'America/New_York', 'release_at': RELEASE.isoformat(),
                     'authorized_by_user': True, 'authorization_note': 'Synthetic authorized request.',
                     'policy_evidence': 'Synthetic policy for offline tests.', 'terms_sha256': c.terms_digest(TERMS),
                     'bookings': self.jobs}
        self.booking = b.Booking(self.plan, self.jobs[0])

    def tearDown(self):
        for item in reversed(self.patches): item.stop()
        self.temp.cleanup()

    def pending(self, job=None):
        job = job or self.jobs[0]
        account = c.load_account(job['account_id'])
        return {'regId': 42, 'regMode': 'resource', 'clubId': 290,
                'resource': {'resourceIndexId': job['resource_id']}, 'start': job['start'], 'end': job['end'],
                'duration': job['duration_minutes'], 'participants': [{'memberId': account['member_id']}],
                'regStatus': 'pending', 'validation': {}, 'paymentMode': 'deferred',
                'cost': job['maximum_court_fee_usd'], 'agreement': {'agreementId': 99, 'content': TERMS}}

    def saved(self):
        return {'member_id': self.booking.account['member_id'], 'headers': {}, 'authenticated_at': RELEASE.isoformat()}

    def test_valid_plan_and_each_duration(self):
        self.assertEqual(b.validate_plan(self.plan), self.jobs)
        for job in self.jobs:
            self.assertEqual(b.Booking(self.plan, job).validate_pending(self.pending(job)), (42, 99))

    def test_duplicate_member_rejected(self):
        self.jobs[1]['account_id'] = self.jobs[0]['account_id']
        with self.assertRaises(c.Stop): b.validate_plan(self.plan)

    def test_bad_dates_offsets_or_duration_rejected(self):
        for values in [{'start': '2030-12-19T07:30:00-05:00'}, {'start': '2030-12-18T07:30:00-04:00'},
                       {'start': '2030-12-18T07:30:00'}, {'duration_minutes': 90},
                       {'maximum_court_fee_usd': float('nan')}, {'maximum_court_fee_usd': True}]:
            plan = copy.deepcopy(self.plan); plan['bookings'][0].update(values)
            with self.assertRaises(c.Stop): b.validate_plan(plan)

    def test_overlapping_court_rejected(self):
        self.jobs[1].update(resource_id=self.jobs[0]['resource_id'], start=self.jobs[0]['start'],
                            end=self.jobs[0]['end'], duration_minutes=60)
        with self.assertRaises(c.Stop): b.validate_plan(self.plan)

    def test_intake_must_have_authorization_and_known_account(self):
        plan = copy.deepcopy(self.plan); plan['authorized_by_user'] = False
        with self.assertRaises(c.Stop): b.validate_plan(plan)
        plan = copy.deepcopy(self.plan); plan['bookings'][0]['account_id'] = '../arbitrary-path'
        with self.assertRaises(c.Stop): b.validate_plan(plan)

    def test_wrong_member_court_date_rejected(self):
        for values in [{'clubId': 291}, {'resource': {'resourceIndexId': 'other'}},
                       {'start': '2030-12-17T07:30:00-05:00'}, {'participants': [{'memberId': 'other'}]}]:
            data = self.pending(); data.update(values)
            with self.assertRaises(c.Stop): self.booking.validate_pending(data)

    def test_fee_terms_challenge_duration_payment_rejected(self):
        for values in [{'cost': 20.01}, {'cost': float('nan')}, {'cost': True},
                       {'agreement': {'agreementId': 99, 'content': TERMS + 'changed'}},
                       {'validation': {'captchaRequired': True}}, {'duration': 90},
                       {'paymentMode': 'creditCard'}, {'validation': {'isFatal': True}}]:
            data = self.pending(); data.update(values)
            with self.assertRaises(c.Stop): self.booking.validate_pending(data)

    def test_confirmation_get_and_zero_duration(self):
        data = self.pending(); data.update(regStatus='completed', duration=0)
        response = MagicMock(status=200); response.read.return_value = json.dumps(data).encode()
        self.booking.saved = self.saved(); self.booking.conn = MagicMock()
        self.booking.conn.getresponse.return_value = response
        self.booking.verify(42)
        self.assertTrue(self.booking.report['confirmed'])
        self.booking.conn.request.assert_called_once()

    def test_early_arm_does_not_authenticate(self):
        with patch.object(b, 'now', return_value=RELEASE - timedelta(minutes=11)), patch.object(b, 'refresh') as refresh:
            result = self.booking.run('arm')
        self.assertFalse(result['confirmed']); refresh.assert_not_called()
        self.assertFalse(self.booking.journal.exists())

    def test_read_only_never_submits(self):
        with patch.object(b, 'refresh', return_value=self.saved()), patch.object(b, 'fresh'), \
             patch.object(self.booking, 'connect'), patch.object(self.booking, 'preflight'), \
             patch.object(self.booking, 'request') as request:
            result = self.booking.run('check')
        self.assertTrue(result['preflight_passed']); request.assert_not_called()

    def test_preflight_reads_the_requested_day(self):
        profile = {'memberDetails': {'memberId': self.booking.account['member_id']}}
        with patch.object(self.booking, 'request', side_effect=[(200, profile), (200, {'results': []})]) as request:
            self.booking.preflight()
        self.assertEqual(request.call_count, 2)
        self.assertIn('start=12%2F18%2F2030', request.call_args.args[1])
        self.assertIn('end=12%2F19%2F2030', request.call_args.args[1])

    def test_preflight_rejects_an_existing_reservation(self):
        profile = {'memberDetails': {'memberId': self.booking.account['member_id']}}
        with patch.object(self.booking, 'request', side_effect=[(200, profile), (200, {'results': [{'synthetic': True}]})]):
            with self.assertRaises(c.Stop): self.booking.preflight()

    def test_preflight_rejects_wrong_member(self):
        with patch.object(self.booking, 'request', return_value=(200, {'memberDetails': {'memberId': 'other'}})):
            with self.assertRaises(c.Stop): self.booking.preflight()

    def test_cross_plan_journal_stops_duplicate(self):
        c.private_json(self.booking.journal, {'phase': 'complete_sending', 'reg_id': 42})
        other = copy.deepcopy(self.plan); other['plan_id'] = 'different-plan'
        worker = b.Booking(other, other['bookings'][0])
        with patch.object(b, 'refresh') as refresh:
            worker.run('arm')
        refresh.assert_not_called()

    def test_complete_timeout_never_retries(self):
        with patch.object(b, 'refresh', return_value=self.saved()), patch.object(b, 'fresh'), patch.object(b, 'wait_until'), \
             patch.object(self.booking, 'connect'), patch.object(self.booking, 'preflight'), \
             patch.object(self.booking, 'request', side_effect=[(200, self.pending()), TimeoutError()]) as request, \
             patch('sys.stdout', new_callable=io.StringIO):
            result = self.booking.run('arm')
        self.assertTrue(result['final_submission_sent']); self.assertFalse(result['confirmed'])
        self.assertEqual(request.call_count, 2)
        journal = json.loads(self.booking.journal.read_text())
        self.assertEqual(journal['phase'], 'complete_sending'); self.assertEqual(journal['reg_id'], 42)

    def test_independent_jobs_run_concurrently(self):
        gate = threading.Barrier(4, timeout=3)
        def fake_run(worker, mode):
            gate.wait()
            return {'confirmed': True, 'key': worker.job['key']}
        plan_path = self.root / 'synthetic-plan.json'; c.private_json(plan_path, self.plan)
        with patch.object(b.Booking, 'run', fake_run), patch('sys.argv', ['book.py', '--plan', str(plan_path), '--arm']), \
             patch('sys.stdout', new_callable=io.StringIO):
            self.assertEqual(b.main(), 0)

    def test_private_files_and_no_password_serialization(self):
        class FakeKeychain:
            entries = {}
            def __init__(self, service): self.service = service
            def save(self, username, password): self.entries[self.service] = {'username': username, 'password': password}
            def read(self): return self.entries[self.service].copy()
        client = MagicMock(headers={'Authorization': 'synthetic-session'})
        with patch.object(a, 'Keychain', FakeKeychain):
            first = a.save_account(client, 'new-a', 'One', 'synthetic-user-a', 'synthetic-password-a', 'stamp')
            second = a.save_account(client, 'new-b', 'Two', 'synthetic-user-b', 'synthetic-password-b', 'stamp')
        self.assertNotEqual(first, second); self.assertEqual(len(FakeKeychain.entries), 2)
        for p in self.root.rglob('*.json'):
            self.assertNotIn('synthetic-password', p.read_text())
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)

    def test_local_form_rejects_foreign_origin_without_login(self):
        server = a.HTTPServer(('127.0.0.1', 0), a.Handler)
        def serve_two():
            server.handle_request(); server.handle_request()
        thread = threading.Thread(target=serve_two, daemon=True); thread.start()
        with patch.object(a, 'Client') as client:
            conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
            conn.request('GET', a.PATH); response = conn.getresponse()
            self.assertEqual(response.status, 200); response.read()
            conn.request('POST', a.PATH, body='csrf=bad', headers={'Origin': 'https://foreign.example', 'Content-Type': 'application/x-www-form-urlencoded'})
            response = conn.getresponse(); self.assertEqual(response.status, 403); response.read()
            conn.close(); thread.join(timeout=3); client.assert_not_called()
        server.server_close()

    def test_transfer_verifies_member_before_saving(self):
        entry = {'label': 'Transferred', 'username': 'synthetic-user', 'password': 'synthetic-password', 'member_id': 'expected'}
        client = MagicMock(); client.profile.side_effect = [('different', 0), ('different', 0)]
        with patch.object(importer, 'Client', return_value=client), patch.object(importer, 'save_account') as save:
            with self.assertRaises(c.Stop): importer.import_one(entry)
            save.assert_not_called()

    def test_transfer_saves_only_verified_account(self):
        entry = {'label': 'Transferred', 'username': 'synthetic-user', 'password': 'synthetic-password', 'member_id': 'expected'}
        client = MagicMock(); client.profile.side_effect = [('expected', 0), ('expected', 0)]
        with patch.object(importer, 'Client', return_value=client), patch.object(importer, 'save_account') as save:
            self.assertEqual(importer.import_one(entry), 'Transferred')
            save.assert_called_once()

    def test_transfer_preserves_other_member_with_same_label(self):
        entry = {'label': 'alpha', 'username': 'synthetic-user', 'password': 'synthetic-password', 'member_id': 'different'}
        client = MagicMock(); client.profile.side_effect = [('different', 0), ('different', 0)]
        with patch.object(importer, 'Client', return_value=client), patch.object(importer, 'save_account') as save:
            with self.assertRaises(c.Stop): importer.import_one(entry)
            save.assert_not_called()


if __name__ == '__main__':
    unittest.main()
