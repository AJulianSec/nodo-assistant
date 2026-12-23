import asyncio
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException
from starlette.requests import Request
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from labs import export, grader, knowledge, live, llm, store, validator
from labs.models import DeviceAccess, GenerateRequest, Lab

GOOD_LAB = {
    "title": "Router-on-a-stick para la oficina de Valencia",
    "scenario": "La oficina necesita separar Ventas y Administración en VLAN distintas.",
    "topic_ids": ["2.1"],
    "difficulty": "basico",
    "platform": "packet_tracer",
    "objectives": ["Crear VLAN", "Configurar un trunk", "Enrutar entre VLAN"],
    "devices": [
        {"name": "R1", "role": "router", "model": "ISR4331"},
        {"name": "SW1", "role": "switch", "model": "2960"},
        {"name": "PC1", "role": "pc", "model": "PC"},
        {"name": "PC2", "role": "pc", "model": "PC"},
    ],
    "links": [
        {"a": "R1", "a_if": "Gi0/0/0", "b": "SW1", "b_if": "Gi0/1"},
        {"a": "PC1", "a_if": "FastEthernet0", "b": "SW1", "b_if": "Fa0/1"},
        {"a": "PC2", "a_if": "FastEthernet0", "b": "SW1", "b_if": "Fa0/2"},
    ],
    "vlans": [{"id": 10, "name": "VENTAS"}, {"id": 20, "name": "ADMIN"}],
    "addressing": [
        {"device": "R1", "interface": "Gi0/0/0.10", "ipv4": "192.168.10.1/24", "vlan": 10},
        {"device": "R1", "interface": "Gi0/0/0.20", "ipv4": "192.168.20.1/24", "vlan": 20},
        {"device": "PC1", "interface": "FastEthernet0", "ipv4": "192.168.10.10/24", "gateway": "192.168.10.1", "vlan": 10},
        {"device": "PC2", "interface": "FastEthernet0", "ipv4": "192.168.20.10/24", "gateway": "192.168.20.1", "vlan": 20},
    ],
    "tasks": [
        {"id": "T1", "title": "VLAN", "detail": "Crea las VLAN 10 y 20 en SW1.", "topic_id": "2.1"},
        {"id": "T2", "title": "Trunk", "detail": "Configura Gi0/1 como trunk.", "topic_id": "2.1"},
    ],
    "initial_configs": [
        {"device": "R1", "config": "hostname R1"},
        {"device": "SW1", "config": "hostname SW1"},
    ],
    "solution_configs": [
        {"device": "R1", "config": (
            "```\nR1(config)# interface GigabitEthernet0/0/0\n no shutdown\n"
            "interface GigabitEthernet0/0/0.10\n encapsulation dot1Q 10\n ip address 192.168.10.1 255.255.255.0\n"
            "interface GigabitEthernet0/0/0.20\n encapsulation dot1Q 20\n ip address 192.168.20.1 255.255.255.0\n```"
        )},
        {"device": "SW1", "config": (
            "vlan 10\n name VENTAS\nvlan 20\n name ADMIN\n"
            "interface FastEthernet0/1\n switchport mode access\n switchport access vlan 10\n"
            "interface FastEthernet0/2\n switchport mode access\n switchport access vlan 20\n"
            "interface GigabitEthernet0/1\n switchport mode trunk\n switchport trunk allowed vlan 10,20"
        )},
    ],
    "checks": [
        {"id": "C1", "task_id": "T2", "device": "SW1", "command": "show interfaces trunk",
         "expect": ["Gi0/1", "10,20"], "description": "Trunk activo"},
    ],
    "faults": [],
}

SHOW_IP_INT_BRIEF = """Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet0/0/0   unassigned      YES unset  up                    up
GigabitEthernet0/0/0.10 192.168.10.1   YES manual up                    up
GigabitEthernet0/0/0.20 192.168.20.1   YES manual up                    up
GigabitEthernet0/0/1   unassigned      YES unset  administratively down down
"""

