"""Currency rate extensions for BCV synchronization."""

import logging
from datetime import date
from decimal import Decimal

from odoo import _, api, fields, models
from odoo.addons.currency_rate_bcv.lib.bcv import BCVError, fetch_bcv_rates
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

_BASE_CURRENCY = "USD"
_VEF_CURRENCY = "VEF"
_EUR_CURRENCY = "EUR"
_RATE_DECIMALS = 6
_DATE_FORMAT = "%d/%m/%Y"
_STATUS_SUCCESS = "success"
_STATUS_WARNING = "warning"
_STATUS_ERROR = "error"
_NOTIFICATION_DANGER = "danger"
_ACTION_CREATED = "creada"
_ACTION_UPDATED = "actualizada"
_ACTION_SKIPPED = "omitida"


class ResCurrencyRate(models.Model):
    """Add BCV as a source for currency rates and keep manual rates intact."""

    _inherit = "res.currency.rate"

    source = fields.Selection(
        selection=[
            ("manual", "Manual"),
            ("bcv", "BCV"),
        ],
        string="Origen",
        default="manual",
        required=True,
        copy=False,
        help="BCV: generada por la actualización automática. Manual: no se sobrescribe.",
    )

    @api.model
    def action_update_bcv_rate(self) -> dict[str, object]:
        """Update the BCV rates from a user action and return a notification."""
        if not self.env.user.has_group("account.group_account_manager"):
            raise AccessError(_("Solo un administrador contable puede actualizar la tasa BCV."))
        result = self._update_bcv_rate()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Tasas BCV",
                "message": result["message"],
                "type": result["notification_type"],
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }

    @api.model
    def _cron_update_bcv_rate(self) -> None:
        """Update the BCV rates from the scheduled action without raising."""
        self._update_bcv_rate(raise_on_error=False)

    @api.model
    def _update_bcv_rate(
        self,
        company: "models.Model | None" = None,
        raise_on_error: bool = True,
    ) -> dict[str, str]:
        """Fetch, validate and persist the BCV rates for ``company``.

        VEF and EUR are resolved and persisted independently. The overall
        status is ``success`` when both were updated, ``warning`` when one
        could not be updated and ``error`` when nothing could be updated.
        Expected errors (``BCVError`` and ``UserError``) are stored on the
        company and either re-raised as ``UserError`` or returned as an
        error result. Unexpected errors are left to propagate to the
        caller.
        """
        company = company or self.env.company
        try:
            results = self._process_bcv_update(company)
        except (BCVError, UserError) as exc:
            message = str(exc) or exc.__class__.__name__
            self._set_bcv_status(company, _STATUS_ERROR, message)
            _logger.warning("No se pudo actualizar la tasa BCV: %s", message)
            if raise_on_error:
                raise UserError(message) from exc
            return {
                "status": _STATUS_ERROR,
                "message": message,
                "notification_type": _NOTIFICATION_DANGER,
            }

        statuses = [result["status"] for result in results]
        if _STATUS_SUCCESS in statuses:
            status = (
                _STATUS_SUCCESS
                if _STATUS_WARNING not in statuses and _STATUS_ERROR not in statuses
                else _STATUS_WARNING
            )
        else:
            status = _STATUS_ERROR
        message = "\n".join(dict.fromkeys(result["message"] for result in results))

        vef_result = next(
            (result for result in results if result["currency"] == _VEF_CURRENCY),
            None,
        )
        rate = vef_result["rate"] if vef_result and vef_result["rate"] is not None else None
        rate_date = vef_result["date"] if rate is not None else None
        self._set_bcv_status(company, status, message, rate, rate_date)

        if status == _STATUS_ERROR and raise_on_error:
            raise UserError(message)

        return {
            "status": status,
            "message": message,
            "notification_type": _NOTIFICATION_DANGER if status == _STATUS_ERROR else status,
        }

    def _process_bcv_update(self, company: "models.Model") -> list[dict[str, object]]:
        """Resolve and persist a rate for each BCV currency of ``company``.

        Fatal problems (wrong company currency or missing VEF) raise
        ``UserError``. Per-currency problems are returned as warning or
        error results so the remaining currencies are still updated.
        """
        vef = self._validate_bcv_company_currency(company)

        eur = None
        eur_warning = None
        eur_currency = self._get_bcv_currency(_EUR_CURRENCY)
        if not eur_currency:
            eur_warning = _("No se encontró la moneda EUR.")
        elif not eur_currency.active:
            eur_warning = _(
                "La moneda EUR está inactiva. Actívala antes de actualizar la tasa BCV."
            )
        else:
            eur = eur_currency

        data = None
        fetch_error: BCVError | None = None
        try:
            data = fetch_bcv_rates()
        except BCVError as exc:
            fetch_error = exc

        today = fields.Date.context_today(self)
        rate_date = today
        if data is not None:
            rate_date = data.get("date") or today
            if rate_date > today:
                rate_date = today

        results = [
            self._process_bcv_currency(
                company,
                vef,
                _VEF_CURRENCY,
                _BASE_CURRENCY,
                data["usd"] if data is not None else None,
                fetch_error,
                rate_date,
            )
        ]
        if eur is not None:
            results.append(
                self._process_bcv_currency(
                    company,
                    eur,
                    _EUR_CURRENCY,
                    _EUR_CURRENCY,
                    data.get("eur") if data is not None else None,
                    fetch_error,
                    rate_date,
                )
            )
        elif eur_warning is not None:
            results.append(
                {
                    "status": _STATUS_WARNING,
                    "currency": _EUR_CURRENCY,
                    "message": eur_warning,
                    "rate": None,
                    "date": None,
                }
            )
        return results

    def _process_bcv_currency(
        self,
        company: "models.Model",
        currency: "models.Model",
        currency_code: str,
        unit_code: str,
        bcv_value: Decimal | None,
        fetch_error: BCVError | None,
        rate_date: date,
    ) -> dict[str, object]:
        """Persist the BCV value of one currency when available.

        Without a published value, the currency is reported as error (BCV
        unreachable) or warning (value not published on the page).
        """
        if bcv_value is None:
            if fetch_error is not None:
                return {
                    "status": _STATUS_ERROR,
                    "currency": currency_code,
                    "message": str(fetch_error),
                    "rate": None,
                    "date": None,
                }
            return {
                "status": _STATUS_WARNING,
                "currency": currency_code,
                "message": _("No se encontró el valor del %(currency)s en la página del BCV.")
                % {"currency": currency_code},
                "rate": None,
                "date": None,
            }

        rate_number = float(bcv_value)
        _action, message, status = self._persist_bcv_rate(
            company, currency, rate_number, rate_date, currency_code, unit_code
        )
        return {
            "status": status,
            "currency": currency_code,
            "message": message,
            "rate": rate_number,
            "date": rate_date,
        }

    def _validate_bcv_company_currency(self, company: "models.Model") -> "models.Model":
        """Return the active VEF currency or raise ``UserError``."""
        if company.currency_id.name != _BASE_CURRENCY:
            raise UserError(_("La moneda base de la compañía debe ser USD para usar la tasa BCV."))

        vef = self._get_bcv_currency(_VEF_CURRENCY)
        if not vef:
            raise UserError(_("No se encontró la moneda VEF."))
        if not vef.active:
            raise UserError(
                _("La moneda VEF está inactiva. Actívala antes de actualizar la tasa BCV.")
            )
        return vef

    def _get_bcv_currency(self, code: str) -> "models.Model | None":
        """Return the currency with ISO code ``code``, including inactive ones."""
        return (
            self.env["res.currency"]
            .with_context(active_test=False)
            .search([("name", "=", code)], limit=1)
        )

    def _persist_bcv_rate(
        self,
        company: "models.Model",
        currency: "models.Model",
        rate_value: float,
        rate_date: date,
        currency_code: str,
        unit_code: str,
    ) -> tuple[str, str, str]:
        """Create or update the BCV rate, skipping manual rate overrides.

        Returns the performed action, user message and status so the
        caller can aggregate the results per currency.
        """
        Rate = self.sudo()
        domain = [
            ("name", "=", rate_date),
            ("currency_id", "=", currency.id),
            ("company_id", "in", [False, company.root_id.id]),
        ]
        manual_rate = Rate.search(domain + [("source", "=", "manual")], limit=1)
        if manual_rate:
            message = self._build_bcv_message(
                _ACTION_SKIPPED, currency_code, unit_code, rate_value, rate_date
            )
            return _ACTION_SKIPPED, message, _STATUS_WARNING

        existing = Rate.search(domain, order="company_id desc, id desc", limit=1)
        vals = {
            "company_rate": rate_value,
            "source": "bcv",
        }
        if existing:
            existing.write(vals)
            action = _ACTION_UPDATED
        else:
            vals.update(
                {
                    "name": rate_date,
                    "currency_id": currency.id,
                    "company_id": company.root_id.id,
                }
            )
            Rate.create(vals)
            action = _ACTION_CREATED

        message = self._build_bcv_message(action, currency_code, unit_code, rate_value, rate_date)
        return action, message, _STATUS_SUCCESS

    def _build_bcv_message(
        self,
        action: str,
        currency_code: str,
        unit_code: str,
        rate_value: Decimal | float,
        rate_date: date,
    ) -> str:
        """Build the user-facing message for a BCV rate operation."""
        date_label = rate_date.strftime(_DATE_FORMAT)
        rate_label = _format_rate(rate_value)
        if action == _ACTION_SKIPPED:
            return _(
                "Ya existe una tasa manual para %(currency)s del %(date)s. "
                "No se modificó. La tasa BCV consultada fue %(rate)s."
            ) % {
                "currency": currency_code,
                "date": date_label,
                "rate": rate_label,
            }
        return _(
            "Tasa BCV %(currency)s %(action)s: 1 %(unit)s = %(rate)s %(quote)s (%(date)s)."
        ) % {
            "currency": currency_code,
            "action": action,
            "unit": unit_code,
            "rate": rate_label,
            "date": date_label,
            "quote": _VEF_CURRENCY,
        }

    @api.model
    def _set_bcv_status(
        self,
        company: "models.Model",
        status: str,
        message: str,
        rate: float | None = None,
        rate_date: date | None = None,
    ) -> None:
        """Store the last BCV synchronization status on the company."""
        vals = {
            "currency_rate_bcv_last_sync": fields.Datetime.now(),
            "currency_rate_bcv_last_status": status,
            "currency_rate_bcv_last_message": message,
        }
        if rate is not None:
            vals["currency_rate_bcv_last_rate"] = rate
            vals["currency_rate_bcv_last_rate_date"] = rate_date
        company.sudo().write(vals)


def _format_rate(value: Decimal | float) -> str:
    """Format a rate with six decimals, trimming trailing zeros."""
    return f"{value:.{_RATE_DECIMALS}f}".rstrip("0").rstrip(".")
