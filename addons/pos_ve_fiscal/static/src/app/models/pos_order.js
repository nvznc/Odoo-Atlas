import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { patch } from "@web/core/utils/patch";

patch(PosOrder.prototype, {
    // uiState is not initialized yet while setup() runs (initState() is
    // called afterwards), so the fiscal state is read lazily from uiState
    // with a fallback to the persisted order fields.

    get veFiscalOutput() {
        return (
            this.uiState?.veFiscalOutput ||
            this.raw?.ve_fiscal_output ||
            this.ve_fiscal_output ||
            false
        );
    },

    setVeFiscalOutput(output) {
        this.assertEditable();
        this.uiState.veFiscalOutput = output || false;
        this._markDirty();
    },

    get veFiscalStatus() {
        return (
            this.uiState?.veFiscalResult?.state ||
            this.raw?.ve_fiscal_status ||
            "not_requested"
        );
    },

    get veFiscalNumber() {
        return (
            this.uiState?.veFiscalResult?.fiscal_number ||
            this.raw?.ve_fiscal_number ||
            ""
        );
    },

    get veFiscalError() {
        return this.uiState?.veFiscalResult?.error || "";
    },

    get veFiscalSimulation() {
        return Boolean(this.uiState?.veFiscalResult?.simulation);
    },

    get veFiscalSafeToRetry() {
        return Boolean(this.uiState?.veFiscalResult?.safe_to_retry);
    },

    setVeFiscalResult(result) {
        this.uiState.veFiscalResult = result || false;
        this._markDirty();
    },

    serializeForORM(opts = {}) {
        const data = super.serializeForORM(...arguments);
        data.ve_fiscal_output = this.veFiscalOutput || false;
        return data;
    },
});