SHOW_VLAN_BRIEF = """VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
1    default                          active    Fa0/3, Fa0/4
10   VENTAS                           active    Fa0/1
20   ADMIN                            active    Fa0/2
"""

SHOW_TRUNK = """Port        Mode         Encapsulation  Status        Native vlan
Gi0/1       on           802.1q         trunking      1

Port        Vlans allowed on trunk
Gi0/1       10,20
"""


def lab(**changes) -> Lab:
    data = copy.deepcopy(GOOD_LAB)
    data.update(changes)
    return Lab.model_validate(data)


def errors(issues):
    return [i.message for i in issues if i.level == "error"]


class ValidatorTests(unittest.TestCase):
    def test_good_lab_has_no_errors(self):
        issues = validator.validate(lab())
        self.assertEqual(errors(issues), [], issues)

    def test_detects_gateway_outside_subnet_and_duplicate_ip(self):
        data = copy.deepcopy(GOOD_LAB)
        data["addressing"][2]["gateway"] = "192.168.20.1"
        data["addressing"][3]["ipv4"] = "192.168.10.10/24"
        found = " ".join(errors(validator.validate(Lab.model_validate(data))))
        self.assertIn("no está en la subred", found)
        self.assertIn("duplicada", found)

    def test_detects_overlapping_subnets_and_network_address(self):
        data = copy.deepcopy(GOOD_LAB)
        data["addressing"][1]["ipv4"] = "192.168.10.128/25"
        data["addressing"][3] = {**data["addressing"][3], "ipv4": "192.168.20.0/24"}
        found = " ".join(errors(validator.validate(Lab.model_validate(data))))
        self.assertIn("se solapan", found)
        self.assertIn("dirección de red", found)

    def test_detects_prefix_notation_and_mismatch_in_config(self):
        data = copy.deepcopy(GOOD_LAB)
        data["solution_configs"][0]["config"] = (
            "interface Gi0/0/0.10\n ip address 192.168.10.1/24\n"
            "interface Gi0/0/0.20\n ip address 192.168.20.5 255.255.255.0"
        )
        found = " ".join(errors(validator.validate(Lab.model_validate(data))))
        self.assertIn("prefijos /n", found)
        self.assertIn("no coincide con la tabla", found)

    def test_detects_non_ascii_hostname_and_domain(self):
        data = copy.deepcopy(GOOD_LAB)
        data["solution_configs"][0]["config"] = "hostname Córdoba-R1\nip domain-name Nóvalia.local"
        found = " ".join(errors(validator.validate(Lab.model_validate(data))))
        self.assertIn("Córdoba-R1", found)
        self.assertIn("Nóvalia.local", found)

    def test_design_turns_company_into_a_dns_label(self):
        from labs import design

        def intent(company):
            return design.Intent(
                title="Prueba", scenario="Prueba", company=company,
                sites=[{"name": "Madrid", "departments": [{"name": "Ventas"}]}],
            )

        self.assertEqual(intent("Nóvalia S.L.").company, "novalia-s-l")
        self.assertEqual(intent("¡¡!!").company, "empresa")

    def test_topology_svg_is_layered_with_legend(self):
        lab = Lab.model_validate(GOOD_LAB)
        svg = "\n".join(export.topology_svg(lab))
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn(f"{len(lab.devices)} equipos", svg)
        self.assertIn("Router", svg)  # leyenda
        for device in lab.devices:  # cada equipo con su icono y su nombre
            self.assertIn(f'href="#ico-{device.role}"', svg)
            self.assertIn(f">{device.name}</text>", svg)
        self.assertNotIn("GigabitEthernet", svg)  # interfaces abreviadas como en IOS
        self.assertEqual(export._short_if("GigabitEthernet0/1"), "Gi0/1")

    def test_detects_bad_mask_wildcard_and_route(self):
        data = copy.deepcopy(GOOD_LAB)
        data["solution_configs"][0]["config"] += (
            "\nrouter ospf 1\n network 192.168.10.0 0.0.255.0 area 0"
            "\nip route 10.0.0.1 255.255.255.0 192.168.10.2"
        )
        found = " ".join(errors(validator.validate(Lab.model_validate(data))))
        self.assertIn("wildcard", found)
        self.assertIn("no es la dirección de red", found)

    def test_detects_reserved_vlan_missing_solution_and_reused_port(self):
        data = copy.deepcopy(GOOD_LAB)
        data["vlans"].append({"id": 1003, "name": "X"})
        data["solution_configs"] = data["solution_configs"][:1]
        data["links"][2]["b_if"] = "Fa0/1"
        found = " ".join(errors(validator.validate(Lab.model_validate(data))))
        self.assertIn("reservadas", found)
        self.assertIn("Falta la configuración de solución", found)
        self.assertIn("ya se usa", found)

    def test_warns_on_unknown_commands(self):
        data = copy.deepcopy(GOOD_LAB)
        data["solution_configs"][1]["config"] += "\nmagic vlan autoconfig\nip superroute 1"
        warnings = [i.message for i in validator.validate(Lab.model_validate(data)) if i.level == "warning"]
        self.assertTrue(any("magic" in w for w in warnings))
        self.assertTrue(any("superroute" in w for w in warnings))

    def test_iol_rejects_management_interface(self):
        data = copy.deepcopy(GOOD_LAB)
        data["platform"] = "iol"
        data["links"][0]["a_if"] = "Ethernet0/0"
        warnings = [i.message for i in validator.validate(Lab.model_validate(data))]
        self.assertTrue(any("gestión" in w for w in warnings))

    def test_every_task_needs_a_check(self):
        data = copy.deepcopy(GOOD_LAB)
        data["tasks"].append({"id": "T3", "title": "Prueba", "detail": "Comprueba la prueba.", "topic_id": "2.1"})
        found = " ".join(i.message for i in validator.validate(Lab.model_validate(data)))
        self.assertIn("no tiene una comprobación", found)


