"""Diseño por intención (infraestructuras grandes) y autoentrenamiento por experiencia."""

import asyncio
import ipaddress
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient

from labs import design, layout, llm, selftrain, store, validator
from labs.llm import LLMError
from test_labs import GOOD_LAB

CAMPUS = {
    "title": "Campus de Logística Levante",
    "scenario": "Nueva nave con oficinas: hay que desplegar la red completa.",
    "sites": [
        {"name": "Valencia", "departments": [
            {"name": "Ventas", "users": 60}, {"name": "Almacen", "users": 120},
            {"name": "Invitados", "users": 40, "isolated": True}], "servers": 2},
        {"name": "Alicante", "departments": [{"name": "Ventas", "users": 25}, {"name": "IT", "users": 8}]},
        {"name": "Murcia", "departments": [{"name": "Comercial", "users": 30}]},
    ],
    "core": "l3switch", "redundancy": True, "routing": "ospf", "internet": True,
    "port_security": True, "pcs_per_department": 2,
}


def _errors(lab):
    return [i for i in validator.validate(lab) if i.level == "error"]


class DesignTests(unittest.TestCase):
    def test_large_campus_is_valid_and_complete(self):
        lab = design.expand(design.Intent.model_validate(CAMPUS))
        self.assertEqual(_errors(lab), [])
        self.assertEqual([i for i in validator.validate(lab) if i.level == "warning"], [])
        roles = {d.role for d in lab.devices}
        self.assertTrue({"router", "l3switch", "switch", "pc", "server"} <= roles)
        self.assertGreater(len(lab.devices), 30)
        configs = {c.device: c.config for c in lab.solution_configs}
        self.assertIn("standby", configs["CORE1-VAL"])
        self.assertIn("channel-group 1 mode active", configs["CORE2-VAL"])
        self.assertIn("ip nat inside source list 1", configs["R-EDGE"])
        self.assertIn("ip access-group AISLAR-INVITADOS in", configs["CORE1-VAL"])
        self.assertIn("default-information originate", configs["R-EDGE"])
        # Cada tarea tiene al menos una comprobación con resultado esperado.
        checked = {c.task_id for c in lab.checks if c.expect}
        self.assertEqual(checked, {t.id for t in lab.tasks})

    def test_vlsm_has_no_overlaps_and_hosts_fit(self):
        lab = design.expand(design.Intent.model_validate(CAMPUS))
        nets = {}
        for entry in lab.addressing:
            iface = ipaddress.ip_interface(entry.ipv4)
            self.assertNotIn(iface.ip, (iface.network.network_address, iface.network.broadcast_address)
                             if iface.network.prefixlen < 31 else ())
            nets.setdefault(iface.network, []).append(entry)
        networks = sorted(nets, key=lambda n: (int(n.network_address), n.prefixlen))
        for i, a in enumerate(networks):
            for b in networks[i + 1:]:
                self.assertFalse(a.overlaps(b), f"{a} solapa con {b}")
        # Ventas de Valencia: 60 usuarios + reservas cabe en su subred.
        ventas = next(e for e in lab.addressing if e.device == "CORE1-VAL" and e.interface == "Vlan10")
        self.assertGreaterEqual(ipaddress.ip_interface(ventas.ipv4).network.num_addresses - 2, 60)

    def test_every_variant_builds_without_errors(self):
        for core in ("l3switch", "router_on_a_stick"):
            for routing in ("ospf", "static"):
                for internet in (True, False):
                    for sites in (1, 3):
                        data = dict(CAMPUS, core=core, routing=routing, internet=internet,
                                    redundancy=core == "l3switch", sites=CAMPUS["sites"][:sites])
                        with self.subTest(core=core, routing=routing, internet=internet, sites=sites):
                            lab = design.expand(design.Intent.model_validate(data))
                            self.assertEqual(_errors(lab), [])

    def test_troubleshooting_injects_faults_into_initial_configs(self):
        lab = design.expand(design.Intent.model_validate(CAMPUS), troubleshooting=True, faults=4, seed=3)
        self.assertGreaterEqual(len(lab.faults), 3)
        initial = {c.device: c.config for c in lab.initial_configs}
        solution = {c.device: c.config for c in lab.solution_configs}
        changed = [d for d in solution if initial[d] != solution[d]]
        self.assertGreaterEqual(len(changed), 2)
        self.assertEqual(_errors(lab), [])

    def test_router_on_a_stick_with_redundancy_is_rejected(self):
        with self.assertRaises(design.DesignError):
            design.expand(design.Intent.model_validate(dict(CAMPUS, core="router_on_a_stick", redundancy=True)))

    def test_small_block_is_reported(self):
        with self.assertRaises(design.DesignError):
            design.expand(design.Intent.model_validate(dict(CAMPUS, base_network="192.168.1.0/26")))

    def test_heuristic_reads_sites_users_and_services(self):
        intent = design.heuristic_intent("Empresa con 3 sedes, 300 empleados, HSRP, invitados en 172.16.0.0/16")
        self.assertEqual(len(intent.sites), 3)
        self.assertTrue(intent.redundancy)
        self.assertEqual(intent.base_network, "172.16.0.0/16")
        self.assertTrue(any(d.isolated for d in intent.sites[0].departments))
        self.assertGreater(len(intent.sites[0].departments), 1)
        self.assertEqual(_errors(design.expand(intent)), [])

    def test_wants_large(self):
        self.assertTrue(design.wants_large("Red para 4 sedes con OSPF"))
        self.assertTrue(design.wants_large("oficina de 200 usuarios"))
        self.assertFalse(design.wants_large("Laboratorio básico de VLAN con dos PCs"))

    def test_layout_places_every_device_in_layers(self):
        lab = design.expand(design.Intent.model_validate(CAMPUS))
        pos = layout.positions(lab)
        self.assertEqual(set(pos), {d.name for d in lab.devices})
        self.assertEqual(len(set(pos.values())), len(pos), "dos equipos en el mismo sitio")
        self.assertLess(pos["ISP"][1], pos["R-VAL"][1])
        self.assertLess(pos["R-VAL"][1], pos["CORE1-VAL"][1])
        self.assertLess(pos["CORE1-VAL"][1], pos["SW1-VAL"][1])
        self.assertLess(pos["SW1-VAL"][1], pos["PC-VAL-10-1"][1])


