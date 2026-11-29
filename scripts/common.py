"""Life Time authentication and read-only discovery. Standard library only."""
from datetime import datetime, timezone
import hashlib
import html
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import tempfile
import time
from urllib.parse import urlencode

STATE = Path(os.environ.get('PICKLE_COURTS_DATA_DIR',
    str(Path.home() / 'Library/Application Support/pickle-courts'))).expanduser().resolve()
HOST = 'api.lifetimefitness.com'
# Public web-client subscription identifier observed in Life Time's web app.
# This is not a member credential. If the service changes, inspect its current
# official web client; never substitute an unrelated/private API credential.
PUBLIC_KEY = '924c03ce573d473793e184219a6a19bd'


class Stop(Exception):
    pass


def now():
    return datetime.now(timezone.utc)


def account_id(member_id):
    return hashlib.sha256(str(member_id).encode()).hexdigest()[:24]


def private_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, indent=2)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def load_account(identifier):
    if not re.fullmatch(r'[0-9a-f]{24}', identifier):
        raise Stop('Select an account ID returned by account_login.py --list.')
    folder = STATE / 'accounts' / identifier
    value = json.loads((folder / 'account.json').read_text())
    if value.get('account_id') != identifier or account_id(value['member_id']) != identifier:
        raise Stop('Saved member identity is inconsistent.')
    value['session_path'] = str(folder / 'session.json')
    return value


def require_no_challenge(data):
    validation = data.get('validation') or {}
    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if any(word in key.lower() for word in ('captcha', 'challenge')) and item not in (None, False, '', [], {}):
                    raise Stop('Life Time requires human verification in its official flow.')
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    walk(validation)
    notice = str(validation.get('notification', '')).lower()
    if any(word in notice for word in ('captcha', 'verify you', 'verification required')):
        raise Stop('Life Time requires human verification in its official flow.')


def terms_digest(content):
    plain = ' '.join(html.unescape(re.sub(r'<[^>]*>', ' ', content)).split())
    marker = 'RACQUET SPORT COURT RESERVATION AGREEMENT'
    if marker not in plain:
        raise Stop('Unrecognized reservation agreement.')
    return hashlib.sha256(plain[plain.index(marker):].encode()).hexdigest()


class Client:
    def __init__(self):
        self.connection = http.client.HTTPSConnection(HOST, timeout=10, context=ssl.create_default_context())
        self.headers = {'Accept': 'application/json', 'Content-Type': 'application/json; charset=UTF-8',
                        'Ocp-Apim-Subscription-Key': PUBLIC_KEY, 'Origin': 'https://my.lifetime.life',
                        'Referer': 'https://my.lifetime.life/'}

    def request(self, method, path, payload=None):
        allowed = ((method, path) in {('POST', '/auth/v2/login'), ('GET', '/user-profile/profile')}
                   or (method == 'GET' and (path.startswith('/ux/web-schedules/v2/resources/booking/search?')
                       or path.startswith('/ux/web-schedules/v2/reservations?'))))
        if not allowed:
            raise Stop('This helper cannot book or cancel a court.')
        began = time.perf_counter()
        self.connection.request(method, path, body=json.dumps(payload) if payload is not None else None, headers=self.headers)
        response = self.connection.getresponse()
        raw = response.read()
        if response.status != 200:
            raise Stop(f'Life Time returned HTTP {response.status}. No court booking was attempted.')
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeError):
            raise Stop('Life Time returned an unexpected response.') from None
        if not isinstance(value, dict):
            raise Stop('Unexpected response structure.')
        require_no_challenge(value)
        return value, time.perf_counter() - began

    def login(self, username, password):
        data, elapsed = self.request('POST', '/auth/v2/login', {'username': username, 'password': password})
        token = data.get('token'); sso = data.get('ssoId') or data.get('ssoid')
        if str(data.get('status')) != '0' or data.get('message') != 'Success' or not token or not sso:
            raise Stop('Life Time did not accept this login. Use the official sign-in flow if verification is needed.')
        self.headers.update({'Authorization': token, 'X-LTF-JWE': token, 'X-LTF-SSOID': str(sso)})
        return elapsed

    def profile(self):
        data, elapsed = self.request('GET', '/user-profile/profile')
        member = (data.get('memberDetails') or {}).get('memberId')
        if member is None:
            raise Stop('Login did not return a verified membership.')
        if data.get('jwt'):
            self.headers['X-LTF-PROFILE'] = data['jwt']
        return member, elapsed


def refresh(account):
    from keychain_store import Keychain
    credentials = Keychain(service=account['keychain_service']).read()
    client = Client()
    try:
        client.login(credentials['username'], credentials['password'])
        del credentials
        member, _ = client.profile()
        if str(member) != str(account['member_id']):
            raise Stop('Saved login belongs to another member; no session replaced.')
        stamp = now().isoformat()
        saved = {'member_id': member, 'headers': client.headers, 'authenticated_at': stamp, 'verified_at': stamp}
        private_json(account['session_path'], saved)
        return saved
    finally:
        client.connection.close()


def discovery_main():
    import argparse
    parser = argparse.ArgumentParser(description='Read current Life Time availability. Never books.')
    parser.add_argument('--account', required=True)
    parser.add_argument('--club', type=int, required=True)
    parser.add_argument('--date', required=True, help='YYYY-MM-DD')
    parser.add_argument('--duration', type=int, choices=[30, 60, 90], default=60)
    args = parser.parse_args()
    datetime.strptime(args.date, '%Y-%m-%d')
    saved = refresh(load_account(args.account))
    client = Client(); client.headers.update(saved['headers'])
    try:
        query = urlencode({'homeClub': args.club, 'clubId': args.club, 'date': args.date,
                           'sport': 'Pickleball: Indoor', 'duration': args.duration, 'startTime': -1})
        data, _ = client.request('GET', '/ux/web-schedules/v2/resources/booking/search?' + query)
        returned = (data.get('results') or {}).get('day')
        print(json.dumps({'requested_date': args.date, 'returned_date': returned,
                          'exact_date': returned == args.date, 'filters': data.get('filters'),
                          'results': data.get('results'),
                          'note': 'A substituted date is not availability for the requested day.'}, indent=2))
    finally:
        client.connection.close()


if __name__ == '__main__':
    discovery_main()
