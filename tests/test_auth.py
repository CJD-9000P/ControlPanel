import unittest

from cjd_panel.auth import ActionAccess, PasswordVerifier, password_record


class AuthTests(unittest.TestCase):
    def test_invalid_unicode_is_rejected_by_password_and_action_verifiers(self):
        secret = 'contraseña de prueba'
        invalid = secret + chr(0xD800)
        verifier = PasswordVerifier(password_record(secret))
        self.assertFalse(verifier.verify(invalid))
        self.assertTrue(verifier.verify(secret))
        access = ActionAccess(None, None, secret)
        self.assertFalse(access.verify(invalid))
        self.assertTrue(access.verify(secret))
        with self.assertRaisesRegex(ValueError, 'Unicode no válido'):
            password_record(invalid)