class _ApiCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(llm, "DATABASE_PATH", Path(self.tmp.name) / "test.db")
        self.db_patch.start()
        store.init()
        selftrain.init()
        import main
        self.client = TestClient(main.app)

    def tearDown(self):
        self.db_patch.stop()
        self.tmp.cleanup()


class DesignApiTests(_ApiCase):
    def test_large_request_uses_intent_and_is_remembered(self):
        calls = []

        async def fake_complete(messages, schema):
            calls.append(messages)
            return CAMPUS

        with patch("labs.generator.complete_json", fake_complete):
            response = self.client.post("/api/labs/generate", json={
                "prompt": "Campus con 3 sedes y 300 usuarios con HSRP y OSPF", "platform": "packet_tracer"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertGreater(len(body["lab"]["devices"]), 30)
        self.assertIn("INTENCIÓN", calls[0][0]["content"])
        self.assertIn("standby", self.client.get(f"/api/labs/{body['id']}?reveal=true").text)
        stats = self.client.get("/api/labs/selftrain").json()
        self.assertEqual(stats["examples"]["intent"]["count"], 1)

        # La siguiente petición grande recibe ese diseño como ejemplo.
        with patch("labs.generator.complete_json", fake_complete):
            self.client.post("/api/labs/generate", json={"prompt": "Otra empresa con 2 sedes y 150 usuarios con HSRP"})
        self.assertIn("Ejemplos de intenciones de diseño", calls[-1][1]["content"])

    def test_large_request_without_local_ai_still_builds(self):
        async def offline(messages, schema):
            raise LLMError("No se puede conectar con el modelo local.")

        with patch("labs.generator.complete_json", offline):
            response = self.client.post("/api/labs/generate", json={"prompt": "Empresa con 4 sedes y 400 empleados"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertGreater(len(body["lab"]["devices"]), 20)
        self.assertTrue(any("sin IA" in i["message"] for i in body["issues"]))
        # Lo diseñado sin IA no se usa como ejemplo para enseñar al modelo.
        self.assertNotIn("intent", self.client.get("/api/labs/selftrain").json()["examples"])

    def test_bad_intent_is_repaired_with_designer_errors(self):
        calls = []
        bad = dict(CAMPUS, core="router_on_a_stick", redundancy=True)

        async def fake_complete(messages, schema):
            calls.append(messages)
            return bad if len(calls) == 1 else CAMPUS

        with patch("labs.generator.complete_json", fake_complete):
            response = self.client.post("/api/labs/generate", json={"prompt": "Campus de 3 sedes", "scale": "large"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(calls), 2)
        self.assertIn("[diseño]", calls[1][-1]["content"])
        stats = self.client.get("/api/labs/selftrain").json()
        self.assertTrue(stats["top_mistakes"])


class SelfTrainTests(_ApiCase):
    def test_mistakes_are_remembered_and_shown_next_time(self):
        broken = json.loads(json.dumps(GOOD_LAB))
        broken["addressing"][2]["gateway"] = "10.0.0.1"
        calls = []

        async def fake_complete(messages, schema):
            calls.append(messages)
            return broken if len(calls) == 1 else GOOD_LAB

        with patch("labs.generator.complete_json", fake_complete):
            self.client.post("/api/labs/generate", json={"topic_ids": ["2.1"], "scale": "small"})
            self.client.post("/api/labs/generate", json={"topic_ids": ["2.1"], "scale": "small"})
        last_prompt = calls[-1][1]["content"]
        self.assertIn("Errores que has cometido antes", last_prompt)
        self.assertIn("puerta de enlace", last_prompt)
        self.assertIn("Ejemplos de laboratorios", last_prompt)

    def test_normalised_mistake_ignores_concrete_values(self):
        a = selftrain.normalise_mistake("[direccionamiento PC1 FastEthernet0] La puerta de enlace 10.0.0.1 no está en la subred 192.168.10.0/24.")
        b = selftrain.normalise_mistake("[direccionamiento PC7 FastEthernet0] La puerta de enlace 172.16.0.1 no está en la subred 10.1.1.0/24.")
        self.assertEqual(a, b)
        self.assertIn("SSH", selftrain.normalise_mistake("Falta SSH en R1"))

    def test_grades_reward_examples_and_dataset_exports(self):
        with patch("labs.generator.complete_json", return_value=GOOD_LAB):
            lab_id = self.client.post("/api/labs/generate", json={"topic_ids": ["2.1"], "scale": "small"}).json()["id"]
        before = self.client.get("/api/labs/selftrain").json()["examples"]["lab"]["avg_quality"]
        from test_labs import SHOW_VLAN_BRIEF
        self.client.post(f"/api/labs/{lab_id}/grade", json={"outputs": {"SW1|show vlan brief": SHOW_VLAN_BRIEF}})
        after = self.client.get("/api/labs/selftrain").json()["examples"]["lab"]["avg_quality"]
        self.assertGreater(after, before)
        dataset = self.client.get("/api/labs/selftrain/dataset").text.strip().splitlines()
        self.assertEqual(len(dataset), 1)
        row = json.loads(dataset[0])
        self.assertEqual([m["role"] for m in row["messages"]], ["system", "user", "assistant"])

    def test_training_loop_generates_and_stores_examples(self):
        with patch("labs.generator.complete_json", return_value=GOOD_LAB):
            asyncio.run(selftrain._run(3, include_large=False))
        stats = selftrain.stats()
        self.assertEqual(stats["training"]["done"], 3)
        # El falso modelo siempre devuelve un lab de VLAN: el validador rechaza los temas que no encajan.
        self.assertGreaterEqual(stats["training"]["accepted"], 1)
        self.assertEqual(stats["examples"]["lab"]["count"], stats["training"]["accepted"])

    def test_training_loop_stops_when_model_is_off(self):
        async def offline(messages, schema):
            raise LLMError("No se puede conectar con el modelo local. ¿Está LM Studio u Ollama arrancado?")

        with patch("labs.generator.complete_json", offline):
            asyncio.run(selftrain._run(5, include_large=True))
        state = selftrain.stats()["training"]
        self.assertEqual(state["done"], 1)
        self.assertIn("conectar", state["error"])


class TemplateJobTests(_ApiCase):
    def test_template_job_is_separate_from_student_labs(self):
        from labs import router as labs_router
        with patch("labs.pktbuilder.template_path", return_value=Path(self.tmp.name) / "plantilla.pkt"):
            job = labs_router.ensure_template_job()
            self.assertIsNotNone(job)
            self.assertEqual(labs_router.ensure_template_job()["id"], job["id"])  # no se duplica
        self.assertEqual(self.client.get("/api/labs").json(), [])
        claimed = store.claim_packet_tracer_job()
        self.assertEqual(claimed["id"], job["id"])
        self.assertEqual(len(claimed["lab"]["devices"]), 6)
        self.assertEqual(set(claimed["positions"]), {d["name"] for d in claimed["lab"]["devices"]})
        self.assertTrue(store.finish_packet_tracer_job(job["id"], "failed", "prueba"))
        self.assertEqual(store.get_packet_tracer_job_by_id(job["id"])["status"], "failed")

    def test_lab_job_carries_layered_positions(self):
        lab = design.expand(design.Intent.model_validate(CAMPUS))
        lab_id = store.save_lab(lab, [], 0, False)
        store.enqueue_packet_tracer_job(lab_id)
        claimed = store.claim_packet_tracer_job()
        self.assertEqual(len(claimed["positions"]), len(lab.devices))


class PacketTracerLiveTests(_ApiCase):
    def _request(self):
        from starlette.requests import Request
        return Request({"type": "http", "method": "POST", "path": "/", "headers": [],
                        "client": ("127.0.0.1", 5555), "server": ("127.0.0.1", 8000), "scheme": "http", "query_string": b""})

    def test_live_check_runs_show_in_packet_tracer_and_grades(self):
        from labs import router as labs_router
        from labs.models import Lab
        from test_labs import SHOW_VLAN_BRIEF
        lab_id = store.save_lab(Lab.model_validate(GOOD_LAB), [], 0, False)

        # Sin el módulo conectado, explica qué hacer.
        offline = self.client.post(f"/api/labs/{lab_id}/grade/packet-tracer", json={})
        self.assertEqual(offline.status_code, 409)
        self.assertIn("Packet Tracer", offline.json()["detail"])

        store.claim_packet_tracer_check()  # el módulo hace su sondeo: queda conectado
        job = self.client.post(f"/api/labs/{lab_id}/grade/packet-tracer", json={}).json()
        claimed = store.claim_packet_tracer_check()
        self.assertEqual(claimed["id"], job["id"])
        self.assertTrue(all(c["device"] != "PC1" for c in claimed["commands"]))  # solo equipos IOS
        key = next(c["key"] for c in claimed["commands"] if c["device"] == "SW1")

        body = labs_router.PacketTracerCheckResult(outputs={key: SHOW_VLAN_BRIEF}, errors={})
        summary = asyncio.run(labs_router.packet_tracer_check_result(job["id"], body, self._request()))
        self.assertGreaterEqual(summary["evaluated"], 1)

        state = self.client.get(f"/api/labs/{lab_id}/grade/packet-tracer/{job['id']}").json()
        self.assertEqual(state["status"], "done")
        self.assertEqual(state["result"]["score"], 100)
        self.assertEqual(self.client.get("/api/labs").json()[0]["best_score"], 100)

    def test_automatic_checks_only_count_when_complete(self):
        from labs import router as labs_router
        from labs.models import Lab
        lab_id = store.save_lab(Lab.model_validate(GOOD_LAB), [], 0, False)
        store.claim_packet_tracer_check()
        job = self.client.post(f"/api/labs/{lab_id}/grade/packet-tracer", json={"auto": True}).json()
        claimed = store.claim_packet_tracer_check()
        key = claimed["commands"][0]["key"]
        body = labs_router.PacketTracerCheckResult(outputs={key: "VLAN Name Status Ports\n1 default active"}, errors={})
        asyncio.run(labs_router.packet_tracer_check_result(job["id"], body, self._request()))
        self.assertIsNone(self.client.get("/api/labs").json()[0]["best_score"])


if __name__ == "__main__":
    unittest.main()
