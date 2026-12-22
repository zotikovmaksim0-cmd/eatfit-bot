import io
import json
import unittest
from unittest.mock import patch
from urllib.error import URLError
from service.loyalty_store import SupabaseLoyaltyStore, LoyaltyStorageError, configured_store


class StoreTests(unittest.TestCase):
    def test_load_then_versioned_save(self):
        store = SupabaseLoyaltyStore('https://example.invalid', 'test-key')
        with patch.object(store, 'rpc', side_effect=[{'revision': 7, 'profiles': {'p': {'name': 'A'}}}, {'revision': 8}]) as rpc:
            profiles = store.load()
            store.save(profiles)
            self.assertEqual(store.revision, 8)
            self.assertEqual(rpc.call_args.args[1]['expected_revision'], 7)

    def test_cold_start_loads_existing_profile(self):
        data = {'revision': 3, 'profiles': {'p': {'welcome_bonus_granted': True}}}
        with patch.object(SupabaseLoyaltyStore, 'rpc', return_value=data):
            first = SupabaseLoyaltyStore('u', 'k').load()
            second = SupabaseLoyaltyStore('u', 'k').load()
            self.assertEqual(first, second)

    def test_storage_outage_is_not_empty_profile(self):
        store = SupabaseLoyaltyStore('https://example.invalid', 'test-key')
        with patch('service.loyalty_store.urlopen', side_effect=URLError('offline')):
            with self.assertRaises(LoyaltyStorageError):
                store.load()

    def test_no_key_never_uses_local_file(self):
        with patch.dict('os.environ', {}, clear=True):
            with self.assertRaises(LoyaltyStorageError):
                configured_store('https://example.invalid')

    def test_unloaded_state_cannot_overwrite_profiles(self):
        with self.assertRaises(LoyaltyStorageError):
            SupabaseLoyaltyStore('u', 'k').save({})

    def test_register_uses_server_identity(self):
        store = SupabaseLoyaltyStore('u', 'k')
        with patch.object(store, 'rpc', return_value={'revision': 9}) as rpc:
            store.register({'id': 'verified-id', 'email': 'A@B.COM'}, {'phone': 'p'})
            self.assertEqual(rpc.call_args.args[1]['account_id'], 'verified-id')
            self.assertEqual(rpc.call_args.args[1]['account_email'], 'a@b.com')


if __name__ == '__main__':
    unittest.main()