class GraderTests(unittest.TestCase):
    def test_auto_checks_and_ai_checks_pass_with_good_outputs(self):
        outputs = {
            "R1|show ip interface brief": SHOW_IP_INT_BRIEF,
            "SW1|show vlan brief": SHOW_VLAN_BRIEF,
            "SW1|show interfaces trunk": SHOW_TRUNK,
        }
        result = grader.grade(lab(), outputs)
        self.assertEqual(result["score"], 100, result)
        self.assertEqual(result["evaluated"], 5)

    def test_detects_missing_vlan_and_down_interface(self):
        outputs = {
            "R1|show ip interface brief": SHOW_IP_INT_BRIEF.replace(
                "GigabitEthernet0/0/0.20 192.168.20.1   YES manual up                    up",
                "GigabitEthernet0/0/0.20 192.168.20.1   YES manual administratively down down"),
            "SW1|show vlan brief": SHOW_VLAN_BRIEF.replace("20   ADMIN", "30   OTRA"),
        }
        result = grader.grade(lab(), outputs)
        failed = {r["id"] for r in result["results"] if r["status"] == "fallo"}
        self.assertIn("auto-ip-R1-GigabitEthernet0/0/0.20", failed)
        self.assertIn("auto-vlan-SW1-20", failed)
        self.assertEqual(result["evaluated"], 4)

    def test_required_commands_are_unique(self):
        commands = grader.required_commands(lab())
        keys = [c["key"] for c in commands]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 3)


