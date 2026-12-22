"""Tests del auditor de configuraciones IOS (labs/config_audit.py) y de la herramienta validar_config."""

import asyncio
import json
import unittest

from assistant import tools
from labs.config_audit import audit_config
from labs.validator import _mask_ok, _wildcard_ok


def reasons(result: dict, kind: str = "errores") -> str:
    return " | ".join(item["motivo"] for item in result[kind])


class MaskWildcardTests(unittest.TestCase):
    def test_masks_and_wildcards_are_not_interchangeable(self):
        self.assertTrue(_mask_ok("255.255.255.0"))
        self.assertTrue(_mask_ok("255.255.255.255"))
        self.assertFalse(_mask_ok("0.0.0.255"))  # wildcard, no máscara
        self.assertFalse(_mask_ok("255.0.255.0"))
        self.assertTrue(_wildcard_ok("0.0.15.255"))
        self.assertFalse(_wildcard_ok("255.0.0.0"))  # máscara, no wildcard
        self.assertFalse(_wildcard_ok("0.255.0.255"))


class ConfigAuditTests(unittest.TestCase):
    def test_ospf_mask_instead_of_wildcard(self):
        result = audit_config("router ospf 1\n network 10.0.0.0 255.0.0.0 area 0")
        self.assertIn("0.255.255.255", reasons(result))

    def test_acl_order_shadowing(self):
        result = audit_config(
            "access-list 10 permit any\naccess-list 10 deny host 192.168.1.50\n"
            "interface g0/1\n ip access-group 10 out"
        )
        self.assertIn("nunca se aplicará", reasons(result))
        self.assertEqual(result["errores"][0]["linea"], 2)

    def test_named_extended_acl_any_any_first(self):
        result = audit_config(
            "ip access-list extended FILTRO\n permit ip any any\n deny tcp any host 10.0.0.1 eq 23"
        )
        self.assertIn("nunca se aplicará", reasons(result))

    def test_specific_rule_first_is_fine(self):
        result = audit_config("access-list 10 deny host 192.168.1.50\naccess-list 10 permit any")
        self.assertEqual(result["errores"], [])

    def test_only_deny_blocks_everything(self):
        result = audit_config("access-list 20 deny 10.0.0.0 0.255.255.255")
        self.assertIn("bloquea TODO", reasons(result))

    def test_nat_without_inside(self):
        result = audit_config(
            "ip nat inside source list 1 interface g0/1 overload\n"
            "access-list 1 permit 192.168.10.0 0.0.0.255\n"
            "interface g0/0\n ip address 192.168.10.1 255.255.255.0\n"
            "interface g0/1\n ip address 203.0.113.2 255.255.255.252\n ip nat outside"
        )
        self.assertIn("ip nat inside", reasons(result))
        self.assertIn("g0/0", reasons(result))

    def test_ssh_without_domain_and_users(self):
        result = audit_config(
            "hostname R1\ncrypto key generate rsa modulus 512\nline vty 0 4\n transport input ssh\n login local"
        )
        text = reasons(result)
        self.assertIn("ip domain-name", text)
        self.assertIn("768", text)
        self.assertIn("username", text)

    def test_unindented_config_and_overlap(self):
        # Pegada tal cual se escribe en modo configuración, sin sangría.
        result = audit_config(
            "interface g0/0\nip address 10.0.0.1 255.255.255.0\nno shutdown\n"
            "interface g0/1\nip address 10.0.0.5 255.255.255.252"
        )
        self.assertIn("se solapa", reasons(result))

    def test_network_address_on_interface(self):
        result = audit_config("interface g0/0\n ip address 192.168.1.0 255.255.255.0")
        self.assertIn("dirección de red", reasons(result))

    def test_hardening_tips(self):
        result = audit_config(
            "enable password cisco\ninterface g0/1\n switchport mode trunk\n"
            "line vty 0 4\n transport input telnet\n password cisco\n login"
        )
        tips = reasons(result, "consejos")
        self.assertIn("enable secret", tips)
        self.assertIn("VLAN hopping", tips)
        self.assertIn("Telnet", tips)

    def test_clean_config_has_no_errors(self):
        result = audit_config(
            "hostname R1\nip domain-name lab.local\nusername admin secret X\n"
            "crypto key generate rsa modulus 2048\nip ssh version 2\n"
            "access-list 5 permit 192.168.1.0 0.0.0.255\n"
            "line vty 0 4\n transport input ssh\n login local\n access-class 5 in"
        )
        self.assertEqual(result["errores"], [])
        self.assertEqual(result["avisos"], [])

    def test_prompts_and_markdown_are_ignored(self):
        result = audit_config("```\nR1(config)#interface g0/0\nR1(config-if)#ip address 10.0.0.1 255.255.255.0\n```")
        self.assertEqual(result["lineas_analizadas"], 2)
        self.assertEqual(result["errores"], [])


class ValidarConfigToolTests(unittest.TestCase):
    def _run(self, arguments: str, message: str = "") -> dict:
        context = tools.ToolContext(db_factory=None, embedder=None, user_message=message)
        return json.loads(asyncio.run(tools.run("validar_config", arguments, context)))

    def test_tool_is_registered(self):
        names = {tool["function"]["name"] for tool in tools.definitions(False)}
        self.assertIn("validar_config", names)

    def test_uses_user_message_when_model_omits_config(self):
        message = "¿Qué falla?\n```\nrouter ospf 1\n network 10.0.0.0 255.0.0.0 area 0\n```"
        result = self._run("{}", message)
        self.assertIn("wildcard", reasons(result))

    def test_prefers_full_original_over_truncated_copy(self):
        message = "```\naccess-list 10 permit any\naccess-list 10 deny host 10.0.0.5\n```"
        result = self._run(json.dumps({"config": "access-list 10 permit any"}), message)
        self.assertIn("nunca se aplicará", reasons(result))


if __name__ == "__main__":
    unittest.main()
