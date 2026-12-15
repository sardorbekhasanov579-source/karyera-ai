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


    def test_cv_profile_validation_and_photo_signature(self):
        data = app.clean_cv_data({
            "full_name": "Test Nomzod", "education_level": "bachelor",
            "diploma_status": "yes", "experience_years": "1_3",
            "graduation_year": "2024", "email": "test@example.com",
            "portfolio": "https://example.com"
        })
        self.assertEqual(data["diploma_status"], "yes")
        self.assertEqual(data["experience_years"], "1_3")
        with self.assertRaises(app.Err):
            app.clean_cv_data({"graduation_year": "20xx"})
        with self.assertRaises(app.Err):
            app.clean_cv_data({"diploma_status": "fake"})
        jpeg = bytes([0xff, 0xd8]) + b"test" + bytes([0xff, 0xd9])
        import base64
        photo = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        self.assertEqual(app.clean_cv_photo(photo), photo)
        with self.assertRaises(app.Err):
            app.clean_cv_photo("data:image/png;base64,AAAA")

    def test_cv_data_and_photo_columns_migrate(self):
        conn = app.db()
        try:
            users = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
            apps = {r[1] for r in conn.execute("PRAGMA table_info(applications)")}
            self.assertTrue({"cv_data", "cv_photo", "share_photo"} <= users)
            self.assertTrue({"cv_data", "cv_photo"} <= apps)
        finally:
            conn.close()

    def test_workplace_index_scores_only_verified_practices(self):
        answers = {key: False for key in app.INDEX_KEYS}
        answers["step_free"] = True
        answers["keyboard"] = True
        self.assertEqual(app.index_score(answers), 10)
        self.assertEqual(app.index_score({key: False for key in app.INDEX_KEYS}), 0)
        self.assertEqual(app.index_score({key: True for key in app.INDEX_KEYS}), 100)

    def test_candidate_match_never_uses_disability_category_as_gate(self):
        vacancy = {"cats": "", "field": "it", "fmts": "r", "title": "Python developer",
                   "descr": "Python va ma'lumotlar bilan ishlash", "access": ""}
        profile_a = {"cat": "v", "field": "it", "fmt": "r", "skills": "Python", "access": []}
        profile_b = {"cat": "", "field": "it", "fmt": "r", "skills": "Python", "access": []}
        self.assertEqual(app.match(profile_a, vacancy)[0], app.match(profile_b, vacancy)[0])
        self.assertGreater(app.match(profile_a, vacancy)[0], 0)

    def test_validation_summary_requires_three_to_five_contacts_and_both_cv_variants(self):
        rows = [
            {"outcome": "ready", "cv_codes": "A,B", "reason": ""},
            {"outcome": "ready", "cv_codes": "A", "reason": ""},
            {"outcome": "declined", "cv_codes": "B", "reason": "skills"},
        ]
        result = app.validation_summary(rows)
        self.assertEqual(result["decision"], "confirmed")
        self.assertEqual(result["ready"], 2)
        self.assertTrue(result["criteria_complete"])
        self.assertEqual(result["reasons"], {"skills": 1})

    def test_validation_summary_does_not_confirm_two_or_more_without_two_invites(self):
        rows = [
            {"outcome": "ready", "cv_codes": "A", "reason": ""},
            {"outcome": "declined", "cv_codes": "B", "reason": "cv"},
            {"outcome": "followup", "cv_codes": "A,B", "reason": ""},
        ]
        result = app.validation_summary(rows)
        self.assertEqual(result["decision"], "not_confirmed")
        self.assertFalse(result["confirmed"])

    def test_validation_schema_exists_and_contact_data_is_rejected(self):
        conn = app.db()
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("validation_records", tables)
        finally:
            conn.close()
        self.assertTrue(app.has_contact_details("HR-01 person@example.com"))
        self.assertTrue(app.has_contact_details("telefon +998 90 123 45 67"))
        self.assertFalse(app.has_contact_details("HR-01"))

    def test_employer_accessibility_table_exists(self):
        conn = app.db()
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("employer_accessibility", tables)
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
