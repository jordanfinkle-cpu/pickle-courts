"""Life Time credentials in macOS Keychain; never in files, argv or logs."""
import ctypes as C
import json


SERVICE = 'com.codex.pickle-courts'
ACCOUNT = 'authorized-local-booking'


class KeychainError(Exception):
    pass


class Keychain:
    def __init__(self, service=SERVICE):
        self.service = service
        self.cf = C.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        self.sec = C.CDLL('/System/Library/Frameworks/Security.framework/Security')
        for lib, name, args, result in (
            (self.cf, 'CFStringCreateWithCString', [C.c_void_p, C.c_char_p, C.c_uint32], C.c_void_p),
            (self.cf, 'CFDictionaryCreateMutable', [C.c_void_p, C.c_long, C.c_void_p, C.c_void_p], C.c_void_p),
            (self.cf, 'CFDictionarySetValue', [C.c_void_p, C.c_void_p, C.c_void_p], None),
            (self.cf, 'CFDataCreate', [C.c_void_p, C.c_char_p, C.c_long], C.c_void_p),
            (self.cf, 'CFDataGetLength', [C.c_void_p], C.c_long),
            (self.cf, 'CFDataGetBytePtr', [C.c_void_p], C.c_void_p),
            (self.cf, 'CFRelease', [C.c_void_p], None),
            (self.sec, 'SecItemAdd', [C.c_void_p, C.POINTER(C.c_void_p)], C.c_int32),
            (self.sec, 'SecItemUpdate', [C.c_void_p, C.c_void_p], C.c_int32),
            (self.sec, 'SecItemCopyMatching', [C.c_void_p, C.POINTER(C.c_void_p)], C.c_int32),
            (self.sec, 'SecItemDelete', [C.c_void_p], C.c_int32),
        ):
            fn = getattr(lib, name); fn.argtypes = args; fn.restype = result

    def const(self, name):
        return C.c_void_p.in_dll(self.sec, name).value

    def dictionary(self):
        return self.cf.CFDictionaryCreateMutable(None, 0,
            C.addressof(C.c_byte.in_dll(self.cf, 'kCFTypeDictionaryKeyCallBacks')),
            C.addressof(C.c_byte.in_dll(self.cf, 'kCFTypeDictionaryValueCallBacks')))

    def set_string(self, query, key, value):
        ref = self.cf.CFStringCreateWithCString(None, value.encode(), 0x08000100)
        try:
            self.cf.CFDictionarySetValue(query, self.const(key), ref)
        finally:
            self.cf.CFRelease(ref)

    def query(self):
        query = self.dictionary()
        self.cf.CFDictionarySetValue(query, self.const('kSecClass'), self.const('kSecClassGenericPassword'))
        self.set_string(query, 'kSecAttrService', self.service)
        self.set_string(query, 'kSecAttrAccount', ACCOUNT)
        return query

    def save(self, username, password):
        raw = json.dumps({'username': username, 'password': password}).encode()
        data = self.cf.CFDataCreate(None, raw, len(raw))
        query = self.query()
        values = self.dictionary()
        try:
            self.cf.CFDictionarySetValue(values, self.const('kSecValueData'), data)
            status = self.sec.SecItemUpdate(query, values)
            if status == -25300:  # errSecItemNotFound
                self.cf.CFDictionarySetValue(query, self.const('kSecValueData'), data)
                self.set_string(query, 'kSecAttrLabel', 'Pickle Courts — Life Time login')
                status = self.sec.SecItemAdd(query, None)
            if status:
                raise KeychainError(f'macOS Keychain could not save the login (status {status}). No password file was created.')
        finally:
            self.cf.CFRelease(values); self.cf.CFRelease(query); self.cf.CFRelease(data)

    def read(self):
        query = self.query(); result = C.c_void_p()
        try:
            self.cf.CFDictionarySetValue(query, self.const('kSecReturnData'), C.c_void_p.in_dll(self.cf, 'kCFBooleanTrue').value)
            self.cf.CFDictionarySetValue(query, self.const('kSecMatchLimit'), self.const('kSecMatchLimitOne'))
            # Fail clearly instead of hanging on a Keychain dialog during release.
            self.cf.CFDictionarySetValue(query, self.const('kSecUseAuthenticationUI'), self.const('kSecUseAuthenticationUIFail'))
            status = self.sec.SecItemCopyMatching(query, C.byref(result))
            if status:
                raise KeychainError(f'macOS Keychain login is unavailable (status {status}). Use the sign-in window.')
            raw = C.string_at(self.cf.CFDataGetBytePtr(result), self.cf.CFDataGetLength(result))
            value = json.loads(raw)
            if not value.get('username') or not value.get('password'):
                raise KeychainError('Keychain login is incomplete.')
            return value
        finally:
            if result.value: self.cf.CFRelease(result)
            self.cf.CFRelease(query)

    def delete(self):
        query = self.query()
        try:
            status = self.sec.SecItemDelete(query)
            if status not in (0, -25300):
                raise KeychainError(f'Keychain deletion failed (status {status}).')
        finally:
            self.cf.CFRelease(query)

