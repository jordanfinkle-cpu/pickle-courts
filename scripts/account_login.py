#!/usr/bin/env python3
"""Loopback sign-in for separate Life Time member profiles; no bookings."""
import html
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import secrets
import sys
import time
from urllib.parse import parse_qs
from datetime import datetime, timezone

from common import Client, Stop as ProbeError, private_json, STATE, account_id
from keychain_store import Keychain, KeychainError

ROOT = STATE
PROFILES = STATE / 'accounts'
TOKEN = secrets.token_urlsafe(32)
PATH = '/sign-in/' + TOKEN


def accounts():
    return [json.loads(p.read_text()) for p in sorted(PROFILES.glob('*/account.json'))]


def save_account(client, member_id, label, username, password, stamp):
    # Membership, rather than a caller-provided path, determines the profile.
    profile_id = account_id(member_id)
    service = 'com.codex.pickle-courts.member.' + profile_id
    keychain = Keychain(service=service)
    keychain.save(username, password)
    restored = keychain.read()
    if restored.get('username') != username or not secrets.compare_digest(restored.get('password', ''), password):
        raise KeychainError('Keychain save verification failed. Please retry.')
    del restored
    folder = PROFILES / profile_id
    private_json(folder / 'session.json', {
        'headers': client.headers, 'member_id': member_id,
        'authenticated_at': stamp, 'verified_at': stamp,
    })
    private_json(folder / 'account.json', {
        'account_id': profile_id, 'label': label, 'member_id': member_id,
        'keychain_service': service, 'authenticated_at': stamp,
        'session_path': str(folder / 'session.json'),
    })
    return profile_id


def page(message=''):
    saved = accounts()
    roster = ''.join('<li>' + html.escape(a['label']) + ' — connected</li>' for a in saved)
    roster = '<ul>' + roster + '</ul>' if saved else '<p>No additional accounts connected yet.</p>'
    notice = '<p class="message">' + html.escape(message) + '</p>' if message else ''
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Life Time account sign-in</title>
    <style>*{{box-sizing:border-box}}body{{font:17px system-ui;color:#202020;background:#f4f0e9;margin:0;min-height:100vh;display:grid;place-items:center;padding:24px}}
    main{{background:white;max-width:500px;width:100%;padding:32px;border-radius:20px;box-shadow:0 10px 50px #0001}}
    h1{{font-size:27px;margin:10px 0 16px}}p,li{{line-height:1.5;color:#555}}.eyebrow{{font-size:12px;letter-spacing:.09em;text-transform:uppercase;color:#666}}
    label{{display:block;font-weight:600;margin:18px 0}}input:not([type=hidden]){{display:block;width:100%;padding:12px;font:inherit;margin-top:8px;border:1px solid #aaa;border-radius:8px}}
    button{{width:100%;padding:15px;border:0;border-radius:8px;background:#222;color:white;font:600 16px system-ui;cursor:pointer}}
    .message{{padding:14px;background:#edf5e9;border-radius:8px}}small{{display:block;line-height:1.5;color:#666;margin-top:22px}}</style>
    <main><div class="eyebrow">Private sign-in on your Mac</div><h1>Add a Life Time account</h1>
    <p>Connect each member one at a time. Use a name you can refer to when choosing courts.</p>
    {notice}{roster}
    <form method="post" action="{PATH}">
    <input type="hidden" name="csrf" value="{TOKEN}">
    <label>Account name<input name="label" placeholder="e.g. Alex" maxlength="60" autocomplete="off" required autofocus></label>
    <label>Life Time username or email<input name="username" autocomplete="username" required></label>
    <label>Password<input type="password" name="password" autocomplete="current-password" required></label>
    <button type="submit">Connect and save to Keychain</button></form>
    <small>Your password is sent to Life Time over HTTPS and saved in macOS Keychain for the booking attempt. Passwords are never written to project files or logs. Each member has a separate session. This form only connects accounts; it cannot book or cancel courts. When finished, return to chat.</small></main></html>'''.encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, body, status=200):
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

    def do_GET(self):
        if self.path != PATH or not self.valid_host():
            self.respond(b'Not found', 404)
            return
        self.respond(page())

    def do_POST(self):
        origin = f'http://127.0.0.1:{self.server.server_port}'
        if self.path != PATH or not self.valid_host() or self.headers.get('Origin') != origin:
            self.respond(b'Request not accepted', 403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if not 0 < length <= 16384 or not self.headers.get('Content-Type', '').startswith('application/x-www-form-urlencoded'):
            self.respond(b'Invalid form', 400)
            return
        try:
            fields = parse_qs(self.rfile.read(length).decode('utf-8'), keep_blank_values=True)
        except UnicodeError:
            self.respond(b'Invalid form', 400)
            return
        if not secrets.compare_digest(fields.get('csrf', [''])[0], TOKEN):
            self.respond(b'Invalid form', 403)
            return
        label = fields.get('label', [''])[0].strip()
        username = fields.get('username', [''])[0].strip()
        password = fields.get('password', [''])[0]
        del fields
        if not label or len(label) > 60 or not username or not password:
            self.respond(page('Enter an account name, username, and password.'), 400)
            return
        client = Client()
        stamp = datetime.now(timezone.utc).isoformat()
        try:
            client.login(username, password)
            member_id, _ = client.profile()
            other_id, _ = client.profile()
            if str(member_id) != str(other_id):
                raise ProbeError('Membership verification failed. Please retry.')
            existing = accounts()
            if any(a['label'].casefold() == label.casefold() and str(a['member_id']) != str(member_id) for a in existing):
                raise ProbeError('That account name is already used by another member. Choose a different name.')
            profile_id = save_account(client, member_id, label, username, password, stamp)
            del password
            self.respond(page(label + ' is connected. Add the next account below, or return to chat.'))
            print(json.dumps({'event': 'account_connected', 'account_id': profile_id, 'label': label,
                              'connected_accounts': len(accounts()), 'booking_attempted': False}), flush=True)
        except (ProbeError, KeychainError) as error:
            self.respond(page(str(error)))
            print(json.dumps({'event': 'login_failed', 'error': str(error), 'booking_attempted': False}), flush=True)
        except Exception:
            self.respond(page('Connection could not be saved. Please retry. No booking was attempted.'))
            print(json.dumps({'event': 'login_failed', 'error': 'Connection or local save error', 'booking_attempted': False}), flush=True)
        finally:
            client.connection.close()


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list', action='store_true', help='List saved account labels and IDs without secrets')
    parser.add_argument('--minutes', type=int, default=30)
    args = parser.parse_args()
    if args.list:
        print(json.dumps([{'account_id': a['account_id'], 'label': a['label']} for a in accounts()], indent=2))
        return
    if sys.platform != 'darwin':
        raise SystemExit('The secure saved-login helper requires macOS Keychain. Use the official Life Time browser flow on this platform.')
    if not 1 <= args.minutes <= 120:
        raise SystemExit('Choose a sign-in window between 1 and 120 minutes.')
    os.umask(0o077)
    PROFILES.mkdir(parents=True, exist_ok=True, mode=0o700)
    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        server.timeout = 1
        url = f'http://127.0.0.1:{server.server_port}{PATH}'
        private_json(ROOT / 'login-window.json', {'url': url})
        print(json.dumps({'login_url': url, 'booking_enabled': False}), flush=True)
        deadline = time.monotonic() + args.minutes * 60
        while time.monotonic() < deadline:
            server.handle_request()


if __name__ == '__main__':
    main()
