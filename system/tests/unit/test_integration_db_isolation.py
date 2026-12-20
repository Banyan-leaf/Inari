"""Guards that keep integration tests away from the live worker database."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from tests.integration._test_db import resolve_test_database_name


class IntegrationDatabaseIsolationTest(unittest.TestCase):
    def test_defaults_to_separate_database(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(resolve_test_database_name("inari"), "inari_test")

    def test_accepts_explicit_test_database(self) -> None:
        with patch.dict(
            os.environ,
            {"TEST_POSTGRES_DB": "inari_contract_test"},
            clear=True,
        ):
            self.assertEqual(
                resolve_test_database_name("inari"),
                "inari_contract_test",
            )

    def test_rejects_production_database_as_test_target(self) -> None:
        with patch.dict(os.environ, {"TEST_POSTGRES_DB": "inari"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "must not use the production"):
                resolve_test_database_name("inari")

    def test_accepts_already_selected_test_database(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(resolve_test_database_name("inari_test"), "inari_test")

    def test_rejects_unsafe_database_identifier(self) -> None:
        with patch.dict(
            os.environ,
            {"TEST_POSTGRES_DB": "inari_test; DROP DATABASE postgres"},
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "simple PostgreSQL identifier"):
                resolve_test_database_name("inari")


if __name__ == "__main__":
    unittest.main()
