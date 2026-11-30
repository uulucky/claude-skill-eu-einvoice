"""Regression checks against the real, pinned OpenPeppol UBL validator.

Run with: python -m unittest discover -s tests
The first run downloads the checksum-verified rules and SchXslt compiler.
"""

import json
import unittest
from importlib.resources import files

from lxml import etree

from eu_einvoice import artifacts, ubl
from eu_einvoice.model import prepare
from eu_einvoice.profiles import PROFILES
from eu_einvoice.validate import validate

CAC = "{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}"
CBC = "{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}"


class PeppolHotfixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        artifacts.fetch("peppol-ubl", log=lambda _: None)
        example = files("eu_einvoice").joinpath("examples", "peppol-reverse-charge.json")
        invoice, issues = prepare(json.loads(example.read_text(encoding="utf-8")), "peppol")
        if issues.errors:
            raise AssertionError(issues.errors)
        cls.invoice_xml = ubl.generate(invoice, PROFILES["peppol"])

    def validate_peppol(self, xml):
        result = validate(etree.tostring(xml), profile="peppol", layers=["peppol-ubl"], fetch=False)
        self.assertTrue(result["complete"], result["layers_skipped"])
        self.assertIn("peppol-ubl@3.0.22", result["layers_run"])
        return result

    def assert_rule(self, result, rule, should_fail):
        errors = [item for item in result["errors"] if item["rule"] == rule]
        warnings = [item for item in result["warnings"] if item["rule"] == rule]
        self.assertEqual(bool(errors), should_fail, result)
        self.assertFalse(warnings, result)
        self.assertTrue(all(item["flag"] == "fatal" for item in errors), result)

    def test_p0112_country_pairs(self):
        cases = (
            ("384", "SK", "SK", False),
            ("384", "DE", "DE", False),
            ("384", "SK", "DE", True),
            ("384", "DE", "SK", True),
            ("326", "DE", "DE", False),
            ("326", "SK", "SK", True),
            ("389", "DE", "DE", False),
            ("389", "SK", "SK", True),
            ("380", "SK", "DE", False),
        )
        for code, seller, buyer, should_fail in cases:
            with self.subTest(code=code, seller=seller, buyer=buyer):
                xml = etree.fromstring(self.invoice_xml)
                xml.find(CBC + "InvoiceTypeCode").text = code
                for role, country in (("Supplier", seller), ("Customer", buyer)):
                    party = xml.find(f"{CAC}Accounting{role}Party/{CAC}Party")
                    party.find(f"{CAC}PostalAddress/{CAC}Country/{CBC}IdentificationCode").text = country
                    party.find(f"{CAC}PartyTaxScheme/{CBC}CompanyID").text = country + "1234567890"
                self.assert_rule(self.validate_peppol(xml), "PEPPOL-EN16931-P0112", should_fail)

    def test_danish_identifier_failures_are_fatal(self):
        cases = (
            ("0096", "1234567890", "R052", False),
            ("0096", "123456789X", "R052", True),
            ("0198", "DK12345678", "R053", False),
            ("0198", "DK1234567X", "R053", True),
        )
        for scheme, identifier, rule, should_fail in cases:
            with self.subTest(scheme=scheme, identifier=identifier):
                xml = etree.fromstring(self.invoice_xml)
                endpoint = xml.find(f"{CAC}AccountingSupplierParty/{CAC}Party/{CBC}EndpointID")
                endpoint.set("schemeID", scheme)
                endpoint.text = identifier
                self.assert_rule(self.validate_peppol(xml), f"PEPPOL-COMMON-{rule}", should_fail)


if __name__ == "__main__":
    unittest.main()
