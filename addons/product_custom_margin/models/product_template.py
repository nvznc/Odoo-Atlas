from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

# Precisión con la que se guarda y se muestra el porcentaje de ganancia.
MARGIN_DIGITS = (16, 2)
# Tolerancia (en puntos porcentuales) para considerar que el precio actual ya
# corresponde a la ganancia indicada y no hay que recalcularlo. Evita que, al
# escribir el precio, la ganancia redondeada vuelva a mover el precio.
MARGIN_TOLERANCE = 0.5 * 10 ** -MARGIN_DIGITS[1]

# Claves de contexto internas que evitan la re-entrada del motor de sincronización.
CTX_SYNC = "product_custom_margin_sync"
# Clave de contexto que usa el módulo de inventario cuando recalcula el costo
# promedio/FIFO de forma automática (recepción, ajuste, valoración...). En ese
# caso el precio de venta NO debe recalcularse solo.
CTX_NO_PRICE_SYNC = "disable_auto_revaluation"


class ProductTemplate(models.Model):
    """Margen financiero del producto y sincronización costo-ganancia-precio."""

    _inherit = "product.template"

    margin_percent = fields.Float(
        string="Ganancia (%)",
        digits=MARGIN_DIGITS,
        default=0.0,
        groups="base.group_user",
        help="Margen de ganancia financiero calculado sobre el precio de venta.\n"
        "Precio de venta = Costo / (1 - Ganancia / 100)\n"
        "Ganancia (%) = (Precio de venta - Costo) / Precio de venta x 100\n\n"
        "Ejemplo: costo 100,00 y ganancia 30 % => 100 / 0,70 = 142,86.\n"
        "Si escribe el precio de venta, la ganancia se recalcula sola.",
    )

    # ------------------------------------------------------------------
    # Cálculos de matemática financiera
    # ------------------------------------------------------------------
    @api.model
    def _price_from_margin(self, cost, margin_percent):
        """Devuelve el precio de venta para un costo y una ganancia dados.

        Precio = Costo / (1 - Ganancia / 100)

        Devuelve ``None`` cuando la ganancia es 100 % o más: en ese caso el
        precio tiende a infinito y la fórmula no tiene solución.
        """
        rate = (margin_percent or 0.0) / 100.0
        if rate >= 1.0:
            return None
        return (cost or 0.0) / (1.0 - rate)

    @api.model
    def _margin_from_price(self, cost, price):
        """Devuelve la ganancia (%) para un costo y un precio de venta dados.

        Ganancia = (Precio - Costo) / Precio x 100

        Devuelve ``None`` cuando el precio es cero.
        """
        if not price:
            return None
        return (price - (cost or 0.0)) / price * 100.0

    @api.model
    def _round_price(self, price, currency=None):
        """Redondea un precio a la precisión de la moneda (2 decimales en USD)."""
        currency = currency or self.env.company.currency_id
        return currency.round(price)

    @api.model
    def _price_matches_margin(self, cost, margin_percent, price, currency=None):
        """Indica si ``price`` es (redondeado) el precio de esa ganancia.

        Sirve para no recalcular la ganancia cuando el precio solo difiere de
        ``costo / (1 - ganancia / 100)`` por el redondeo de la moneda. Así, si
        se escribe 25 % y el precio queda en 26,67, la ganancia sigue siendo
        25,00 % y no 25,01 %.
        """
        expected = self._price_from_margin(cost, margin_percent)
        if expected is None:
            return False
        currency = currency or self.env.company.currency_id
        return currency.compare_amounts(expected, price) == 0

    # ------------------------------------------------------------------
    # Onchange: resultado inmediato en el formulario
    # ------------------------------------------------------------------
    @api.onchange("standard_price")
    def _onchange_cost_custom_margin(self):
        """Al escribir el costo se recalcula el precio con la ganancia actual."""
        for record in self:
            if record.standard_price <= 0:
                continue
            price = record._price_from_margin(record.standard_price, record.margin_percent)
            if price is not None:
                record.list_price = record._round_price(price, record.currency_id)

    @api.onchange("margin_percent")
    def _onchange_margin_custom_margin(self):
        """Al escribir la ganancia se recalcula el precio de venta."""
        warning = False
        for record in self:
            if record.standard_price <= 0:
                continue
            price = record._price_from_margin(record.standard_price, record.margin_percent)
            if price is None:
                warning = True
                continue
            current_margin = record._margin_from_price(record.standard_price, record.list_price)
            if (
                current_margin is not None
                and abs(current_margin - record.margin_percent) <= MARGIN_TOLERANCE
            ):
                # El precio actual ya corresponde a esta ganancia (solo difiere
                # por el redondeo): no se toca el precio que escribió el usuario.
                continue
            record.list_price = record._round_price(price, record.currency_id)
        if warning:
            return {
                "warning": {
                    "title": _("Ganancia no válida"),
                    "message": _(
                        "La ganancia debe ser menor a 100 % para poder calcular el precio de venta."
                    ),
                },
            }
        return None

    @api.onchange("list_price")
    def _onchange_price_custom_margin(self):
        """Al escribir el precio de venta se recalcula la ganancia."""
        for record in self:
            if record.standard_price <= 0:
                # Sin costo no se puede hablar de margen.
                continue
            if record._price_matches_margin(
                record.standard_price,
                record.margin_percent,
                record.list_price,
                record.currency_id,
            ):
                # El precio es el calculado con la ganancia actual (redondeado):
                # se respeta la ganancia que se escribió.
                continue
            margin = record._margin_from_price(record.standard_price, record.list_price)
            if margin is not None:
                record.margin_percent = margin

    # ------------------------------------------------------------------
    # create / write: la sincronización se guarda en la base de datos
    # ------------------------------------------------------------------
    @api.model
    def _init_margin_percent(self):
        """Inicializa la ganancia de los productos que ya existían.

        Sin esto, todos los productos quedarían con ganancia 0 y el primer
        cambio de costo pondría el precio igual al costo. Se calcula la
        ganancia real a partir del costo y del precio de venta actuales, sin
        tocar los precios.
        """
        products = self.with_context(active_test=False).search(
            [
                ("standard_price", ">", 0),
                ("list_price", ">", 0),
            ]
        )
        for product in products:
            # Con varias variantes el costo no es único en la plantilla: no se
            # debe interpretar como costo cero (eso daría una ganancia del 100 %).
            if len(product.product_variant_ids) != 1:
                continue
            margin = product._margin_from_price(product.standard_price, product.list_price)
            if margin is None:
                continue
            product.with_context(**{CTX_SYNC: True}).write({"margin_percent": margin})

    @api.model_create_multi
    def create(self, vals_list):
        """Crea productos completando la ganancia o el precio según corresponda."""
        vals_list = [self._margin_create_vals(vals) for vals in vals_list]
        records = super(ProductTemplate, self.with_context(**{CTX_SYNC: True})).create(vals_list)
        # Importante: no devolver el contexto interno a quien creó el producto,
        # de lo contrario sus escrituras posteriores quedarían sin sincronizar.
        return records.with_env(self.env)

    def write(self, vals):
        """Sincroniza precio y ganancia cuando cambia costo, precio o ganancia."""
        if self.env.context.get(CTX_SYNC) or not self:
            return super().write(vals)
        if self.env.context.get(CTX_NO_PRICE_SYNC):
            return super().write(vals)
        if not ({"standard_price", "margin_percent", "list_price"} & set(vals)):
            return super().write(vals)
        if len(self) > 1:
            # Edición masiva: cada producto tiene su propio costo y su propia ganancia.
            for record in self:
                record.write(vals)
            return True
        if len(self.product_variant_ids) != 1:
            # En productos con varias variantes el costo de la plantilla no es
            # único; no se usa para mover el precio de venta.
            return super().write(vals)
        sync_vals = self._margin_sync_vals(vals)
        if sync_vals:
            vals = dict(vals, **sync_vals)
        return super(ProductTemplate, self.with_context(**{CTX_SYNC: True})).write(vals)

    @api.model
    def _margin_create_vals(self, vals):
        """Completa los valores de un producto nuevo (precio o ganancia)."""
        if self.env.context.get(CTX_SYNC):
            return vals
        vals = dict(vals)
        company = (
            self.env["res.company"].browse(vals["company_id"])
            if vals.get("company_id")
            else self.env.company
        )
        if "list_price" in vals:
            # Precio informado de forma explícita: manda el precio.
            cost = vals.get("standard_price") or 0.0
            if cost <= 0:
                return vals
            if "margin_percent" in vals and self._price_matches_margin(
                cost,
                vals["margin_percent"],
                vals["list_price"],
                company.currency_id,
            ):
                # Precio y ganancia coherentes (precio ya redondeado): se respetan.
                return vals
            margin = self._margin_from_price(cost, vals["list_price"])
            if margin is not None:
                vals["margin_percent"] = margin
            return vals
        if "standard_price" in vals or "margin_percent" in vals:
            cost = vals.get("standard_price") or 0.0
            if cost <= 0:
                # Sin costo no hay precio que calcular.
                return vals
            margin = vals.get("margin_percent") or 0.0
            price = self._price_from_margin(cost, margin)
            if price is None:
                raise ValidationError(
                    _("La ganancia debe ser menor a 100 % para poder calcular el precio de venta.")
                )
            vals["list_price"] = self._round_price(price, company.currency_id)
        return vals

    def _margin_sync_vals(self, vals):
        """Calcula el valor que falta (precio o ganancia) según lo que se escribió."""
        self.ensure_one()
        cost = vals.get("standard_price", self.standard_price) or 0.0
        margin = vals.get("margin_percent", self.margin_percent) or 0.0
        if "list_price" in vals:
            # Se escribió el precio de venta.
            if cost <= 0:
                # Sin costo no se puede calcular una ganancia real (daría 100 %).
                return {}
            if "margin_percent" in vals and self._price_matches_margin(
                cost,
                vals["margin_percent"],
                vals["list_price"],
                self.currency_id,
            ):
                # Precio y ganancia coherentes (precio ya redondeado): se respetan
                # ambos, para no "corregir" 25 % a 25,01 %.
                return {}
            if "margin_percent" not in vals and self._price_matches_margin(
                cost,
                self.margin_percent,
                vals["list_price"],
                self.currency_id,
            ):
                # El precio nuevo coincide (redondeado) con la ganancia actual:
                # conservarla evita que el redondeo la degrade (25,00 -> 24,99).
                return {}
            new_margin = self._margin_from_price(cost, vals["list_price"])
            if new_margin is None:
                return {}
            return {"margin_percent": new_margin}
        # Se escribió el costo o la ganancia: se recalcula el precio.
        if cost <= 0:
            # Sin costo no hay precio que calcular (no se borra el precio actual).
            return {}
        new_price = self._price_from_margin(cost, margin)
        if new_price is None:
            if "margin_percent" in vals:
                raise ValidationError(
                    _("La ganancia debe ser menor a 100 % para poder calcular el precio de venta.")
                )
            return {}
        return {"list_price": self._round_price(new_price, self.currency_id)}
