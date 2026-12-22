"""Private Supabase persistence. Never fall back to ephemeral storage on errors."""
import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


class LoyaltyStorageError(RuntimeError):
    pass


class SupabaseLoyaltyStore:
    def __init__(self, url, key):
        self.url = url.rstrip('/')
        self.key = key
        self.revision = None

    def rpc(self, name, payload):
        request = Request(self.url + '/rest/v1/rpc/' + name,
                          data=json.dumps(payload).encode(), method='POST',
                          headers={'apikey': self.key, 'Authorization': 'Bearer ' + self.key,
                                   'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=15) as response:
                return json.load(response)
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            # Do not expose response bodies, user data, or credentials.
            raise LoyaltyStorageError('loyalty_storage_unavailable') from None

    def load(self):
        state = self.rpc('eatfit_loyalty_load', {})
        self.revision = state['revision']
        return state['profiles']

    def save(self, profiles):
        if self.revision is None:
            raise LoyaltyStorageError('loyalty_storage_not_loaded')
        state = self.rpc('eatfit_loyalty_save',
                         {'expected_revision': self.revision, 'profiles': profiles})
        self.revision = state['revision']

    def register(self, auth_user, profile):
        result = self.rpc('eatfit_loyalty_register', {
            'account_id': auth_user['id'], 'account_email': auth_user['email'].strip().lower(),
            'profile': profile})
        self.revision = result['revision']
        return result


def configured_store(url):
    key = os.getenv('SUPABASE_SERVICE_ROLE_KEY', '').strip()
    if not key:
        raise LoyaltyStorageError('SUPABASE_SERVICE_ROLE_KEY is required; refusing ephemeral profiles')
    return SupabaseLoyaltyStore(url, key)
