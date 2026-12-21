import sys
import tempfile
import unittest
from pathlib import Path

CONNECTOR_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CONNECTOR_DIR))

from bridge_server import FiscalBridge, JobStore  # noqa: E402
from services.tfhka import (  # noqa: E402
    FiscalPayloadError,
    build_invoice_commands,
    estimate_invoice_total,
)
from tfhka_protocol import ETX, STX, ProtocolError, frame, lrc, validate_frame  # noqa: E402


class TfhkaProtocolTest(unittest.TestCase):
    def test_manual_report_frames(self):
        x_frame = frame("I0X")
        z_frame = frame("I0Z")
        self.assertEqual(x_frame, bytes([0x02, 0x49, 0x30, 0x58, 0x03, 0x22]))
        self.assertEqual(z_frame, bytes([0x02, 0x49, 0x30, 0x5A, 0x03, 0x20]))

    def test_response_lrc_validation(self):
        data = bytes([0x60, 0x40])
        response = bytes([STX]) + data + bytes([ETX, lrc(data)])
        self.assertEqual(validate_frame(response), data)
        corrupted = response[:-1] + bytes([response[-1] ^ 0x01])
        with self.assertRaises(ProtocolError):
            validate_frame(corrupted)

    def test_invoice_partial_payment_command_and_rounding_estimate(self):
        payload = {
            "model": "hka80",
            "flag_21": "02",
            "flag_50_state": "00",
            "customer": {"vat": "J-123456789", "name": "Cliente"},
            "lines": [
                {
                    "fiscal_slot": "rate1",
                    "tax_mode": "excluded",
                    "tax_rate": "16",
                    "unit_price_ves": "100",
                    "quantity": "1",
                    "product_code": "SKU",
                    "description": "Artículo",
                }
            ],
            "payments": [{"fiscal_code": 1, "amount_ves": "116"}],
        }
        commands = build_invoice_commands(payload)
        self.assertEqual(commands[0], "iR*J-123456789")
        self.assertTrue(commands[2].startswith("!"))
        self.assertEqual(commands[-1], "201000000011600")
        self.assertEqual(
            estimate_invoice_total(payload["lines"], "02", "0.01"),
            116,
        )

    def test_flag50_adds_mandatory_199(self):
        payload = {
            "model": "hka80",
            "flag_21": "02",
            "flag_50_state": "01",
            "customer": {"vat": "J-123456789", "name": "Cliente"},
            "lines": [
                {
                    "fiscal_slot": "exempt",
                    "unit_price_ves": "10",
                    "quantity": "1",
                    "description": "Producto",
                }
            ],
            "payments": [{"fiscal_code": 1, "amount_ves": "10"}],
        }
        self.assertEqual(build_invoice_commands(payload)[-1], "199")

    def test_hka112_rejects_taxa_four(self):
        payload = {
            "model": "hka112",
            "flag_21": "01",
            "flag_50_state": "00",
            "customer": {"vat": "J-123456789", "name": "Cliente"},
            "lines": [
                {
                    "fiscal_slot": "rate4",
                    "unit_price_ves": "10",
                    "quantity": "1",
                    "description": "Producto",
                }
            ],
            "payments": [{"fiscal_code": 1, "amount_ves": "10"}],
        }
        with self.assertRaises(FiscalPayloadError):
            build_invoice_commands(payload)


class BridgeSimulationTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = JobStore(Path(self.temp_dir.name) / "jobs.sqlite3")
        self.bridge = FiscalBridge(
            {
                "simulation_mode": True,
                "allow_fiscal_operations": False,
                "allow_thermal_printing": False,
                "allowed_com_ports": ["COM1"],
                "allowed_windows_printers": ["Xprinter"],
            },
            self.store,
        )
        self.device = {
            "model": "hka80",
            "serial_port": "COM1",
            "baudrate": 9600,
            "data_bits": 8,
            "parity": "even",
            "stop_bits": 1,
            "flag_50_state": "00",
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_report_x_is_simulated_and_idempotent(self):
        body = {
            "job_id": "test-report-x",
            "operation": "report_x",
            "device": self.device,
            "payload": {"commands": ["I0X"]},
        }
        first = self.bridge.submit(body)
        second = self.bridge.submit(body)
        self.assertEqual(first["state"], "failed")
        self.assertTrue(first["result"]["simulation"])
        self.assertEqual(first["job_id"], second["job_id"])
        self.assertEqual(second["state"], "failed")
        self.assertTrue(second["safe_to_retry"])

    def test_report_command_cannot_be_changed(self):
        body = {
            "job_id": "bad-report",
            "operation": "report_z",
            "device": self.device,
            "payload": {"commands": ["PJ5001"]},
        }
        with self.assertRaises(Exception):
            self.bridge.submit(body)

    def test_hka112_rejects_foreign_payment_code(self):
        device = dict(self.device, model="hka112", flag_50_state="00")
        body = {
            "job_id": "bad-payment",
            "operation": "invoice",
            "device": device,
            "payload": {
                "commands": [
                    "iR*J-123456789",
                    "iS*Cliente",
                    "!000000100000010000SKUProducto",
                    "122",
                ]
            },
        }
        with self.assertRaises(Exception):
            self.bridge.submit(body)

    def test_ticket_has_non_fiscal_heading(self):
        raw = self.bridge._build_escpos_receipt(
            {
                "paper_width_mm": 80,
                "heading": "RECIBO NO FISCAL",
                "company": {"name": "Tienda", "vat": "J-123"},
                "lines": [],
                "payments": [],
                "total_usd": "1.00",
                "total_ves": "50.00",
                "footer": ["DOCUMENTO NO FISCAL"],
            }
        )
        self.assertIn(b"RECIBO NO FISCAL", raw)
        self.assertIn(b"DOCUMENTO NO FISCAL", raw)

    def test_device_status_in_simulation_never_opens_com(self):
        result = self.bridge.check_fiscal_status({"device": self.device})
        self.assertFalse(result["ok"])
        self.assertTrue(result["simulation"])
        self.assertIn("no se consultó", result["message"].lower())


if __name__ == "__main__":
    unittest.main()
