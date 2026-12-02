import hashlib
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from co.accounts import Accounts
from co.evidence import Evidence
from scripts.export_usage import export


class MultiuserAccountsTests(unittest.TestCase):
    def test_migrates_legacy_credentials_sessions_and_preserves_equal_users(self):
        root=Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory(dir=root/'var/test-tmp') as folder:
            db=Path(folder)/'db';store=Evidence(db,[],folder)
            salt=secrets.token_hex(16);digest=hashlib.pbkdf2_hmac('sha256',b'legacy-password',bytes.fromhex(salt),600000).hex()
            with store.connection() as c:
                c.execute('CREATE TABLE account_owner(username TEXT PRIMARY KEY,salt TEXT,password_hash TEXT)')
                c.execute('INSERT INTO account_owner VALUES (?,?,?)',('Original',salt,digest))
                c.execute('CREATE TABLE account_sessions(digest TEXT PRIMARY KEY,expires REAL)')
                c.execute('INSERT INTO account_sessions VALUES (?,?)',(hashlib.sha256(b'old-session').hexdigest(),9999999999))
            accounts=Accounts(store,'agent-d11');old=accounts.user('old-session')
            self.assertTrue(old['legacy']);self.assertEqual(old['username'],'Original')
            self.assertEqual(accounts.user(accounts.authenticate('original','legacy-password'))['id'],old['id'])
            token=accounts.authenticate('New-User','new-user-password',register=True);new=accounts.user(token)
            self.assertFalse(new['legacy']);self.assertNotEqual(old['id'],new['id'])
            with self.assertRaises(ValueError):accounts.authenticate('new-user','new-user-password',register=True)
            with self.assertRaises(ValueError):accounts.authenticate('Original','wrong-password')
            summary=export(db)
            self.assertEqual(len(summary['users']),2)
            self.assertNotIn('password_hash',str(summary));self.assertNotIn('new-user-password',str(summary));self.assertNotIn('old-session',str(summary))
            self.assertTrue(any(e['username']=='New-User' and e['action']=='register' for e in summary['usage']))
            self.assertEqual(Accounts(store,'agent-d11').user(token)['id'],new['id'])