class ExportTests(unittest.TestCase):
    def test_packet_tracer_kit_contains_topology_without_solution(self):
        files = export.packet_tracer_files(lab())
        self.assertIn("topologia.svg", files)
        self.assertIn("direccionamiento.csv", files)
        self.assertIn("laboratorio.md", files)
        self.assertIn("No es un archivo `.pkt`", files["README.md"])
        self.assertNotIn("## Solución", files["laboratorio.md"])

    def test_containerlab_topology(self):
        data = copy.deepcopy(GOOD_LAB)
        data["platform"] = "iol"
        data["links"] = [
            {"a": "R1", "a_if": "e0/1", "b": "SW1", "b_if": "e0/1"},
            {"a": "PC1", "a_if": "eth1", "b": "SW1", "b_if": "e0/2"},
            {"a": "PC2", "a_if": "eth1", "b": "SW1", "b_if": "e0/3"},
        ]
        data["addressing"][2]["interface"] = "eth1"
        data["addressing"][3]["interface"] = "eth1"
        files = export.containerlab_files(Lab.model_validate(data), "12345678-abcd")
        topology = files["lab.clab.yml"]
        self.assertIn("name: nodo-12345678", topology)
        self.assertIn('endpoints: ["R1:Ethernet0/1", "SW1:Ethernet0/1"]', topology)
        self.assertIn("type: L2", topology)
        self.assertIn('"ip addr add 192.168.10.10/24 dev eth1"', topology)
        self.assertIn("hostname R1", files["configs/R1.cfg"])

    def test_markdown_hides_solution_unless_requested(self):
        guide = export.markdown_guide(lab())
        self.assertNotIn("## Solución", guide)
        self.assertIn("## Solución", export.markdown_guide(lab(), include_solution=True))


