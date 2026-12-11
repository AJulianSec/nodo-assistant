import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

BACKEND_DIRECTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIRECTORY))

import main  # noqa: E402
from assistant import knowledge, memory, tools  # noqa: E402

REAL_ASYNC_CLIENT = httpx.AsyncClient


def sse(*chunks):
    return "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n"


class DatabaseTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.original_database_path = main.DATABASE_PATH
        self.original_model_provider = main.MODEL_PROVIDER
        main.DATABASE_PATH = Path(self.temp_directory.name) / "test.db"
        main.init_db()

    def tearDown(self):
        main.DATABASE_PATH = self.original_database_path
        main.MODEL_PROVIDER = self.original_model_provider
        self.temp_directory.cleanup()


class CalculatorTests(unittest.TestCase):
    def test_arithmetic_and_functions(self):
        self.assertTrue(tools.calcular("2**10 - 2").endswith("= 1022"))
        self.assertTrue(tools.calcular("sqrt(16) + 1").endswith("= 5"))
        self.assertTrue(tools.calcular("3,5 * 2").endswith("= 7"))

    def test_rejects_code(self):
        self.assertTrue(tools.calcular("__import__('os').system('dir')").startswith("Error"))
        self.assertTrue(tools.calcular("9**99999").startswith("Error"))
        self.assertTrue(tools.calcular("1/0").startswith("Error"))


class SubnetTests(unittest.TestCase):
    def test_slash_27(self):
        data = json.loads(tools.calcular_subred("192.168.10.0/27"))
        self.assertEqual(data["mascara"], "255.255.255.224")
        self.assertEqual(data["wildcard"], "0.0.0.31")
        self.assertEqual(data["hosts_utiles"], 30)
        self.assertEqual(data["broadcast"], "192.168.10.31")
        self.assertEqual(data["primer_host"], "192.168.10.1")
        self.assertEqual(data["ultimo_host"], "192.168.10.30")

    def test_ip_with_mask_and_split(self):
        data = json.loads(tools.calcular_subred("10.1.1.77 255.255.255.0", 26))
        self.assertEqual(data["red"], "10.1.1.0")
        self.assertEqual(data["ip_consultada"], "10.1.1.77")
        self.assertEqual(data["division"]["numero_subredes"], 4)
        self.assertEqual(data["division"]["subredes"][1]["subred"], "10.1.1.64/26")

    def test_point_to_point_and_ipv6(self):
        self.assertEqual(json.loads(tools.calcular_subred("10.0.0.0/30"))["hosts_utiles"], 2)
        self.assertEqual(json.loads(tools.calcular_subred("10.0.0.0/31"))["hosts_utiles"], 2)
        self.assertIn("link-local", json.loads(tools.calcular_subred("fe80::/64"))["tipo"])

    def test_invalid_network(self):
        self.assertTrue(tools.calcular_subred("300.1.1.0/24").startswith("Error"))


class MemoryTests(DatabaseTestCase):
    def test_add_list_delete_and_prompt(self):
        with main.get_db() as db:
            saved = memory.add(db, "  Estudia el CCNA   para febrero ")
            memory.add(db, "estudia el ccna para febrero")  # duplicado
            self.assertEqual(len(memory.list_all(db)), 1)
        self.assertIn("Estudia el CCNA para febrero", main._chat_system_prompt("general", "hola"))
        with main.get_db() as db:
            self.assertTrue(memory.delete(db, saved["id"]))
        self.assertNotIn("CCNA para febrero", main._chat_system_prompt("general", "hola"))

    def test_rejects_empty(self):
        with main.get_db() as db, self.assertRaises(ValueError):
            memory.add(db, "   ")


