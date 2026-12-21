"""Windows bridge for TFHKA fiscal and Xprinter thermal output.

Listens on loopback, or on a LAN/VPN interface when ``allowed_clients``
allow-lists the Odoo server IP. It starts in simulation mode and is not a
general-purpose serial proxy: only typed, allow-listed POS operations are
accepted.
"""

import hashlib
import hmac
import ipaddress
import json
import os
import sqlite3
import sys
import threading
import time
import textwrap
import uuid
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from tfhka_protocol import (
    ACK,
    ENQ,
    EOT,
    ETB,
    NAK,
    STX,
    ETX,
    DeviceRejected,
    DeviceTimeout,
    ProtocolError,
    frame,
    validate_frame,
)

MAX_BODY_SIZE = 262144
_DEVICE_LOCK = threading.Lock()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def canonical_json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class BridgeError(Exception):
    def __init__(self, message, safe_to_retry=False, state="failed"):
        super().__init__(message)
        self.safe_to_retry = safe_to_retry
        self.state = state


class JobStore:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with closing(self.connect()) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    payload_hash TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    state TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT,
                    safe_to_retry INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            # A process restart during a write is ambiguous: never replay it.
            connection.execute(
                """
                UPDATE jobs SET state='unknown', safe_to_retry=0,
                    error=COALESCE(error, 'Bridge restarted during an active job'),
                    updated_at=?
                WHERE state='sending'
                """,
                (utc_now(),),
            )
            connection.commit()

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def get(self, job_id):
        with self.lock, closing(self.connect()) as connection:
            row = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return dict(row) if row else None

    def create_or_get(self, job_id, payload_hash, operation):
        with self.lock, closing(self.connect()) as connection:
            row = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row:
                record = dict(row)
                if record["payload_hash"] != payload_hash:
                    if record["state"] == "failed" and record["safe_to_retry"]:
                        connection.execute(
                            """
                            UPDATE jobs SET payload_hash=?, operation=?, state='queued',
                                result_json=NULL, error=NULL, safe_to_retry=0, updated_at=?
                            WHERE job_id=?
                            """,
                            (payload_hash, operation, utc_now(), job_id),
                        )
                        connection.commit()
                        return self.get(job_id), True
                    raise BridgeError(
                        "Idempotency key was reused with a different payload.",
                        safe_to_retry=False,
                        state="failed",
                    )
                return record, False
            now = utc_now()
            connection.execute(
                """
                INSERT INTO jobs
                    (job_id, payload_hash, operation, state, created_at, updated_at)
                VALUES (?, ?, ?, 'queued', ?, ?)
                """,
                (job_id, payload_hash, operation, now, now),
            )
            connection.commit()
        return self.get(job_id), True

    def update(self, job_id, state, result=None, error=None, safe_to_retry=False):
        with self.lock, closing(self.connect()) as connection:
            connection.execute(
                """
                UPDATE jobs SET state=?, result_json=?, error=?, safe_to_retry=?, updated_at=?
                WHERE job_id=?
                """,
                (
                    state,
                    canonical_json(result) if result is not None else None,
                    error,
                    1 if safe_to_retry else 0,
                    utc_now(),
                    job_id,
                ),
            )
            connection.commit()
        return self.get(job_id)

    def result_data(self, job_id):
        record = self.get(job_id)
        if not record:
            return {}
        try:
            return json.loads(record.get("result_json") or "{}")
        except ValueError:
            return {}

    @staticmethod
    def public(record):
        if not record:
            return {"state": "not_found", "safe_to_retry": True}
        result = json.loads(record.get("result_json") or "{}")
        public = {
            "job_id": record["job_id"],
            "operation": record["operation"],
            "state": record["state"],
            "result": result,
            "error": record.get("error"),
            "safe_to_retry": bool(record.get("safe_to_retry")),
            "created_at": record.get("created_at"),
            "updated_at": record.get("updated_at"),
        }
        for field in ("fiscal_number", "device_serial", "device_date", "z_counter", "simulation"):
            if field in result:
                public[field] = result[field]
        return public