class LiveTests(unittest.TestCase):
    def test_only_private_hosts_are_allowed(self):
        live.check_host_allowed("172.20.20.2")
        live.check_host_allowed("127.0.0.1")
        with self.assertRaises(live.LiveError):
            live.check_host_allowed("8.8.8.8")
        with self.assertRaises(live.LiveError):
            live.check_host_allowed("router.empresa.com")

    def test_inventory_from_containerlab_inspect(self):
        inspect = json.dumps({"nodo-12345678": [
            {"name": "clab-nodo-12345678-R1", "ipv4_address": "172.20.20.2/24"},
            {"name": "clab-nodo-12345678-SW1", "ipv4_address": "172.20.20.3/24"},
            {"name": "clab-nodo-12345678-PC1", "ipv4_address": "172.20.20.4/24"},
        ]})
        inventory = live.inventory_from_clab(inspect, lab(), "admin", "admin")
        self.assertEqual(set(inventory), {"R1", "SW1"})
        self.assertEqual(inventory["R1"]["host"], "172.20.20.2")

    def test_config_lines_drop_mode_changes(self):
        lines = live.config_lines("enable\nconf t\nhostname R1\nend\nwr")
        self.assertEqual(lines, ["hostname R1"])


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(llm, "DATABASE_PATH", Path(self.tmp.name) / "test.db")
        self.db_patch.start()
        store.init()
        import main
        self.client = TestClient(main.app)

    def tearDown(self):
        self.db_patch.stop()
        self.tmp.cleanup()

    def test_repairs_lab_after_validator_errors_and_hides_solution(self):
        broken = copy.deepcopy(GOOD_LAB)
        broken["addressing"][2]["gateway"] = "10.0.0.1"
        calls = []

        async def fake_complete(messages, schema):
            calls.append(messages)
            return broken if len(calls) == 1 else GOOD_LAB

        with patch("labs.generator.complete_json", fake_complete):
            response = self.client.post("/api/labs/generate", json={"topic_ids": ["2.1"]})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(len(calls), 2)
        self.assertIn("validador", calls[1][-1]["content"])
        self.assertEqual(body["repair_rounds"], 1)
        self.assertEqual(body["lab"]["solution_configs"], [])
        self.assertNotIn("expect", body["lab"]["checks"][0])
        self.assertEqual(body["native_job"]["status"], "pending")

        lab_id = body["id"]
        revealed = self.client.get(f"/api/labs/{lab_id}?reveal=true").json()
        self.assertEqual(len(revealed["lab"]["solution_configs"]), 2)
        r1 = revealed["lab"]["solution_configs"][0]["config"]
        self.assertNotIn("```", r1)
        self.assertTrue(r1.startswith("interface GigabitEthernet0/0/0"))

        grade = self.client.post(f"/api/labs/{lab_id}/grade", json={"outputs": {
            "SW1|show vlan brief": SHOW_VLAN_BRIEF}})
        self.assertEqual(grade.json()["score"], 100)
        progress = self.client.get("/api/labs/progress").json()
        self.assertEqual(progress["topics"]["2.1"]["completed"], 1)
        self.assertEqual(self.client.get("/api/labs").json()[0]["best_score"], 100)

    def test_rejects_topics_that_cannot_be_labbed(self):
        response = self.client.post("/api/labs/generate", json={"topic_ids": ["5.1"]})
        self.assertEqual(response.status_code, 400)

    def test_mcp_tools_are_discoverable(self):
        response = self.client.post("/api/labs/mcp", json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/list",
            "params": {},
        })
        self.assertEqual(response.status_code, 200)
        names = {tool["name"] for tool in response.json()["result"]["tools"]}
        self.assertIn("labs_generate", names)
        self.assertIn("labs_validate", names)

    def test_mcp_errors_do_not_leak_exception_text(self):
        def call(name, arguments):
            return self.client.post("/api/labs/mcp", json={
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }).json()["error"]["message"]

        self.assertEqual(call("labs_validate", {"lab_id": "no-existe"}), "Laboratorio no encontrado.")
        self.assertEqual(call("labs_validate", {}), "Argumentos no válidos.")
        self.assertEqual(call("labs_generate", {"topic_ids": 5}), "Argumentos no válidos.")

    def test_packet_tracer_lab_cannot_export_to_containerlab(self):
        lab_id = store.save_lab(lab(), [], 0, False)
        self.assertEqual(self.client.get(f"/api/labs/{lab_id}/export/containerlab").status_code, 400)
        self.assertEqual(self.client.get(f"/api/labs/{lab_id}/export/packet-tracer").status_code, 200)
        self.assertEqual(self.client.get(f"/api/labs/{lab_id}/export/markdown").status_code, 200)

    def test_packet_tracer_job_is_claimed_once_and_reports_failure(self):
        lab_id = store.save_lab(lab(), [], 0, False)
        job = store.enqueue_packet_tracer_job(lab_id)

        claimed = store.claim_packet_tracer_job()
        self.assertEqual(claimed["id"], job["id"])
        self.assertEqual(claimed["lab"]["title"], lab().title)
        self.assertIsNone(store.claim_packet_tracer_job())
        self.assertTrue(store.finish_packet_tracer_job(job["id"], "failed", "error de prueba"))
        self.assertEqual(store.get_packet_tracer_job(lab_id)["status"], "failed")
        self.assertFalse(store.finish_packet_tracer_job(job["id"], "succeeded", ""))

    def test_packet_tracer_bridge_is_loopback_only_and_verifies_saved_file(self):
        from labs import router as labs_router_module

        lab_id = store.save_lab(lab(), [], 0, False)
        with patch.object(llm, "PROJECT_ROOT", Path(self.tmp.name)):
            job = store.enqueue_packet_tracer_job(lab_id)
        self.assertEqual(store.claim_packet_tracer_job()["id"], job["id"])

        def request(host, origin=None):
            headers = [] if origin is None else [(b"origin", origin.encode("ascii"))]
            return Request({
                "type": "http",
                "method": "GET",
                "path": "/api/labs/packet-tracer/bridge",
                "headers": headers,
                "client": (host, 54321),
                "server": ("127.0.0.1", 8000),
                "scheme": "http",
                "query_string": b"",
            })

        with self.assertRaises(HTTPException):
            labs_router_module._require_local_bridge(request("8.8.8.8"))
        labs_router_module._require_local_bridge(
            request("127.0.0.1", "http://127.0.0.1:8000")
        )

        output = Path(job["output_path"])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"native pkt test")
        result = labs_router_module.PacketTracerJobResult(status="succeeded")
        response = asyncio.run(
            labs_router_module.packet_tracer_job_result(
                job["id"], result, request("127.0.0.1", "http://127.0.0.1:8000")
            )
        )
        self.assertEqual(response["status"], "succeeded")
        self.assertEqual(store.get_packet_tracer_job(lab_id)["status"], "succeeded")
        output.unlink()

    def test_deploy_requires_confirmation_and_private_hosts(self):
        lab_id = store.save_lab(lab(), [], 0, False)
        device = DeviceAccess(host="8.8.8.8").model_dump()
        response = self.client.post(f"/api/labs/{lab_id}/deploy", json={"devices": {"R1": device}})
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            f"/api/labs/{lab_id}/deploy", json={"devices": {"R1": device}, "confirm": True})
        self.assertEqual(response.status_code, 400)
        self.assertIn("privada", response.json()["detail"])

    def test_prompt_mentions_topics_and_platform(self):
        from labs.generator import build_messages
        messages = build_messages(GenerateRequest(topic_ids=["3.3"], platform="iol", troubleshooting=True))
        text = messages[1]["content"]
        self.assertIn("OSPF", text)
        self.assertIn("Ethernet0/0", text)
        self.assertIn("TROUBLESHOOTING", text)

    def test_knowledge_retrieval_returns_relevant_topic_and_citation(self):
        references = knowledge.retrieve("configurar VLAN trunk en un switch Cisco")
        self.assertTrue(references)
        self.assertTrue(any("2.1" in reference["title"] for reference in references))
        self.assertTrue(all(reference["url"].startswith("https://") for reference in references))

    def test_knowledge_retrieval_includes_defensive_incident_response_source(self):
        references = knowledge.retrieve("NIST respuesta a incidentes y recuperacion")
        self.assertTrue(any("800-61" in reference["title"] for reference in references))
        self.assertIn("nist.gov", knowledge.format_context("NIST respuesta a incidentes"))

    def test_knowledge_retrieval_does_not_inject_unrelated_sources(self):
        self.assertEqual(knowledge.retrieve("poesia astronomica"), [])

    def test_past_grades_are_included_in_future_generation_prompt(self):
        lab_id = store.save_lab(lab(), [], 0, False)
        result = grader.grade(lab(), {"SW1|show vlan brief": "VLANs missing"})
        store.save_attempt(lab_id, "pegado", result)

        with patch("labs.generator.complete_json", return_value=GOOD_LAB) as complete:
            response = self.client.post("/api/labs/generate", json={"topic_ids": ["2.1"]})

        self.assertEqual(response.status_code, 200, response.text)
        prompt = complete.call_args.args[0][1]["content"]
        self.assertIn("Adaptación basada en las correcciones anteriores", prompt)
        self.assertIn("Tema 2.1: media reciente 0%", prompt)
        self.assertIn("tareas progresivas", prompt)

    def test_open_ended_generation_prioritizes_weakest_recent_topic(self):
        strong_lab = lab()
        strong_id = store.save_lab(strong_lab, [], 0, False)
        store.save_attempt(strong_id, "pegado", {"score": 95})

        weak_data = copy.deepcopy(GOOD_LAB)
        weak_data["topic_ids"] = ["3.3"]
        for task in weak_data["tasks"]:
            task["topic_id"] = "3.3"
        weak_lab = Lab.model_validate(weak_data)
        weak_id = store.save_lab(weak_lab, [], 0, False)
        store.save_attempt(weak_id, "pegado", {"score": 25})

        with patch("labs.generator.complete_json", return_value=GOOD_LAB) as complete:
            response = self.client.post(
                "/api/labs/generate", json={"prompt": "Necesito otra práctica de redes"}
            )

        self.assertEqual(response.status_code, 200, response.text)
        prompt = complete.call_args.args[0][1]["content"]
        self.assertIn("- 3.3 OSPF", prompt)
        self.assertIn("Tema 3.3: media reciente 25%", prompt)

    def test_free_prompt_resolves_topics_platform_and_difficulty(self):
        from labs.generator import resolve_request
        resolved = resolve_request(GenerateRequest(
            prompt="Crea un laboratorio avanzado de OSPF y VLAN en Containerlab con averías",
        ))
        self.assertIn("3.3", resolved.topic_ids)
        self.assertIn("2.1", resolved.topic_ids)
        self.assertLessEqual(len(resolved.topic_ids), 2)
        self.assertEqual(resolved.platform, "iol")
        self.assertEqual(resolved.difficulty, "avanzado")
        self.assertTrue(resolved.troubleshooting)

    def test_auto_topic_inference_does_not_expand_single_request_to_four_topics(self):
        from labs.generator import resolve_request
        resolved = resolve_request(GenerateRequest(
            prompt="Crea un laboratorio básico de VLAN y trunk para una oficina en Packet Tracer",
        ))
        self.assertIn("2.1", resolved.topic_ids)
        self.assertLessEqual(len(resolved.topic_ids), 2)

    def test_normalizes_generated_structure_and_encoding(self):
        from labs.generator import _normalize_structure
        data = copy.deepcopy(GOOD_LAB)
        data["vlans"] = []
        data["title"] = "Laboratorio BÃ¡sico"
        data["tasks"][0]["id"] = ""
        data["checks"][0]["id"] = ""
        data["links"][0]["a"] = "R1:Gi0/0/0"
        normalized = _normalize_structure(Lab.model_validate(data))
        self.assertEqual(normalized.title, "Laboratorio Básico")
        self.assertEqual(normalized.tasks[0].id, "T1")
        self.assertEqual(normalized.checks[0].id, "C1")
        self.assertEqual(normalized.links[0].a, "R1")
        self.assertIn(10, {vlan.id for vlan in normalized.vlans})
        self.assertIn(20, {vlan.id for vlan in normalized.vlans})


