"""Cambio de nombre ADRIA -> Nodo: lo nuevo manda y lo antiguo se sigue aceptando."""

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import naming
from chat_attachments import FILE_CONTEXT_PATTERN
from security import local_guard


class EnvTests(unittest.TestCase):
    def test_new_variable_wins(self):
        with mock.patch.dict(os.environ, {"NODO_MODEL": "nuevo", "ADRIA_MODEL": "antiguo"}):
            self.assertEqual(naming.env("MODEL"), "nuevo")

    def test_legacy_variable_still_works(self):
        with mock.patch.dict(os.environ, {"ADRIA_MODEL": "antiguo"}, clear=False):
            os.environ.pop("NODO_MODEL", None)
            self.assertEqual(naming.env("MODEL"), "antiguo")

    def test_default_when_neither_exists(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(naming.env("MODEL", "por-defecto"), "por-defecto")

    def test_allowed_hosts_accepts_both_prefixes(self):
        env = {"NODO_ALLOWED_HOSTS": "nuevo.lan", "ADRIA_ALLOWED_HOSTS": "antiguo.lan"}
        with mock.patch.dict(os.environ, env):
            hosts = local_guard.allowed_hosts()
        self.assertIn("nuevo.lan", hosts)
        self.assertIn("antiguo.lan", hosts)


class DatabaseFileTests(unittest.TestCase):
    def test_new_install_uses_nodo_db(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(naming.database_file(Path(folder)).name, "nodo.db")

    def test_existing_install_keeps_its_database(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "adria_ai.db").write_bytes(b"")
            self.assertEqual(naming.database_file(Path(folder)).name, "adria_ai.db")

    def test_nodo_db_wins_when_both_exist(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("adria_ai.db", "nodo.db"):
                (Path(folder) / name).write_bytes(b"")
            self.assertEqual(naming.database_file(Path(folder)).name, "nodo.db")


class MarkerTests(unittest.TestCase):
    def test_file_context_pattern_reads_old_and_new_messages(self):
        for prefix in ("NODO", "ADRIA"):
            text = f"<!-- {prefix}_FILE_CONTEXT -->\ncontenido\n<!-- /{prefix}_FILE_CONTEXT -->"
            match = FILE_CONTEXT_PATTERN.search(text)
            self.assertIsNotNone(match, prefix)
            self.assertEqual(match.group(2), "contenido")

    def test_tools_marker_reads_old_and_new_messages(self):
        pattern = re.compile(rf"^<!-- {naming.marker_pattern('TOOLS')} (.*?) -->")
        for prefix in ("NODO", "ADRIA"):
            self.assertIsNotNone(pattern.match(f'<!-- {prefix}_TOOLS ["calcular_subred"] -->'))


if __name__ == "__main__":
    unittest.main()
