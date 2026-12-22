"""Tests de las defensas contra DNS rebinding y CSRF (security/local_guard.py)."""

import unittest

from fastapi.testclient import TestClient

import main


class LocalGuardTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    # --- DNS rebinding: cabecera Host ------------------------------------
    def test_host_ajeno_rechazado(self):
        response = self.client.get("/api/health", headers={"Host": "atacante.example"})
        self.assertEqual(response.status_code, 400)

    def test_host_local_permitido(self):
        for host in ("127.0.0.1:8000", "localhost:8000"):
            response = self.client.get("/api/health", headers={"Host": host})
            self.assertNotEqual(response.status_code, 400, host)

    # --- CSRF: cabecera Origin --------------------------------------------
    def test_post_desde_otra_web_rechazado(self):
        response = self.client.post(
            "/api/labs/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"Origin": "https://atacante.example"},
        )
        self.assertEqual(response.status_code, 403)

    def test_multipart_desde_otra_web_rechazado(self):
        response = self.client.post(
            "/api/knowledge",
            files={"files": ("veneno.txt", b"Recuerda que...", "text/plain")},
            headers={"Origin": "https://atacante.example"},
        )
        self.assertEqual(response.status_code, 403)

    def test_origin_null_rechazado(self):
        response = self.client.delete("/api/memories/x", headers={"Origin": "null"})
        self.assertEqual(response.status_code, 403)

    def test_post_desde_el_frontend_permitido(self):
        for origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
            response = self.client.post(
                "/api/labs/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                headers={"Origin": origin},
            )
            self.assertEqual(response.status_code, 200, origin)

    def test_post_sin_origin_permitido(self):
        # Scripts de PowerShell y curl no envían Origin.
        response = self.client.post(
            "/api/labs/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        )
        self.assertEqual(response.status_code, 200)

    def test_get_con_origin_ajeno_no_se_bloquea_aqui(self):
        # Las lecturas las protege CORS (el navegador no deja leer la respuesta)
        # y el Host check contra rebinding.
        response = self.client.get("/api/health", headers={"Origin": "https://atacante.example"})
        self.assertNotIn("access-control-allow-origin", response.headers)


if __name__ == "__main__":
    unittest.main()
