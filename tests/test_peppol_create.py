"""Check Slovak type-384 invoices through normal JSON and CLI paths."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from eu_einvoice import artifacts
from eu_einvoice.model import prepare
from eu_einvoice.validate import validate

FIXTURE = Path(__file__).parent / "fixtures" / "peppol-slovak-corrected.json"


class PeppolCreateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for rules in ("en16931-ubl", "peppol-ubl"):
            artifacts.fetch(rules, log=lambda _: None)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "eu_einvoice.cli", *map(str, args)],
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_check_and_create_slovak_correction(self):
        checked = self.cli("check", FIXTURE)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        with TemporaryDirectory() as directory:
            xml = Path(directory) / "corrected.xml"
            created = self.cli("create", FIXTURE, "-o", xml)
            self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
            self.assertTrue(xml.is_file())
            result = validate(xml, profile="peppol", fetch=False)
            self.assertTrue(result["complete"], result)
            self.assertTrue(result["valid"], result)
            self.assertEqual(result["layers_run"], ["xsd", "en16931-ubl@1.3.17", "peppol-ubl@3.0.22"])
            self.assertIn(b"<cbc:InvoiceTypeCode>384</cbc:InvoiceTypeCode>", xml.read_bytes())

    def test_mixed_country_rejected_by_normal_cli(self):
        raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
        raw["buyer"]["vat_id"] = "DE811569869"
        raw["buyer"]["address"]["country"] = "DE"
        with TemporaryDirectory() as directory:
            path = Path(directory)
            invoice, xml = path / "mixed.json", path / "mixed.xml"
            invoice.write_text(json.dumps(raw), encoding="utf-8")
            for command in (("check", invoice), ("create", invoice, "-o", xml)):
                result = self.cli(*command)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("PEPPOL-EN16931-P0112", result.stdout)
            self.assertFalse(xml.exists())

    def test_preflight_uses_peppol_country_precedence(self):
        cases = (
            ("SK", "DE", "SK2021234567", None, "SK2021234568", False),
            ("SK", "SK", "DE811569869", "SK2021234567", "SK2021234568", True),
            ("AT", "SK", None, "SK2021234567", "SK2021234568", False),
            ("SK", "SK", None, None, None, False),
            ("SK", "SK", "SK2021234567", None, "DE811569869", True),
            ("DE", "DE", "ATU12345678", None, "ATU12345678", False),
        )
        for seller, buyer, svat, rvat, bvat, blocked in cases:
            with self.subTest(seller=seller, buyer=buyer, svat=svat, rvat=rvat, bvat=bvat):
                raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
                raw["seller"]["address"]["country"] = seller
                raw["buyer"]["address"]["country"] = buyer
                raw["seller"]["vat_id"] = svat
                raw["buyer"]["vat_id"] = bvat
                raw["seller"]["legal_id"] = {"id": "12345678"}
                if rvat:
                    raw["tax_representative"] = {"vat_id": rvat}
                _, issues = prepare(raw, "peppol")
                self.assertEqual(
                    any("PEPPOL-EN16931-P0112" in issue["msg"] for issue in issues.errors),
                    blocked,
                    issues,
                )


if __name__ == "__main__":
    unittest.main()