class FiscalBridge:
    def __init__(self, config, store):
        self.config = config
        self.store = store

    def submit(self, body):
        job_id = str(body.get("job_id") or "").strip()
        operation = body.get("operation")
        payload = body.get("payload") or {}
        device = body.get("device") or {}
        if not job_id or len(job_id) > 160:
            raise BridgeError("Missing or invalid job_id.", safe_to_retry=True)
        if operation not in {"invoice", "thermal", "report_x", "report_z"}:
            raise BridgeError("Unsupported operation.", safe_to_retry=True)
        self._validate_device(device, operation)
        self._validate_payload(operation, payload, device)
        payload_hash = hashlib.sha256(
            canonical_json({"operation": operation, "device": device, "payload": payload}).encode(
                "utf-8"
            )
        ).hexdigest()
        record, created = self.store.create_or_get(job_id, payload_hash, operation)
        if not created:
            if record["state"] in {"confirmed", "accepted", "unknown", "sending", "queued"}:
                return JobStore.public(record)
            if record["state"] == "failed" and not record["safe_to_retry"]:
                return JobStore.public(record)
        self.store.update(job_id, "sending")
        try:
            if self.config.get("simulation_mode", True):
                result = self._simulate(operation, payload, device)
                record = self.store.update(
                    job_id,
                    "failed",
                    result=result,
                    error=result["message"],
                    safe_to_retry=True,
                )
                return JobStore.public(record)
            elif operation == "thermal":
                if not self.config.get("allow_thermal_printing", False):
                    raise BridgeError(
                        "Thermal printing is disabled in bridge configuration.",
                        safe_to_retry=True,
                    )
                result = self._print_thermal(payload, device)
                state = "accepted"
            else:
                if not self.config.get("allow_fiscal_operations", False):
                    raise BridgeError(
                        "Fiscal operations are disabled in bridge configuration.",
                        safe_to_retry=True,
                    )
                result, state = self._run_fiscal(operation, payload, device, job_id)
            record = self.store.update(job_id, state, result=result)
        except BridgeError as error:
            saved_result = self.store.result_data(job_id)
            saved_result.update({"operation": operation})
            record = self.store.update(
                job_id,
                error.state,
                result=saved_result,
                error=str(error),
                safe_to_retry=error.safe_to_retry,
            )
        except Exception as error:  # the bridge boundary must return a typed result
            saved_result = self.store.result_data(job_id)
            saved_result.update({"operation": operation})
            record = self.store.update(
                job_id,
                "unknown",
                result=saved_result,
                error=f"Unexpected bridge error: {error}",
                safe_to_retry=False,
            )
        return JobStore.public(record)

    def status(self, job_id):
        return JobStore.public(self.store.get(job_id))

    def check_fiscal_status(self, body):
        device = body.get("device") or {}
        self._validate_device(device, "invoice")
        if self.config.get("simulation_mode", True):
            return {
                "ok": False,
                "simulation": True,
                "message": "SIMULACIÓN: no se consultó el puerto COM.",
            }
        with _DEVICE_LOCK:
            try:
                port = self._open_serial(device)
            except Exception as error:
                raise BridgeError(
                    f"No se pudo abrir {device.get('serial_port')}: {error}",
                    safe_to_retry=True,
                ) from error
            try:
                try:
                    status, error = self._read_status(port)
                    if status != 0x60 or error != 0x40:
                        return {
                            "ok": False,
                            "simulation": False,
                            "sts1": f"0x{status:02X}",
                            "sts2": f"0x{error:02X}",
                            "message": "La impresora no está en estado fiscal disponible.",
                        }
                    identity = self._read_query(port, "SV")
                    identity_text = "".join(
                        chr(value) for value in identity if 32 <= value <= 126
                    ).upper()
                    expected_model = "Z7C" if device.get("model") == "hka80" else "Z7A"
                    model_matches = expected_model in identity_text
                    country_matches = "VE" in identity_text
                    return {
                        "ok": model_matches and country_matches,
                        "simulation": False,
                        "sts1": f"0x{status:02X}",
                        "sts2": f"0x{error:02X}",
                        "identity": identity_text,
                        "model_matches": model_matches,
                        "country_matches": country_matches,
                        "message": (
                            f"Impresora TFHKA {expected_model} de Venezuela lista."
                            if model_matches and country_matches
                            else "El modelo/país leído con SV no coincide con el perfil configurado."
                        ),
                    }
                except Exception as error:
                    raise BridgeError(
                        f"Fallo de consulta de estado: {error}",
                        safe_to_retry=True,
                    ) from error
            finally:
                port.close()

    def reconcile(self, job_id, body):
        record = self.store.get(job_id)
        if not record:
            return {"job_id": job_id, "state": "not_found", "safe_to_retry": True}
        if record["state"] in {"confirmed", "accepted", "failed"}:
            return JobStore.public(record)
        if record["state"] == "queued":
            record = self.store.update(
                job_id,
                "failed",
                result=self.store.result_data(job_id),
                error="Job was queued but never started.",
                safe_to_retry=True,
            )
            return JobStore.public(record)

        operation = record["operation"]
        if operation not in {"invoice", "report_z"}:
            # X and thermal receipts have no reliable device-side result query.
            return JobStore.public(record)
        device = body.get("device") or {}
        try:
            self._validate_device(device, operation)
            if not self.config.get("allow_fiscal_operations", False):
                raise BridgeError(
                    "Fiscal operations are disabled in bridge configuration.",
                    safe_to_retry=True,
                )
            with _DEVICE_LOCK:
                # Another request may still be transmitting; reread the durable
                # job once the exclusive device lock has been obtained.
                record = self.store.get(job_id)
                if record["state"] in {"confirmed", "accepted", "failed"}:
                    return JobStore.public(record)
                saved = self.store.result_data(job_id)
                before = saved.get("before") or {}
                if not before:
                    return JobStore.public(record)
                port = self._open_serial(device)
                try:
                    self._wait_ready(port, timeout=15)
                    after = self._read_s1(port, device["model"])
                finally:
                    port.close()
                confirmed = False
                if operation == "invoice":
                    old_number = str(before.get("invoice_number") or "").strip()
                    new_number = str(after.get("invoice_number") or "").strip()
                    confirmed = bool(new_number and new_number != old_number)
                    if confirmed:
                        saved["fiscal_number"] = new_number
                elif operation == "report_z":
                    try:
                        confirmed = int(after.get("z_counter") or 0) > int(
                            before.get("z_counter") or 0
                        )
                    except (TypeError, ValueError):
                        confirmed = False
                    if confirmed:
                        saved["z_counter"] = after.get("z_counter")
                saved["after_reconcile"] = after
                saved["reconciled_at"] = utc_now()
                saved["device_serial"] = device.get("serial_number") or ""
                if confirmed:
                    saved["message"] = "La operación se confirmó al consultar S1."
                    record = self.store.update(
                        job_id,
                        "confirmed",
                        result=saved,
                        safe_to_retry=False,
                    )
                else:
                    saved["message"] = (
                        "S1 todavía no confirma el documento. No se reenviará automáticamente."
                    )
                    record = self.store.update(
                        job_id,
                        "unknown",
                        result=saved,
                        error=saved["message"],
                        safe_to_retry=False,
                    )
                return JobStore.public(record)
        except Exception as error:
            return JobStore.public(
                self.store.update(
                    job_id,
                    "unknown",
                    result=self.store.result_data(job_id),
                    error=f"Reconciliation failed: {error}",
                    safe_to_retry=False,
                )
            )

    def _validate_device(self, device, operation):
        model = device.get("model")
        if operation != "thermal" and model not in {"hka80", "hka112"}:
            raise BridgeError("Unsupported TFHKA model.", safe_to_retry=True)
        if operation != "thermal":
            port = str(device.get("serial_port") or "").upper()
            allowed = {str(item).upper() for item in self.config.get("allowed_com_ports", [])}
            if not port.startswith("COM") or port not in allowed:
                raise BridgeError(
                    "COM port is not allow-listed in bridge config.", safe_to_retry=True
                )
            if int(device.get("baudrate") or 0) != 9600:
                raise BridgeError("TFHKA requires 9600 baud.", safe_to_retry=True)
            if int(device.get("data_bits") or 0) != 8 or int(device.get("stop_bits") or 0) != 1:
                raise BridgeError("TFHKA requires 8 data bits and 1 stop bit.", safe_to_retry=True)
            if device.get("parity") != "even":
                raise BridgeError("TFHKA requires even parity.", safe_to_retry=True)
        else:
            printer = str(device.get("thermal_printer_name") or "")
            allowed = set(self.config.get("allowed_windows_printers", []))
            if not printer or printer not in allowed:
                raise BridgeError("Windows printer queue is not allow-listed.", safe_to_retry=True)

    def _validate_payload(self, operation, payload, device):
        if operation == "report_x" and payload.get("commands") != ["I0X"]:
            raise BridgeError("Reporte X only allows the I0X command.", safe_to_retry=True)
        if operation == "report_z" and payload.get("commands") != ["I0Z"]:
            raise BridgeError("Reporte Z only allows the I0Z command.", safe_to_retry=True)
        if operation == "invoice":
            commands = payload.get("commands")
            if not isinstance(commands, list) or not commands or len(commands) > 500:
                raise BridgeError("Invalid fiscal command sequence.", safe_to_retry=True)
            for command in commands:
                if not isinstance(command, str) or not command or len(command) > 300:
                    raise BridgeError("Invalid fiscal DATA command.", safe_to_retry=True)
                if any(ord(char) < 32 or ord(char) in (2, 3) for char in command):
                    raise BridgeError(
                        "Control characters are not allowed in fiscal DATA.", safe_to_retry=True
                    )
                if command.startswith("PJ") or command.startswith("PT") or command.startswith("PC"):
                    raise BridgeError(
                        "Programming commands are not allowed from POS.", safe_to_retry=True
                    )
                if command == "199":
                    continue
                if command.startswith(("iR*", "iS*")):
                    if command.count("*") != 1 or len(command) > 43:
                        raise BridgeError("Invalid customer fiscal field.", safe_to_retry=True)
                    continue
                if command[0] in (" ", "!", '"', "#", "$"):
                    if command[0] == "$" and device.get("model") != "hka80":
                        raise BridgeError("Tasa 4 is not supported on HKA-112.", safe_to_retry=True)
                    flag_21 = str(device.get("flag_21") or "02")
                    price_width = 16 if flag_21 == "30" else 10
                    quantity_width = 17 if flag_21 == "30" else 8
                    body = command[1:]
                    if (
                        len(body) < price_width + quantity_width
                        or not body[:price_width].isdigit()
                        or not body[price_width : price_width + quantity_width].isdigit()
                    ):
                        raise BridgeError("Invalid fiscal item format.", safe_to_retry=True)
                    continue
                if command[0] in ("1", "2"):
                    if len(command) < 3 or not command[1:3].isdigit():
                        raise BridgeError("Invalid TFHKA payment command.", safe_to_retry=True)
                    code = int(command[1:3])
                    if command[0] == "1" and len(command) != 3:
                        raise BridgeError("Invalid direct-payment command.", safe_to_retry=True)
                    if command[0] == "2" and (len(command) != 15 or not command[3:].isdigit()):
                        raise BridgeError("Invalid partial-payment command.", safe_to_retry=True)
                    if code < 1 or code > 24:
                        raise BridgeError("Invalid TFHKA payment code.", safe_to_retry=True)
                    if device.get("model") == "hka112" and code > 16:
                        raise BridgeError(
                            "HKA-112 only supports payment codes 01–16.", safe_to_retry=True
                        )
                    if code >= 20 and (
                        device.get("model") != "hka80" or device.get("flag_50_state") != "01"
                    ):
                        raise BridgeError(
                            "Foreign payment codes require HKA-80 Flag 50=01.", safe_to_retry=True
                        )
                    continue
                raise BridgeError("Fiscal DATA command is not allow-listed.", safe_to_retry=True)
        if operation == "thermal":
            lines = payload.get("lines") or []
            if len(lines) > 500:
                raise BridgeError("Receipt has too many lines.", safe_to_retry=True)
            if int(payload.get("paper_width_mm") or 0) not in (58, 80):
                raise BridgeError("Thermal paper width must be 58 or 80 mm.", safe_to_retry=True)

    @staticmethod
    def _simulate(operation, payload, device):
        return {
            "simulation": True,
            "operation": operation,
            "device_model": device.get("model"),
            "command_count": len(payload.get("commands") or []),
            "message": "SIMULACIÓN: no se abrió el puerto ni se imprimió.",
        }

    def _open_serial(self, device):
        try:
            import serial
        except ImportError as error:
            raise BridgeError(
                "pyserial is not installed in the bridge environment.",
                safe_to_retry=True,
            ) from error
        parity = serial.PARITY_EVEN
        return serial.Serial(
            port=device["serial_port"],
            baudrate=9600,
            bytesize=serial.EIGHTBITS,
            parity=parity,
            stopbits=serial.STOPBITS_ONE,
            timeout=float(device.get("timeout_seconds") or 8),
            write_timeout=float(device.get("timeout_seconds") or 8),
            xonxoff=False,
            rtscts=bool(device.get("rts_cts", True)),
            dsrdtr=False,
        )

    @staticmethod
    def _read_byte(port, timeout_message):
        value = port.read(1)
        if not value:
            raise DeviceTimeout(timeout_message)
        return value[0]

    def _read_response_frame(self, port):
        first = self._read_byte(port, "Timeout esperando trama de respuesta.")
        if first != STX:
            if first == NAK:
                raise DeviceRejected("La impresora respondió NAK.")
            if first == ACK:
                raise DeviceRejected("La impresora respondió ACK cuando se esperaba una trama.")
            raise ProtocolError(f"Byte inicial inesperado: 0x{first:02X}.")
        data = bytearray()
        while len(data) < 4096:
            value = self._read_byte(port, "Timeout leyendo trama de respuesta.")
            if value == ETX:
                lrc = self._read_byte(port, "Timeout leyendo LRC de respuesta.")
                raw_frame = bytes([STX]) + bytes(data) + bytes([ETX, lrc])
                return validate_frame(raw_frame)
            data.append(value)
        raise ProtocolError("Respuesta demasiado larga.")

    def _read_status(self, port):
        port.write(bytes([ENQ]))
        port.flush()
        data = self._read_response_frame(port)
        if len(data) < 2:
            raise ProtocolError("La respuesta ENQ no contiene STS1/STS2.")
        return data[0], data[1]

    def _read_query(self, port, command):
        port.write(frame(command))
        port.flush()
        data = self._read_response_frame(port)
        port.write(bytes([ACK]))
        port.flush()
        return data

    def _wait_ready(self, port, timeout=45):
        deadline = time.time() + timeout
        last_status = None
        while time.time() < deadline:
            status, error = self._read_status(port)
            last_status = (status, error)
            if error != 0x40:
                raise DeviceRejected(f"Error fiscal/mecánico STS2=0x{error:02X}.")
            if status in (0x40, 0x41, 0x42):
                raise DeviceRejected("La impresora está en modo entrenamiento.")
            if status == 0x68:
                raise DeviceRejected("La memoria fiscal está llena; no se puede emitir.")
            if status == 0x60:
                return status, error
            time.sleep(1)
        if last_status:
            raise DeviceTimeout(f"Impresora ocupada; último estado STS1=0x{last_status[0]:02X}.")
        raise DeviceTimeout("Timeout esperando que la impresora quede lista.")

    def _send_command(self, port, command):
        data = command.encode("cp850", errors="replace")
        if any(value in data for value in (STX, ETX)):
            raise ProtocolError("El comando contiene bytes reservados.")
        packet = frame(command, encoding="cp850")
        written = port.write(packet)
        port.flush()
        if written != len(packet):
            raise DeviceTimeout("Escritura serie incompleta.")
        response = self._read_byte(port, f"Timeout esperando ACK para {command[:8]!r}.")
        if response == ACK:
            return
        if response == NAK:
            raise DeviceRejected(f"Comando rechazado por la impresora: {command[:12]!r}.")
        raise ProtocolError(f"Respuesta inesperada al comando: 0x{response:02X}.")

    def _read_s1(self, port, model):
        port.write(frame("S1"))
        port.flush()
        data = self._read_response_frame(port)
        # Acknowledge a valid status frame before issuing another command.
        port.write(bytes([ACK]))
        port.flush()
        # Manual v8.5.0 direct-protocol offsets. Both HKA-80 and HKA-112 place
        # the last invoice at 21:29; their Z counter offsets differ.
        z_start, z_end = (73, 77) if model == "hka80" else (47, 51)
        if len(data) < z_end:
            raise ProtocolError(f"S1 response is too short for {model}: {len(data)} bytes.")
        invoice_number = data[21:29].decode("ascii", errors="ignore").strip()
        z_counter = data[z_start:z_end].decode("ascii", errors="ignore").strip()
        if invoice_number and not invoice_number.isdigit():
            invoice_number = ""
        elif invoice_number and int(invoice_number) == 0:
            invoice_number = ""
        if z_counter and not z_counter.isdigit():
            z_counter = ""
        elif z_counter and int(z_counter) == 0:
            z_counter = ""
        return {
            "invoice_number": invoice_number,
            "z_counter": z_counter,
            "raw_length": len(data),
        }

    def _run_fiscal(self, operation, payload, device, job_id):
        commands = payload.get("commands") or []
        if operation in ("report_x", "report_z"):
            commands = payload["commands"]
        if not commands:
            raise BridgeError("No fiscal commands were provided.", safe_to_retry=True)

        with _DEVICE_LOCK:
            try:
                port = self._open_serial(device)
            except Exception as error:
                raise BridgeError(
                    f"No se pudo abrir {device.get('serial_port')}: {error}",
                    safe_to_retry=True,
                ) from error
            bytes_written = False
            try:
                self._wait_ready(port, timeout=15)
                identity = self._read_query(port, "SV")
                identity_text = "".join(
                    chr(value) for value in identity if 32 <= value <= 126
                ).upper()
                expected_model = "Z7C" if device.get("model") == "hka80" else "Z7A"
                if expected_model not in identity_text or "VE" not in identity_text:
                    raise DeviceRejected(
                        "El modelo/país leído con SV no coincide con el perfil configurado."
                    )
                before = self._read_s1(port, device["model"])
                self.store.update(
                    job_id,
                    "sending",
                    result={"operation": operation, "before": before},
                )
                for command in commands:
                    # Once a frame is about to be written, an absent ACK is
                    # ambiguous and must never trigger an automatic replay.
                    bytes_written = True
                    try:
                        self._send_command(port, command)
                    except DeviceRejected as error:
                        raise BridgeError(
                            str(error),
                            safe_to_retry=False,
                            state="failed",
                        ) from error
                    except (DeviceTimeout, ProtocolError) as error:
                        raise BridgeError(
                            str(error),
                            safe_to_retry=False,
                            state="unknown",
                        ) from error

                if operation == "invoice":
                    self._wait_ready(port, timeout=60)
                    after = self._read_s1(port, device["model"])
                    if not after.get("invoice_number"):
                        raise BridgeError(
                            "S1 no devolvió un número de factura válido.",
                            safe_to_retry=False,
                            state="unknown",
                        )
                    if (
                        before.get("invoice_number")
                        and after.get("invoice_number")
                        and before["invoice_number"] == after["invoice_number"]
                    ):
                        raise BridgeError(
                            "La impresora aceptó los comandos, pero S1 no confirmó un nuevo número de factura.",
                            safe_to_retry=False,
                            state="unknown",
                        )
                    return {
                        "message": "Factura fiscal confirmada por cambio en S1.",
                        "before": before,
                        "after": after,
                        "fiscal_number": after.get("invoice_number"),
                        "device_serial": device.get("serial_number") or "",
                    }, "confirmed"

                if operation == "report_z":
                    wait_seconds = min(max(int(payload.get("wait_after_seconds") or 20), 20), 60)
                    time.sleep(wait_seconds)
                    self._wait_ready(port, timeout=60)
                    after = self._read_s1(port, device["model"])
                    if not after.get("z_counter"):
                        raise BridgeError(
                            "S1 no devolvió un contador Z válido.",
                            safe_to_retry=False,
                            state="unknown",
                        )
                    try:
                        z_incremented = int(after.get("z_counter") or 0) > int(
                            before.get("z_counter") or 0
                        )
                    except ValueError:
                        z_incremented = False
                    if not z_incremented:
                        raise BridgeError(
                            "No se pudo confirmar el cierre Z comparando el contador S1.",
                            safe_to_retry=False,
                            state="unknown",
                        )
                    return {
                        "message": "Reporte Z confirmado por incremento del contador S1.",
                        "before": before,
                        "after": after,
                        "z_counter": after.get("z_counter"),
                        "device_serial": device.get("serial_number") or "",
                    }, "confirmed"

                if operation == "report_x":
                    time.sleep(min(max(int(payload.get("wait_after_seconds") or 3), 3), 15))
                    self._wait_ready(port, timeout=30)
                    return {
                        "message": "Reporte X aceptado; la impresora volvió al estado disponible.",
                        "before": before,
                        "device_serial": device.get("serial_number") or "",
                    }, "accepted"

                raise BridgeError("Unsupported fiscal operation.", safe_to_retry=True)
            except BridgeError:
                raise
            except DeviceTimeout as error:
                raise BridgeError(
                    str(error),
                    safe_to_retry=not bytes_written,
                    state="unknown" if bytes_written else "failed",
                ) from error
            except Exception as error:
                raise BridgeError(
                    f"Fallo de comunicación fiscal: {error}",
                    safe_to_retry=not bytes_written,
                    state="unknown" if bytes_written else "failed",
                ) from error
            finally:
                try:
                    port.close()
                except Exception:
                    pass

    def _print_thermal(self, payload, device):
        try:
            import win32print
        except ImportError as error:
            raise BridgeError(
                "pywin32 is required for Windows printer-queue output.",
                safe_to_retry=True,
            ) from error
        raw = self._build_escpos_receipt(payload)
        printer_name = device["thermal_printer_name"]
        printer = None
        started = False
        try:
            printer = win32print.OpenPrinter(printer_name)
            win32print.StartDocPrinter(printer, 1, ("Odoo POS - recibo no fiscal", None, "RAW"))
            started = True
            win32print.StartPagePrinter(printer)
            win32print.WritePrinter(printer, raw)
            win32print.EndPagePrinter(printer)
            win32print.EndDocPrinter(printer)
            started = False
        except Exception as error:
            raise BridgeError(
                f"No se pudo enviar el ticket a la cola Windows: {error}",
                safe_to_retry=False,
                state="unknown",
            ) from error
        finally:
            if printer:
                if started:
                    try:
                        win32print.EndDocPrinter(printer)
                    except Exception:
                        pass
                win32print.ClosePrinter(printer)
        return {
            "message": "Trabajo enviado a la cola Xprinter de Windows.",
            "printer_name": printer_name,
            "paper_width_mm": payload.get("paper_width_mm"),
        }

    @staticmethod
    def _build_escpos_receipt(payload):
        width = 48 if int(payload.get("paper_width_mm") or 80) == 80 else 32
        output = bytearray(b"\x1b@")

        def encode(text):
            safe = str(text or "").replace("\r", " ").replace("\n", " ")
            safe = "".join(char for char in safe if ord(char) >= 32)
            return safe.encode("cp850", errors="replace")

        def line(text=""):
            safe = str(text or "").replace("\r", " ").replace("\n", " ")
            chunks = textwrap.wrap(
                safe,
                width=width,
                break_long_words=True,
                break_on_hyphens=False,
                replace_whitespace=True,
                drop_whitespace=True,
            ) or [""]
            for chunk in chunks:
                output.extend(encode(chunk))
                output.extend(b"\n")

        def centered(text):
            text = str(text or "")[:width]
            padding = max(0, (width - len(text)) // 2)
            line((" " * padding) + text)

        output.extend(b"\x1ba\x01")
        output.extend(b"\x1bE\x01")
        centered("RECIBO NO FISCAL")
        output.extend(b"\x1bE\x00")
        output.extend(b"\x1ba\x00")
        company = payload.get("company") or {}
        line(company.get("name", ""))
        if company.get("vat"):
            line(f"RIF: {company['vat']}")
        if company.get("street"):
            line(company["street"])
        if company.get("city"):
            line(company["city"])
        line("-" * width)
        line(f"Orden: {payload.get('order_reference', '')}")
        line(f"Fecha: {payload.get('date', '')}")
        if payload.get("customer"):
            line(f"Cliente: {payload['customer']}")
        line("-" * width)
        for item in payload.get("lines") or []:
            description = str(item.get("description") or "Producto")
            line(description[:width])
            quantity = item.get("quantity", "1")
            subtotal_usd = item.get("subtotal_usd", "0")
            subtotal_ves = item.get("subtotal_ves", "0")
            line(f"{quantity} x USD {item.get('unit_price_usd', '0')} = {subtotal_usd} USD")
            line(f"    Bs {subtotal_ves}")
        line("-" * width)
        line(f"TOTAL USD: {payload.get('total_usd', '0')}")
        line(f"TOTAL Bs: {payload.get('total_ves', '0')}")
        if payload.get("bcv_rate"):
            line(f"Tasa BCV: {payload['bcv_rate']} Bs/USD")
        for payment in payload.get("payments") or []:
            line(
                f"{payment.get('method', '')}: {payment.get('amount', '0')} "
                f"{payment.get('currency', '')}"
            )
            if payment.get("amount_ves"):
                line(f"    Bs {payment.get('amount_ves')}")
        if payload.get("change_ves") and str(payload.get("change_ves")) != "0":
            line(f"CAMBIO: USD {payload.get('change_usd', '0')}")
            line(f"    Bs {payload.get('change_ves')}")
        line("-" * width)
        for footer in payload.get("footer") or []:
            centered(footer)
        line()
        line()
        if payload.get("cut"):
            output.extend(b"\x1dV\x00")
        return bytes(output)


class Handler(BaseHTTPRequestHandler):
    server_version = "OdooVEFiscalBridge/1.0"

    def log_message(self, fmt, *args):
        # Avoid logging customer/order payloads or authorization headers.
        print(f"[{utc_now()}] {self.address_string()} {fmt % args}", flush=True)

    @property
    def bridge(self):
        return self.server.bridge

    def _client_allowed(self):
        client = (self.client_address[0] or "").strip().lower()
        if client.startswith("::ffff:"):
            client = client[len("::ffff:") :]
        allowed = {
            str(item).strip().lower()
            for item in (self.server.bridge.config.get("allowed_clients") or [])
            if str(item).strip()
        }
        if not allowed:
            return client in {"127.0.0.1", "::1"}
        return client in allowed

    def _host_allowed(self):
        raw_host = (self.headers.get("Host") or "").strip()
        host = (urlsplit(f"//{raw_host}").hostname or "").lower()
        if not host:
            return False
        if host in {"127.0.0.1", "localhost"}:
            return True
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            pass
        allowed_hosts = {
            str(item).strip().lower()
            for item in (self.server.bridge.config.get("allowed_hosts") or [])
            if str(item).strip()
        }
        return host in allowed_hosts

    def _authorized(self):
        if not self._client_allowed() or not self._host_allowed():
            return False
        if self.headers.get("Origin"):
            # Calls are server-to-server from Odoo; browser origins are not accepted.
            return False
        authorization = self.headers.get("Authorization", "")
        supplied = authorization.removeprefix("Bearer ").strip()
        expected = str(self.server.bridge.config.get("token") or "")
        return bool(expected) and hmac.compare_digest(supplied, expected)

    def _respond(self, status, data):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if not self._authorized():
            return self._respond(403, {"error": "forbidden"})
        path = urlsplit(self.path).path
        if path == "/v1/health":
            return self._respond(
                200,
                {
                    "ok": True,
                    "version": "1.0",
                    "simulation_mode": bool(self.bridge.config.get("simulation_mode", True)),
                    "allow_fiscal_operations": bool(
                        self.bridge.config.get("allow_fiscal_operations", False)
                    ),
                    "allow_thermal_printing": bool(
                        self.bridge.config.get("allow_thermal_printing", False)
                    ),
                },
            )
        if path.startswith("/v1/jobs/"):
            job_id = unquote(path[len("/v1/jobs/") :])
            return self._respond(200, self.bridge.status(job_id))
        return self._respond(404, {"error": "not_found"})

    def do_POST(self):
        if not self._authorized():
            return self._respond(403, {"error": "forbidden"})
        path = urlsplit(self.path).path
        is_submit = path == "/v1/jobs"
        is_device_status = path == "/v1/status"
        reconcile_suffix = "/reconcile"
        is_reconcile = path.startswith("/v1/jobs/") and path.endswith(reconcile_suffix)
        if not is_submit and not is_reconcile and not is_device_status:
            return self._respond(404, {"error": "not_found"})
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            return self._respond(400, {"error": "invalid_content_length"})
        if length < 1 or length > MAX_BODY_SIZE:
            return self._respond(413, {"error": "request_too_large"})
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if is_submit:
                result = self.bridge.submit(body)
            elif is_device_status:
                result = self.bridge.check_fiscal_status(body)
            else:
                job_id = unquote(path[len("/v1/jobs/") : -len(reconcile_suffix)])
                result = self.bridge.reconcile(job_id, body)
        except (ValueError, UnicodeDecodeError) as error:
            return self._respond(400, {"error": str(error)})
        except BridgeError as error:
            return self._respond(400, {"error": str(error), "safe_to_retry": error.safe_to_retry})
        return self._respond(200, result)


def load_config(path):
    with open(path, "r", encoding="utf-8") as file:
        config = json.load(file)
    host = str(config.get("host") or "").strip()
    if host.lower() == "localhost":
        host = "127.0.0.1"
    if host == "0.0.0.0":
        if not config.get("allowed_clients"):
            raise SystemExit(
                "Binding to all interfaces requires allowed_clients with the Odoo server IP."
            )
    else:
        try:
            address = ipaddress.ip_address(host)
        except ValueError as error:
            raise SystemExit("Bridge host must be 127.0.0.1 or a LAN/VPN IPv4 address.") from error
        if address.version != 4:
            raise SystemExit("Bridge host must be an IPv4 address.")
        if not (address.is_loopback or address.is_private or address.is_link_local):
            raise SystemExit("Bridge host must be loopback, LAN or VPN.")
        if not address.is_loopback and not config.get("allowed_clients"):
            raise SystemExit(
                "A non-loopback bridge requires allowed_clients with the Odoo server IP."
            )
    clients = config.get("allowed_clients") or []
    if not isinstance(clients, list):
        raise SystemExit("allowed_clients must be a list of IP addresses.")
    for item in clients:
        try:
            address = ipaddress.ip_address(str(item).strip())
        except ValueError as error:
            raise SystemExit("allowed_clients contains an invalid IP address.") from error
        if address.version != 4 or address.is_unspecified:
            raise SystemExit("allowed_clients only accepts specific IPv4 addresses.")
    if not config.get("token") or config["token"] == "REPLACE_WITH_A_LONG_RANDOM_SECRET":
        raise SystemExit("Set a non-default bridge token in config.json.")
    config["host"] = host
    return config


def main():
    config_path = os.environ.get(
        "ODOO_VE_FISCAL_CONFIG",
        str(Path(__file__).with_name("config.json")),
    )
    config = load_config(config_path)
    database = Path(config.get("database") or "bridge_jobs.sqlite3")
    if not database.is_absolute():
        # Resolve next to config.json so the idempotency queue does not depend on CWD.
        database = Path(config_path).resolve().parent / database
    store = JobStore(database)
    bridge = FiscalBridge(config, store)
    server = ThreadingHTTPServer((config["host"], int(config.get("port") or 8765)), Handler)
    server.bridge = bridge
    print(
        f"TFHKA bridge listening on {config['host']}:{server.server_port}; "
        f"allowed_clients={config.get('allowed_clients') or ['127.0.0.1']}; "
        f"simulation_mode={bool(config.get('simulation_mode', True))}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
