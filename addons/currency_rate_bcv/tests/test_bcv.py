import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from lxml import html as lxml_html
from odoo import fields
from odoo.addons.currency_rate_bcv.lib.bcv import (
    BCVError,
    _parse_date,
    _parse_decimal,
    _parse_rate_value,
    fetch_bcv_rates,
)
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

_UNSET = object()

_PAGE_BOTH = """
<html><body>
<div id="dolar"><strong class="strong-tb">917,77510000</strong></div>
<div id="euro"><strong class="strong-tb">1.007,39583851</strong></div>
<span class="date-display-single" content="2026-11-19T00:00:00-04:00">Jueves</span>
</body></html>
"""

_PAGE_NO_EURO = """
<html><body>
<div id="dolar"><strong class="strong-tb">917,77510000</strong></div>
<span class="date-display-single" content="2026-11-19T00:00:00-04:00">Jueves</span>
</body></html>
"""


class _FakeResponse:
    """Stand-in for the object returned by ``urllib.request.urlopen``."""

    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@tagged("post_install", "-at_install")
class TestBCVParsing(TransactionCase):
    def test_parse_decimal_formats(self):
        cases = [
            ("884,7496", Decimal("884.7496")),
            ("1.234,56", Decimal("1234.56")),
            ("884.7496", Decimal("884.7496")),
            ("1,234.56", Decimal("1234.56")),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(_parse_decimal(raw), expected)

    def test_parse_decimal_invalid_values(self):
        for raw in ("", "   ", "abc", "12a", "1e3", "0", "0,00", "-1"):
            with self.subTest(raw=raw), self.assertRaises(BCVError):
                _parse_decimal(raw)

    def test_parse_date_returns_iso_date(self):
        tree = lxml_html.fromstring(
            "<html><body><span class='date-display-single' "
            "content='2024-05-03T00:00:00-04:00'>03/05/2024</span></body></html>"
        )
        self.assertEqual(_parse_date(tree), date(2024, 5, 3))

    def test_parse_rate_value_extracts_euro(self):
        tree = lxml_html.fromstring(
            "<html><body><div id='euro'>"
            "<strong class='strong-tb'> 1.007,39583851 </strong></div></body></html>"
        )
        self.assertEqual(_parse_rate_value(tree, "euro", "euro"), Decimal("1007.39583851"))

    def test_parse_rate_value_missing_value_raises(self):
        tree = lxml_html.fromstring("<html><body><div id='euro'></div></body></html>")
        with self.assertRaises(BCVError):
            _parse_rate_value(tree, "euro", "euro")

    def _fetch(self, html):
        with patch("urllib.request.urlopen", return_value=_FakeResponse(html.encode())):
            return fetch_bcv_rates()

    def test_fetch_returns_usd_and_eur(self):
        data = self._fetch(_PAGE_BOTH)
        self.assertEqual(data["usd"], Decimal("917.7751"))
        self.assertEqual(data["eur"], Decimal("1007.39583851"))
        self.assertEqual(data["date"], date(2026, 11, 19))

    def test_fetch_without_euro_returns_none(self):
        data = self._fetch(_PAGE_NO_EURO)
        self.assertEqual(data["usd"], Decimal("917.7751"))
        self.assertIsNone(data["eur"])


@tagged("post_install", "-at_install")
class TestBCVCurrencyRate(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        usd = cls.env["res.currency"].search([("name", "=", "USD")], limit=1)
        if not usd:
            raise unittest.SkipTest("La moneda USD no está disponible.")
        cls.vef = (
            cls.env["res.currency"]
            .with_context(active_test=False)
            .search([("name", "=", "VEF")], limit=1)
        )
        if not cls.vef:
            raise unittest.SkipTest("La moneda VEF no está disponible.")
        cls.eur = (
            cls.env["res.currency"]
            .with_context(active_test=False)
            .search([("name", "=", "EUR")], limit=1)
        )
        if not cls.eur:
            raise unittest.SkipTest("La moneda EUR no está disponible.")
        if cls.company.currency_id != usd:
            cls.company.currency_id = usd
        for currency in cls.vef | cls.eur:
            if not currency.active:
                currency.active = True
        cls.rate_model = cls.env["res.currency.rate"]
        cls.test_date = date(2000, 1, 1)

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.rate_model = self.env["res.currency.rate"]
        for currency in self.vef | self.eur:
            self.rate_model.search(
                [("name", "=", self.test_date), ("currency_id", "=", currency.id)]
            ).unlink()

    def _mock_fetch(self, usd, eur=_UNSET, rate_date=_UNSET):
        if eur is _UNSET:
            eur = Decimal("1000.0")
        if rate_date is _UNSET:
            rate_date = self.test_date
        return patch(
            "odoo.addons.currency_rate_bcv.models.res_currency_rate.fetch_bcv_rates",
            return_value={
                "usd": usd,
                "eur": eur,
                "date": rate_date,
                "url": "https://www.bcv.org.ve/",
            },
        )

    def _rate_domain(self, currency=None):
        currency = currency or self.vef
        return [
            ("name", "=", self.test_date),
            ("currency_id", "=", currency.id),
            ("company_id", "=", self.company.root_id.id),
        ]

    def _unlink_rates(self, rate_date):
        for currency in self.vef | self.eur:
            self.rate_model.search(
                [("name", "=", rate_date), ("currency_id", "=", currency.id)]
            ).unlink()

    def test_create_bcv_rate(self):
        with self._mock_fetch(Decimal("884.75"), Decimal("1000.0")):
            result = self.rate_model._update_bcv_rate(company=self.company)
        vef_rate = self.rate_model.search(self._rate_domain())
        self.assertEqual(len(vef_rate), 1)
        self.assertEqual(vef_rate.source, "bcv")
        self.assertAlmostEqual(vef_rate.company_rate, 884.75, places=6)
        eur_rate = self.rate_model.search(self._rate_domain(self.eur))
        self.assertEqual(len(eur_rate), 1)
        self.assertEqual(eur_rate.source, "bcv")
        self.assertAlmostEqual(eur_rate.company_rate, 1000.0, places=6)
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.company.currency_rate_bcv_last_status, "success")

    def test_eur_rate_uses_bcv_euro_value(self):
        with self._mock_fetch(Decimal("917.7751"), Decimal("1007.39583851")):
            self.rate_model._update_bcv_rate(company=self.company)
        eur_rate = self.rate_model.search(self._rate_domain(self.eur))
        self.assertEqual(len(eur_rate), 1)
        self.assertAlmostEqual(eur_rate.company_rate, 1007.39583851, places=8)

    def test_none_date_uses_today(self):
        today = fields.Date.context_today(self.rate_model)
        self._unlink_rates(today)
        with self._mock_fetch(Decimal("800.0"), rate_date=None):
            result = self.rate_model._update_bcv_rate(company=self.company)
        for currency in self.vef | self.eur:
            rate = self.rate_model.search(
                [
                    ("name", "=", today),
                    ("currency_id", "=", currency.id),
                    ("company_id", "=", self.company.root_id.id),
                ]
            )
            self.assertEqual(len(rate), 1)
        self.assertEqual(result["status"], "success")

    def test_manual_rate_is_not_overwritten(self):
        manual = self.rate_model.create(
            {
                "name": self.test_date,
                "currency_id": self.vef.id,
                "company_id": self.company.root_id.id,
                "company_rate": 900.0,
                "source": "manual",
            }
        )
        with self._mock_fetch(Decimal("800.0")):
            result = self.rate_model._update_bcv_rate(company=self.company)
        manual.invalidate_recordset()
        self.assertAlmostEqual(manual.company_rate, 900.0, places=6)
        self.assertEqual(result["status"], "warning")
        self.assertEqual(self.company.currency_rate_bcv_last_status, "warning")

    def test_eur_manual_rate_is_not_overwritten(self):
        manual = self.rate_model.create(
            {
                "name": self.test_date,
                "currency_id": self.eur.id,
                "company_id": self.company.root_id.id,
                "company_rate": 1100.0,
                "source": "manual",
            }
        )
        with self._mock_fetch(Decimal("800.0"), Decimal("1000.0")):
            result = self.rate_model._update_bcv_rate(company=self.company)
        manual.invalidate_recordset()
        self.assertAlmostEqual(manual.company_rate, 1100.0, places=6)
        self.assertEqual(result["status"], "warning")
        self.assertTrue(self.rate_model.search(self._rate_domain()))

    def test_existing_bcv_rate_is_updated(self):
        vef_rate = self.rate_model.create(
            {
                "name": self.test_date,
                "currency_id": self.vef.id,
                "company_id": self.company.root_id.id,
                "company_rate": 900.0,
                "source": "bcv",
            }
        )
        eur_rate = self.rate_model.create(
            {
                "name": self.test_date,
                "currency_id": self.eur.id,
                "company_id": self.company.root_id.id,
                "company_rate": 1100.0,
                "source": "bcv",
            }
        )
        with self._mock_fetch(Decimal("800.0"), Decimal("1000.0")):
            result = self.rate_model._update_bcv_rate(company=self.company)
        vef_rate.invalidate_recordset()
        eur_rate.invalidate_recordset()
        self.assertAlmostEqual(vef_rate.company_rate, 800.0, places=6)
        self.assertAlmostEqual(eur_rate.company_rate, 1000.0, places=6)
        self.assertEqual(result["status"], "success")

    def test_default_source_is_manual(self):
        rate = self.rate_model.create(
            {
                "name": date(2000, 1, 2),
                "currency_id": self.vef.id,
                "company_id": self.company.root_id.id,
                "company_rate": 700.0,
            }
        )
        self.assertEqual(rate.source, "manual")

    def test_eur_inactive_warns_and_updates_vef(self):
        self.eur.active = False
        with self._mock_fetch(Decimal("884.75")):
            result = self.rate_model._update_bcv_rate(company=self.company)
        self.assertEqual(result["status"], "warning")
        self.assertTrue(self.rate_model.search(self._rate_domain()))
        self.assertFalse(self.rate_model.search(self._rate_domain(self.eur)))

    def test_eur_missing_from_page_warns(self):
        with self._mock_fetch(Decimal("884.75"), eur=None):
            result = self.rate_model._update_bcv_rate(company=self.company)
        self.assertEqual(result["status"], "warning")
        self.assertIn("EUR", result["message"])
        self.assertTrue(self.rate_model.search(self._rate_domain()))
        self.assertFalse(self.rate_model.search(self._rate_domain(self.eur)))

    def test_bcv_fetch_error_reports_error(self):
        with patch(
            "odoo.addons.currency_rate_bcv.models.res_currency_rate.fetch_bcv_rates",
            side_effect=BCVError("Error de conexión con bcv.org.ve"),
        ):
            result = self.rate_model._update_bcv_rate(company=self.company, raise_on_error=False)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["notification_type"], "danger")
        self.assertEqual(self.company.currency_rate_bcv_last_status, "error")
        self.assertFalse(
            self.rate_model.search(
                [
                    ("name", "=", self.test_date),
                    ("currency_id", "in", (self.vef | self.eur).ids),
                ]
            )
        )

    def test_bcv_fetch_error_raises_for_user_action(self):
        with patch(
            "odoo.addons.currency_rate_bcv.models.res_currency_rate.fetch_bcv_rates",
            side_effect=BCVError("Error de conexión con bcv.org.ve"),
        ):
            with self.assertRaises(UserError):
                self.rate_model._update_bcv_rate(company=self.company)