class LLMParsingTests(unittest.TestCase):
    def test_extracts_json_from_thinking_and_fences(self):
        text = '<think>pienso</think>\n```json\n{"a": 1}\n```'
        self.assertEqual(llm.extract_json(text), {"a": 1})

    def test_inline_schema_removes_refs(self):
        flat = llm.inline_schema(Lab.model_json_schema())
        self.assertNotIn("$ref", json.dumps(flat))
        self.assertNotIn("$defs", flat)


if __name__ == "__main__":
    unittest.main()


class UserRequirementTests(unittest.TestCase):
    def test_acronyms_resolve_to_their_topics(self):
        from labs.generator import resolve_request
        cases = {
            "laboratorio de NAT y ACL": ["4.3", "4.6"],
            "quiero practicar SSH y STP": ["4.1", "2.5"],
            "lab con listas de acceso extendidas": ["4.6"],
            "configura HSRP entre dos routers": ["3.4"],
        }
        for prompt, expected in cases.items():
            with self.subTest(prompt=prompt):
                self.assertEqual(resolve_request(GenerateRequest(prompt=prompt)).topic_ids, expected)

    def test_extracts_counts_protocols_and_subnets(self):
        from labs import requirements
        wanted = requirements.extract(
            "Quiero tres routers, 2 switches, 4 PCs y un switch multicapa con OSPF usando 192.168.10.0/24"
        )
        self.assertEqual(wanted["counts"], {"l3switch": 1, "router": 3, "switch": 2, "pc": 4})
        self.assertIn("OSPF", wanted["protocols"])
        self.assertEqual(wanted["subnets"], ["192.168.10.0/24"])
        self.assertEqual(requirements.extract("un router-on-a-stick")["counts"], {})

    def test_lab_that_ignores_user_request_is_flagged(self):
        from labs import requirements
        sample = lab()
        issues = requirements.check(sample, requirements.extract("3 routers con OSPF en 172.16.0.0/16"))
        messages = " ".join(issue.message for issue in issues)
        self.assertIn("3 equipos de tipo router", messages)
        self.assertIn("OSPF", messages)
        self.assertIn("172.16.0.0/16", messages)
        self.assertEqual(requirements.check(sample, requirements.extract("1 router y 1 switch")), [])

    def test_user_request_goes_first_in_prompt_with_priority(self):
        from labs.generator import build_messages
        messages = build_messages(GenerateRequest(prompt="8 routers con OSPF"))
        self.assertIn("la PETICIÓN DEL USUARIO manda", messages[0]["content"])
        self.assertTrue(messages[1]["content"].startswith("PETICIÓN DEL USUARIO"))
        self.assertIn("Exactamente 8 routers.", messages[1]["content"])