class KnowledgeTests(DatabaseTestCase):
    def test_chunking_keeps_all_text(self):
        text = "\n\n".join(f"Párrafo {i} " + "palabra " * 60 for i in range(20))
        chunks = knowledge.chunk_text(text)
        self.assertGreater(len(chunks), 3)
        self.assertTrue(all(len(chunk) <= knowledge.CHUNK_CHARS + 10 for chunk in chunks))
        for i in range(20):
            self.assertTrue(any(f"Párrafo {i} " in chunk for chunk in chunks))

    async def test_ingest_search_and_delete_without_embeddings(self):
        doc = await knowledge.ingest(
            main.get_db, None, "apuntes-ospf.md",
            "OSPF usa el algoritmo SPF de Dijkstra.\n\nLa distancia administrativa de OSPF es 110.\n\n"
            "EIGRP tiene distancia administrativa 90.",
        )
        self.assertFalse(doc["duplicate"])
        again = await knowledge.ingest(
            main.get_db, None, "copia.md",
            "OSPF usa el algoritmo SPF de Dijkstra.\n\nLa distancia administrativa de OSPF es 110.\n\n"
            "EIGRP tiene distancia administrativa 90.",
        )
        self.assertTrue(again["duplicate"])

        hits = await knowledge.search(main.get_db, None, "distancia administrativa ospf")
        self.assertTrue(hits)
        self.assertEqual(hits[0]["document"], "apuntes-ospf.md")
        self.assertIn("110", hits[0]["text"])

        with main.get_db() as db:
            self.assertTrue(knowledge.delete_document(db, doc["id"]))
        self.assertEqual(await knowledge.search(main.get_db, None, "ospf"), [])

    async def test_semantic_search_with_fake_embeddings(self):
        class FakeEmbedder:
            async def embed(self, texts, kind):
                return [knowledge._normalize([1.0 if "perro" in t else 0.0, 1.0]) for t in texts]

        await knowledge.ingest(main.get_db, FakeEmbedder(), "a.txt", "Un perro ladra.")
        await knowledge.ingest(main.get_db, FakeEmbedder(), "b.txt", "Un gato maúlla.")
        hits = await knowledge.search(main.get_db, FakeEmbedder(), "perro", limit=1)
        self.assertEqual(hits[0]["document"], "a.txt")


class WebSafetyTests(unittest.IsolatedAsyncioTestCase):
    async def test_blocks_local_addresses(self):
        for url in ("http://127.0.0.1:8000/api/health", "http://localhost:1234", "file:///C:/Windows"):
            self.assertTrue((await tools.leer_web(url)).startswith("Error"))

    async def test_web_tools_hidden_and_refused_when_disabled(self):
        names = {tool["function"]["name"] for tool in tools.definitions(False)}
        self.assertNotIn("buscar_web", names)
        context = tools.ToolContext(db_factory=main.get_db, embedder=None, web_access=False)
        self.assertIn("desactivado", await tools.run("buscar_web", '{"consulta":"x"}', context))


class ToolLoopTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        main.MODEL_PROVIDER = "lmstudio"

    def _client_factory(self, handler):
        transport = httpx.MockTransport(handler)
        return lambda *args, **kwargs: REAL_ASYNC_CLIENT(*args, transport=transport, **kwargs)

    async def _events(self, response):
        content = ""
        async for part in response.body_iterator:
            content += part.decode() if isinstance(part, bytes) else part
        return [
            json.loads(block.removeprefix("data: ").strip())
            for block in content.split("\n\n")
            if block.startswith("data: ")
        ]

    async def test_model_calls_subnet_tool_then_answers(self):
        requests = []

        def handler(request):
            body = json.loads(request.content)
            requests.append(body)
            if len(requests) == 1:
                return httpx.Response(200, text=sse(
                    {"choices": [{"delta": {"reasoning_content": "pienso"}}]},
                    {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {
                        "name": "calcular_subred", "arguments": '{"red": "192.168'}}]}}]},
                    {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {
                        "arguments": '.10.0/27"}'}}]}}]},
                    {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
                ))
            return httpx.Response(200, text=sse(
                {"choices": [{"delta": {"content": "Tiene 30 hosts útiles."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ))

        with patch.object(main.httpx, "AsyncClient", self._client_factory(handler)):
            response = await main.stream_chat(main.ChatRequest(message="¿Hosts de 192.168.10.0/27?"))
            events = await self._events(response)

        types = [event["type"] for event in events]
        self.assertIn("thinking", types)
        self.assertIn("tool_start", types)
        self.assertEqual(types[-1], "done")
        tool_result = next(event for event in events if event["type"] == "tool_result")
        self.assertTrue(tool_result["ok"])
        self.assertIn('"hosts_utiles": 30', tool_result["preview"])

        self.assertIn("tools", requests[0])
        second_messages = requests[1]["messages"]
        self.assertEqual(second_messages[-2]["tool_calls"][0]["function"]["name"], "calcular_subred")
        self.assertEqual(second_messages[-1]["role"], "tool")
        self.assertEqual(second_messages[-1]["tool_call_id"], "c1")

        with main.get_db() as db:
            stored = db.execute(
                "SELECT content FROM messages WHERE role = 'assistant'"
            ).fetchone()["content"]
        self.assertTrue(stored.startswith("<!-- ADRIA_TOOLS "))
        self.assertTrue(stored.endswith("Tiene 30 hosts útiles."))

        # El marcador no vuelve al modelo en el siguiente turno.
        conversation_id = events[0]["conversation_id"]
        requests.clear()

        def handler2(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, text=sse(
                {"choices": [{"delta": {"content": "Vale."}, "finish_reason": "stop"}]},
            ))

        with patch.object(main.httpx, "AsyncClient", self._client_factory(handler2)):
            response = await main.stream_chat(main.ChatRequest(
                message="gracias", conversation_id=conversation_id
            ))
            await self._events(response)
        assistant_history = [m for m in requests[0]["messages"] if m["role"] == "assistant"]
        self.assertFalse(any("ADRIA_TOOLS" in str(m["content"]) for m in assistant_history))

    async def test_retries_without_tools_when_model_rejects_them(self):
        requests = []

        def handler(request):
            body = json.loads(request.content)
            requests.append(body)
            if "tools" in body:
                return httpx.Response(400, json={"error": "tools not supported"})
            return httpx.Response(200, text=sse(
                {"choices": [{"delta": {"content": "Hola"}, "finish_reason": "stop"}]},
            ))

        with patch.object(main.httpx, "AsyncClient", self._client_factory(handler)):
            response = await main.stream_chat(main.ChatRequest(message="hola"))
            events = await self._events(response)
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(len(requests), 2)
        self.assertNotIn("tools", requests[1])

    async def test_answer_left_in_reasoning_is_recovered(self):
        def handler(request):
            body = json.loads(request.content)
            if not any(m["role"] == "tool" for m in body["messages"]):
                return httpx.Response(200, text=sse(
                    {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {
                        "name": "calcular", "arguments": '{"expresion": "2+2"}'}}]}}]},
                    {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
                ))
            return httpx.Response(200, text=sse(
                {"choices": [{"delta": {"reasoning_content": "El resultado es **4**."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ))

        with patch.object(main.httpx, "AsyncClient", self._client_factory(handler)):
            response = await main.stream_chat(main.ChatRequest(message="2+2"))
            events = await self._events(response)
        text = "".join(e["content"] for e in events if e["type"] == "token")
        self.assertIn("El resultado es **4**.", text)

    async def test_empty_monologue_triggers_one_nudge(self):
        requests = []

        def handler(request):
            body = json.loads(request.content)
            requests.append(body)
            if body["messages"][-1]["role"] == "user" and "Responde ahora" in body["messages"][-1]["content"]:
                return httpx.Response(200, text=sse(
                    {"choices": [{"delta": {"content": "Son 4."}, "finish_reason": "stop"}]},
                ))
            return httpx.Response(200, text=sse(
                {"choices": [{"delta": {"reasoning_content": "The user wants 2+2."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ))

        with patch.object(main.httpx, "AsyncClient", self._client_factory(handler)):
            response = await main.stream_chat(main.ChatRequest(message="2+2"))
            events = await self._events(response)
        self.assertEqual(len(requests), 2)
        self.assertIn("Son 4.", "".join(e.get("content", "") for e in events if e["type"] == "token"))

    async def test_tools_can_be_disabled(self):
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, text=sse(
                {"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]},
            ))

        await main.update_assistant_settings(main.AssistantSettingsUpdate(tools_enabled=False))
        with patch.object(main.httpx, "AsyncClient", self._client_factory(handler)):
            response = await main.stream_chat(main.ChatRequest(message="hola"))
            await self._events(response)
        self.assertNotIn("tools", requests[0])

    async def test_memory_tool_saves_memory(self):
        context = tools.ToolContext(db_factory=main.get_db, embedder=None)
        result = await tools.run("guardar_memoria", '{"dato": "Prefiere respuestas cortas"}', context)
        self.assertIn("Guardado", result)
        memories = await main.list_memories()
        self.assertEqual(memories[0]["content"], "Prefiere respuestas cortas")
        self.assertEqual(memories[0]["source"], "adria")


if __name__ == "__main__":
    unittest.main()
