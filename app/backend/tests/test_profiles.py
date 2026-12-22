import re
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIRECTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIRECTORY))

import main  # noqa: E402
from assistant import profiles  # noqa: E402

FRONTEND_PROFILES = BACKEND_DIRECTORY.parent / "frontend" / "app" / "profiles.ts"


class ProfilesTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.original_database_path = main.DATABASE_PATH
        main.DATABASE_PATH = Path(self.temp_directory.name) / "test.db"
        main.init_db()
        self.client = TestClient(main.app)

    def tearDown(self):
        main.DATABASE_PATH = self.original_database_path
        self.temp_directory.cleanup()

    def test_cada_modo_tiene_instrucciones_propias(self):
        self.assertEqual(
            set(profiles.PROFILE_IDS),
            {"general", "cyberlab", "tutor", "casos", "entrevista", "logs"},
        )
        prompts = list(profiles.PROMPTS.values())
        self.assertEqual(len(prompts), len(set(prompts)))
        for profile_id in profiles.PROFILE_IDS:
            self.assertIn(profiles.PROMPTS[profile_id], main._chat_system_prompt(profile_id, "hola"))

    def test_modos_interactivos_avanzan_de_turno_en_turno(self):
        self.assertIn("UN PASO POR MENSAJE", profiles.PROMPTS["tutor"])
        self.assertIn("NUNCA reveles la causa", profiles.PROMPTS["casos"])
        self.assertIn("UNA pregunta por mensaje", profiles.PROMPTS["entrevista"])

    def test_se_pueden_crear_conversaciones_en_los_modos_nuevos(self):
        for profile_id in ("tutor", "casos", "entrevista", "logs"):
            response = self.client.post("/api/conversations", json={"profile": profile_id})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["profile"], profile_id)

    def test_un_modo_inexistente_se_rechaza(self):
        response = self.client.post("/api/conversations", json={"profile": "hacker"})
        self.assertEqual(response.status_code, 422)

    def test_las_simulaciones_no_generan_laboratorios(self):
        self.assertIn("tutor", main.LAB_GENERATION_PROFILES)
        for profile_id in ("casos", "entrevista", "logs"):
            self.assertNotIn(profile_id, main.LAB_GENERATION_PROFILES)

    def test_el_frontend_conoce_los_mismos_modos(self):
        source = FRONTEND_PROFILES.read_text(encoding="utf-8")
        frontend_ids = set(re.findall(r'^\s*id: "([a-z]+)"', source, re.MULTILINE))
        self.assertEqual(frontend_ids, set(profiles.PROFILE_IDS))


if __name__ == "__main__":
    unittest.main()
