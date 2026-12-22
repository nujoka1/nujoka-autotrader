import unittest

from autotrader.qdm_bulk import license_server_unreachable


class LicenseSignatureTests(unittest.TestCase):

    def test_alternative_connectivity_error(self):
        self.assertTrue(license_server_unreachable(
            1,
            "Exit app - Invalid license - Error verifying license "
            "on server, check internet connection."
        ))

    def test_permanent_and_unrelated_errors(self):
        for message in (
            "Exit app - License expired",
            "Exit app - Invalid license",
            "No space left on device",
            "",
        ):
            with self.subTest(message=message):
                self.assertFalse(
                    license_server_unreachable(1, message)
                )

    def test_successful_exit_not_retried(self):
        self.assertFalse(license_server_unreachable(
            0,
            "Exit app - Invalid license - Error verifying license "
            "on server, check internet connection."
        ))


if __name__ == "__main__":
    unittest.main()
