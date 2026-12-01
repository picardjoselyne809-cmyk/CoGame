import tempfile
import unittest
from pathlib import Path
from co.accounts import Accounts
from co.evidence import Evidence


class AccountTests(unittest.TestCase):
    def test_setup_login_logout_and_persistence(self):
        root=Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory(dir=root/'var/test-tmp') as folder:
            store=Evidence(Path(folder)/'db',[],folder)
            auth=Accounts(store,'agent-d11')
            token=auth.authenticate('owner','a-long-test-password',setup=True)
            self.assertEqual(auth.viewer(token),'agent-d11')
            self.assertEqual(Accounts(store,'agent-d11').viewer(token),'agent-d11')
            with self.assertRaises(ValueError):auth.authenticate('another','a-long-test-password',setup=True)
            with self.assertRaises(ValueError):auth.authenticate('owner','wrong-password')
            token2=auth.authenticate('owner','a-long-test-password')
            auth.logout(token2);self.assertIsNone(auth.viewer(token2))
            with store.connection() as c:
                self.assertNotIn('a-long-test-password',str(c.execute('SELECT * FROM account_owner').fetchall()))
                self.assertNotIn(token,str(c.execute('SELECT * FROM account_sessions').fetchall()))
