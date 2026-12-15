import os
import tempfile
import unittest
from pathlib import Path

# Keep tests isolated from any local developer database.
_tmp = tempfile.TemporaryDirectory()
os.environ['DB_PATH'] = str(Path(_tmp.name) / 'test.db')

import app


class CandidateFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.init_db()

    def test_candidate_cv_hides_email_and_phone(self):
        cv = 'Email: person@example.com\nTelefon: +998 90 123 45 67\nTajriba: Python dasturchi'
        safe = app.redact_candidate_cv(cv)
        self.assertNotIn('person@example.com', safe)
        self.assertNotIn('+998 90 123 45 67', safe)
        self.assertIn('Python dasturchi', safe)

    def test_sensitive_needs_are_hidden_without_separate_consent(self):
        cv = 'Nogironlik toifasi: ko‘zi ojiz\nTajriba: QA tester'
        safe = app.redact_candidate_cv(cv, share_needs=False)
        self.assertNotIn('ko‘zi ojiz', safe)
        self.assertIn('QA tester', safe)

    def test_needs_can_be_shared_only_when_opted_in(self):
        cv = 'Moslashtirish ehtiyoji: ekran o‘quvchi'
        safe = app.redact_candidate_cv(cv, share_needs=True)
        self.assertIn('ekran o‘quvchi', safe)

    def test_new_invitation_table_and_visibility_columns_exist(self):
        conn = app.db()
        try:
            users = {r[1] for r in conn.execute('PRAGMA table_info(users)')}
            self.assertTrue({'cv_visible', 'share_needs', 'verified'} <= users)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn('candidate_invites', tables)
        finally:
            conn.close()

    def test_numeric_invitation_and_verification_routes_match(self):
        invitation = [r for r in app.ROUTES if r[0] == 'PUT' and 'candidate-invitations' in r[1].pattern]
        verification = [r for r in app.ROUTES if r[0] == 'POST' and '/api/employers/' in r[1].pattern]
        self.assertEqual(len(invitation), 1)
        self.assertEqual(len(verification), 1)
        self.assertTrue(invitation[0][1].match('/api/candidate-invitations/123'))
        self.assertTrue(verification[0][1].match('/api/employers/456/verify'))


if __name__ == '__main__':
    unittest.main()
