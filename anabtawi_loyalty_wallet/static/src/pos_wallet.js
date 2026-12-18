import { PosStore } from "@point_of_sale/app/services/pos_store";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

patch(PosStore.prototype, {
    async activateCode(code) {
        const order = this.getOrder();
        if (!order || !code.startsWith("044")) {
            return super.activateCode(...arguments);
        }
        const [card] = await this.data.call("loyalty.card", "search_read", [
            [["code", "=", code], ["program_type", "=", "loyalty"],
             ["program_id.an_wallet_enabled", "=", true]], ["partner_id"],
        ], { limit: 1, load: false });
        const partnerId = card?.partner_id;
        if (!partnerId) {
            return super.activateCode(...arguments);
        }
        let customer = this.models["res.partner"].get(partnerId);
        if (!customer) {
            [customer] = await this.data.read("res.partner", [partnerId]);
        }
        if (!customer || this.getOrder() !== order) {
            return _t("Please scan the loyalty card again on the current order.");
        }
        if (order.getHasRefundLines() && order.getPartner()?.id !== partnerId) {
            return _t("The customer cannot be changed on a refund.");
        }
        this.setPartnerToCurrentOrder(customer);
        await this.updateRewards();
        return true;
    },
});
