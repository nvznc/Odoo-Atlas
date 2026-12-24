import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";

export async function renderThermalReceiptImage(pos, order) {
    try {
        const renderer = pos?.env?.services?.renderer;
        if (!renderer?.toJpeg || !order) {
            return false;
        }
        return await renderer.toJpeg(
            OrderReceipt,
            { order, basic_receipt: false },
            { addClass: "pos-receipt-print p-3" }
        );
    } catch (error) {
        console.warn("No se pudo renderizar el ticket térmico; se usará el formato de texto.", error);
        return false;
    }
}