class PktTests(unittest.TestCase):
    def setUp(self):
        from labs import pktbuilder
        self.template = pktbuilder.default_template()
        if not self.template.is_file():
            self.skipTest("No hay un .pkt de plantilla guardado por Packet Tracer en este equipo.")

    def test_twofish_official_vector_and_roundtrip(self):
        from labs import pktcodec
        self.assertEqual(
            pktcodec.Twofish128(bytes(16)).encrypt_block(bytes(16)).hex().upper(),
            "9F589F5CF6122C32B6BFEC2F2AE8C35A",
        )
        xml = pktcodec.decode(self.template.read_bytes())
        self.assertTrue(xml.startswith(b"<PACKETTRACER5>"))
        self.assertEqual(pktcodec.decode(pktcodec.encode(xml)), xml)

    def _lab(self, router_model):
        data = copy.deepcopy(GOOD_LAB)
        data["devices"] = [
            {"name": "R1", "role": "router", "model": router_model},
            {"name": "PC1", "role": "pc", "model": "PC"},
        ]
        data["links"] = [{"a": "R1", "a_if": "Gi0/0", "b": "PC1", "b_if": "FastEthernet0"}]
        data["addressing"] = [{"device": "PC1", "interface": "FastEthernet0",
                               "ipv4": "192.168.1.10/24", "gateway": "192.168.1.1"}]
        data["initial_configs"] = [{"device": "R1", "config": "hostname R1"}]
        return Lab.model_validate(data)

    def test_builds_devices_links_and_host_address(self):
        import xml.etree.ElementTree as ET
        from labs import pktbuilder, pktcodec
        root = ET.fromstring(pktcodec.decode(pktbuilder.build_pkt(self._lab("2911"), self.template)))
        names = [d.findtext("ENGINE/NAME") for d in root.find("NETWORK/DEVICES")]
        self.assertIn("R1", names)
        self.assertIn("PC1", names)
        cable = root.find("NETWORK/LINKS/LINK/CABLE")
        self.assertEqual([p.text for p in cable.findall("PORT")], ["GigabitEthernet0/0", "FastEthernet0"])
        pc = next(d for d in root.find("NETWORK/DEVICES") if d.findtext("ENGINE/NAME") == "PC1")
        self.assertEqual(pc.findtext("ENGINE/GATEWAY"), "192.168.1.1")
        self.assertIn("192.168.1.10", ET.tostring(pc, encoding="unicode"))

    def test_router_model_is_never_silently_swapped(self):
        from labs import pktbuilder
        with self.assertRaises(pktbuilder.PktError):
            pktbuilder.build_pkt(self._lab("ModeloInexistente"), self.template)
