import asyncio
import base64
from io import BytesIO
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException
from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches


BACKEND_DIRECTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIRECTORY))

import main


REAL_ASYNC_CLIENT = httpx.AsyncClient


class StreamingChatTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_directory.name) / "test.db"
        self.original_database_path = main.DATABASE_PATH
        self.original_model_provider = main.MODEL_PROVIDER
        main.DATABASE_PATH = self.database_path
        main.MODEL_PROVIDER = "ollama"
        main.init_db()
        self.conversation_id = None

    def tearDown(self):
        main.DATABASE_PATH = self.original_database_path
        main.MODEL_PROVIDER = self.original_model_provider
        self.temp_directory.cleanup()

    def _client_factory(self, handler):
        transport = httpx.MockTransport(handler)
        return lambda *args, **kwargs: REAL_ASYNC_CLIENT(
            *args, transport=transport, **kwargs
        )

    def _messages(self):
        with main.get_db() as db:
            return db.execute(
                """
                SELECT role, content
                FROM messages
                ORDER BY rowid
                """
            ).fetchall()

    async def _read_events(self, response):
        content = ""
        async for part in response.body_iterator:
            content += part.decode() if isinstance(part, bytes) else part
        return [
            json.loads(block.removeprefix("data: ").strip())
            for block in content.split("\n\n")
            if block.startswith("data: ")
        ]

    async def test_streams_tokens_and_persists_both_messages(self):
        chunks = [
            {"message": {"content": "Hola "}, "done": False},
            {"message": {"content": "mundo."}, "done": False},
            {"message": {}, "done": True},
        ]
        captured_payload = {}

        def handler(request):
            captured_payload.update(json.loads(request.content))
            body = "".join(f"{json.dumps(chunk)}\n" for chunk in chunks)
            return httpx.Response(200, content=body)

        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            response = await main.stream_chat(
                main.ChatRequest(message="  Hola  ")
            )
            events = await self._read_events(response)

        self.assertEqual(response.media_type, "text/event-stream")
        self.assertTrue(captured_payload["stream"])
        self.assertEqual(
            [event["content"] for event in events if event["type"] == "token"],
            ["Hola ", "mundo."],
        )
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(
            [(row["role"], row["content"]) for row in self._messages()],
            [("user", "Hola"), ("assistant", "Hola mundo.")],
        )

    async def test_non_streaming_chat_returns_the_full_answer(self):
        chunks = [
            {"message": {"content": "Hola "}, "done": False},
            {"message": {"content": "mundo."}, "done": False},
            {"message": {}, "done": True},
        ]

        def handler(request):
            body = "".join(f"{json.dumps(chunk)}\n" for chunk in chunks)
            return httpx.Response(200, content=body)

        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            result = await main.chat(main.ChatRequest(message="Hola"))

        self.assertEqual(result["response"], "Hola mundo.")
        self.assertTrue(result["conversation_id"])
        self.assertEqual(
            [(row["role"], row["content"]) for row in self._messages()],
            [("user", "Hola"), ("assistant", "Hola mundo.")],
        )

    async def test_non_streaming_chat_reports_model_errors(self):
        def handler(request):
            raise httpx.ConnectError("sin conexión", request=request)

        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            with self.assertRaises(HTTPException) as caught:
                await main.chat(main.ChatRequest(message="Hola"))

        self.assertEqual(caught.exception.status_code, 502)

    async def test_chat_generates_and_links_a_requested_ccna_lab(self):
        lab = type(
            "GeneratedLab",
            (),
            {
                "title": "VLAN y trunk",
                "platform": "packet_tracer",
                "devices": [1, 2],
                "tasks": [1, 2, 3],
            },
        )()
        generator = AsyncMock(return_value=("lab-123", lab, []))

        with (
            patch.object(main, "generate_from_request", generator),
            patch.object(
                main.lab_store,
                "get_packet_tracer_job",
                return_value={
                    "status": "pending",
                    "output_path": r"D:\ADRIA-AI\projects\packet-tracer\adria-test.pkt",
                },
            ),
            patch.object(
                main.lab_store,
                "packet_tracer_bridge_status",
                return_value={"online": True, "last_seen": "now"},
            ),
        ):
            response = await main.stream_chat(
                main.ChatRequest(
                    message=(
                        "Genérame un laboratorio CCNA de VLAN para Cisco Packet Tracer"
                    )
                )
            )
            events = await self._read_events(response)

        generator.assert_awaited_once()
        self.assertEqual(events[-1]["type"], "done")
        assistant_message = self._messages()[-1]["content"]
        self.assertIn("/labs?lab_id=lab-123", assistant_message)
        self.assertIn("Creación nativa", assistant_message)
        self.assertIn("enviado al módulo activo", assistant_message)
        self.assertIn("adria-test.pkt", assistant_message)
        self.assertFalse(
            main._is_lab_generation_request(
                "¿Qué es una VLAN en Cisco Packet Tracer?"
            )
        )

    async def test_cyberlab_chat_receives_relevant_local_knowledge_with_citations(self):
        captured_payload = {}

        def handler(request):
            captured_payload.update(json.loads(request.content))
            return httpx.Response(
                200,
                content=json.dumps(
                    {"message": {"content": "Respuesta"}, "done": True}
                ) + "\n",
            )

        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            response = await main.stream_chat(
                main.ChatRequest(
                    message="¿Qué rangos IPv4 son privados según RFC 1918?",
                    profile="cyberlab",
                )
            )
            events = await self._read_events(response)

        system_prompt = captured_payload["messages"][0]["content"]
        self.assertIn("RFC 1918", system_prompt)
        self.assertIn("rfc-editor.org/rfc/rfc1918", system_prompt)
        self.assertEqual(events[-1]["type"], "done")

    async def test_limits_old_attachment_context_without_dropping_history(self):
        def user_message(message_id, context):
            return {
                "id": message_id,
                "role": "user",
                "content": (
                    f"Pregunta {message_id}\n\n"
                    "<!-- ADRIA_ATTACHMENTS [\"archivo.txt\"] -->\n"
                    "<!-- ADRIA_FILE_CONTEXT -->\n"
                    f"{context}\n"
                    "<!-- /ADRIA_FILE_CONTEXT -->"
                ),
            }

        history = [
            user_message("old", "o" * 50000),
            user_message("latest", "n" * 50000),
        ]
        limited_history, truncated = main._limit_chat_attachment_context(history)

        self.assertTrue(truncated)
        self.assertEqual(len(limited_history), 2)
        original_context = main.FILE_CONTEXT_PATTERN.search(history[0]["content"])
        self.assertEqual(original_context.group(2), "o" * 50000)
        latest_context = main.FILE_CONTEXT_PATTERN.search(
            limited_history[1]["content"]
        )
        old_context = main.FILE_CONTEXT_PATTERN.search(
            limited_history[0]["content"]
        )
        self.assertEqual(latest_context.group(2), "n" * 50000)
        self.assertTrue(old_context.group(2).startswith("o" * 10000))
        self.assertIn("adjuntos antiguos", old_context.group(2))

    async def test_openjarvis_agent_list_is_proxied(self):
        agent = {"id": "agent-123", "name": "Ayudante", "status": "idle"}

        def handler(request):
            self.assertEqual(
                str(request.url),
                "http://127.0.0.1:8001/v1/managed-agents",
            )
            return httpx.Response(200, json={"agents": [agent]})

        client = REAL_ASYNC_CLIENT(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test",
        )
        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            response = await client.get("/api/openjarvis/agents")
        await client.aclose()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"agents": [agent]})

    async def test_openjarvis_agent_run_is_proxied_and_validates_id(self):
        def handler(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(
                str(request.url),
                "http://127.0.0.1:8001/v1/managed-agents/agent-123/run",
            )
            return httpx.Response(
                200,
                json={"status": "running", "agent_id": "agent-123"},
            )

        client = REAL_ASYNC_CLIENT(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test",
        )
        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            response = await client.post("/api/openjarvis/agents/agent-123/run")
            invalid_response = await client.post(
                "/api/openjarvis/agents/bad.id/run"
            )
        await client.aclose()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "running")
        self.assertEqual(invalid_response.status_code, 400)

    async def test_lmstudio_model_list_uses_api_ids_and_omits_embeddings(self):
        with patch.object(main, "MODEL_PROVIDER", "lmstudio"):
            models = main._normalize_model_list(
                {
                    "data": [
                        {"id": "qwen3.5-9b", "owned_by": "local"},
                        {"id": "text-embedding-nomic-v1.5", "owned_by": "local"},
                    ]
                }
            )

        self.assertEqual([model["name"] for model in models], ["qwen3.5-9b"])

    async def test_lmstudio_image_messages_use_openai_compatible_content(self):
        with patch.object(main, "MODEL_PROVIDER", "lmstudio"):
            messages = main._build_chat_messages(
                "system",
                [{"id": "user-1", "role": "user", "content": "Describe this"}],
                {
                    "user-1": [
                        {
                            "media_type": "image/png",
                            "data": "aGVsbG8=",
                        }
                    ]
                },
            )

        self.assertEqual(
            messages[1]["content"],
            [
                {"type": "text", "text": "Describe this"},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": "data:image/png;base64,aGVsbG8=",
                    },
                },
            ],
        )

    async def test_lmstudio_sse_stream_uses_loaded_model_id(self):
        captured_request = {}

        def handler(request):
            captured_request["url"] = str(request.url)
            captured_request["payload"] = json.loads(request.content)
            return httpx.Response(
                200,
                content=(
                    'data: {"choices":[{"delta":{"content":"Qwen listo"},'
                    '"finish_reason":null}]}\n\n'
                    'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
                    "data: [DONE]\n\n"
                ),
            )

        with (
            patch.object(main, "MODEL_PROVIDER", "lmstudio"),
            patch.object(
                main.httpx,
                "AsyncClient",
                side_effect=self._client_factory(handler),
            ),
        ):
            response = await main.stream_chat(
                main.ChatRequest(message="Comprueba el modelo")
            )
            events = await self._read_events(response)

        self.assertEqual(captured_request["url"], "http://localhost:1234/v1/chat/completions")
        self.assertEqual(captured_request["payload"]["model"], "qwen3.5-9b")
        self.assertTrue(captured_request["payload"]["stream"])
        self.assertEqual(
            [event["content"] for event in events if event["type"] == "token"],
            ["Qwen listo"],
        )
        self.assertEqual(events[-1]["type"], "done")

    async def test_ollama_error_is_reported_without_fake_reply(self):
        def handler(_request):
            return httpx.Response(
                200,
                content=json.dumps({"error": "modelo no disponible"}) + "\n",
            )

        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            response = await main.stream_chat(
                main.ChatRequest(message="Pregunta")
            )
            events = await self._read_events(response)

        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("modelo no disponible", events[-1]["detail"])
        self.assertEqual(
            [(row["role"], row["content"]) for row in self._messages()],
            [("user", "Pregunta")],
        )

    async def test_cancellation_persists_partial_reply(self):
        token_received = asyncio.Event()

        class SlowStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield (
                    json.dumps(
                        {"message": {"content": "Respuesta parcial"}, "done": False}
                    ).encode()
                    + b"\n"
                )
                token_received.set()
                await asyncio.Event().wait()

            async def aclose(self):
                return None

        def handler(_request):
            return httpx.Response(200, stream=SlowStream())

        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            response = await main.stream_chat(
                main.ChatRequest(message="Detener respuesta")
            )

            async def consume():
                async for _part in response.body_iterator:
                    pass

            task = asyncio.create_task(consume())
            await asyncio.wait_for(token_received.wait(), timeout=2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        self.assertEqual(
            [(row["role"], row["content"]) for row in self._messages()],
            [
                ("user", "Detener respuesta"),
                ("assistant", "Respuesta parcial"),
            ],
        )

    async def test_rejects_empty_messages_before_streaming(self):
        with self.assertRaises(main.HTTPException) as error:
            await main.stream_chat(main.ChatRequest(message="   "))

        self.assertEqual(error.exception.status_code, 400)
        self.assertEqual(self._messages(), [])

    async def test_extracts_plain_text_uploads(self):
        uploaded_file = main.UploadFile(
            filename="notas.txt",
            file=BytesIO(b"\xef\xbb\xbfResumen del proyecto"),
        )

        attachments = await main._read_chat_attachments([uploaded_file])

        self.assertEqual(len(attachments), 1)
        self.assertEqual(attachments[0].name, "notas.txt")
        self.assertEqual(attachments[0].text, "Resumen del proyecto")

    async def test_extracts_office_document_uploads(self):
        docx_data = BytesIO()
        document = Document()
        document.add_paragraph("Texto del documento")
        document.save(docx_data)

        xlsx_data = BytesIO()
        workbook = Workbook()
        workbook.active.append(["Nombre", "Estado"])
        workbook.active.append(["Tarea", "Lista"])
        workbook.save(xlsx_data)

        pptx_data = BytesIO()
        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        text_box = slide.shapes.add_textbox(
            Inches(1), Inches(1), Inches(4), Inches(1)
        )
        text_box.text = "Texto de la presentacion"
        presentation.save(pptx_data)

        uploads = [
            main.UploadFile(filename="informe.docx", file=BytesIO(docx_data.getvalue())),
            main.UploadFile(filename="datos.xlsx", file=BytesIO(xlsx_data.getvalue())),
            main.UploadFile(filename="presentacion.pptx", file=BytesIO(pptx_data.getvalue())),
        ]
        attachments = await main._read_chat_attachments(uploads)

        self.assertIn("Texto del documento", attachments[0].text)
        self.assertIn("Tarea", attachments[1].text)
        self.assertIn("Texto de la presentacion", attachments[2].text)

    async def test_rejects_unreadable_binary_uploads(self):
        uploaded_file = main.UploadFile(
            filename="programa.exe",
            file=BytesIO(b"\x00\x01\x02\x03"),
        )

        with self.assertRaises(HTTPException) as error:
            await main._read_chat_attachments([uploaded_file])

        self.assertEqual(error.exception.status_code, 415)

    async def test_streams_and_persists_uploaded_image(self):
        image_data = b"\x89PNG\r\n\x1a\nsample-image"
        captured_payload = {}

        def handler(request):
            captured_payload.update(json.loads(request.content))
            return httpx.Response(
                200,
                content=json.dumps(
                    {"message": {"content": "Veo una imagen."}, "done": True}
                ) + "\n",
            )

        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            response = await main._stream_chat(
                main.ChatRequest(message="¿Qué aparece?"),
                [
                    main.ChatAttachment(
                        name="foto.png",
                        media_type="image/png",
                        image_data=image_data,
                    )
                ],
            )
            events = await self._read_events(response)

        user_message = captured_payload["messages"][-1]
        self.assertEqual(user_message["images"], [base64.b64encode(image_data).decode()])
        self.assertIn("ADRIA_ATTACHMENTS [\"foto.png\"]", user_message["content"])
        self.assertEqual(events[-1]["type"], "done")
        with main.get_db() as db:
            attachment = db.execute(
                "SELECT name, content FROM message_attachments"
            ).fetchone()
        self.assertEqual(attachment["name"], "foto.png")
        self.assertEqual(attachment["content"], image_data)

    async def test_multipart_chat_endpoint_streams_file_context(self):
        captured_payload = {}

        def handler(request):
            captured_payload.update(json.loads(request.content))
            return httpx.Response(
                200,
                content=json.dumps(
                    {"message": {"content": "El archivo contiene notas."}, "done": True}
                ) + "\n",
            )

        client = REAL_ASYNC_CLIENT(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test",
        )
        with patch.object(
            main.httpx,
            "AsyncClient",
            side_effect=self._client_factory(handler),
        ):
            response = await client.post(
                "/api/chat/stream-with-files",
                data={"message": "Resume este archivo", "profile": "general"},
                files={"files": ("notas.txt", b"Notas de la reunion", "text/plain")},
            )
        await client.aclose()

        self.assertEqual(response.status_code, 200)
        self.assertIn("Notas de la reunion", captured_payload["messages"][-1]["content"])
        self.assertIn('"attachments": ["notas.txt"]', response.text)


if __name__ == "__main__":
    unittest.main()
