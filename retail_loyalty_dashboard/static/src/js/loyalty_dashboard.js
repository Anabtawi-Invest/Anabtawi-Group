/** @odoo-module **/

import { Component, useState, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class LoyaltyDashboard extends Component {
    static template = "retail_loyalty_dashboard.LoyaltyDashboard";

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");

        const today = new Date();
        const thirtyAgo = new Date(today);
        thirtyAgo.setDate(today.getDate() - 30);

        this.state = useState({
            period: "30d",
            date_from: this._fmtDate(thirtyAgo),
            date_to: this._fmtDate(today),
            branch_ids: [],
            loading: true,
        });

        this.data = useState({
            kpis: {},
            branches: [],
            all_branches: [],
            tiers: [],
            top_rewards: [],
            campaigns: [],
        });

        onWillStart(async () => {
            await this.fetchData();
        });
    }

    _fmtDate(d) {
        const y = d.getFullYear();
        const m = String(d.getMonth() + 1).padStart(2, "0");
        const day = String(d.getDate()).padStart(2, "0");
        return `${y}-${m}-${day}`;
    }

    async setPeriod(period) {
        this.state.period = period;
        const today = new Date();
        const from = new Date(today);
        if (period === "today") {
            // same day
        } else if (period === "7d") {
            from.setDate(today.getDate() - 7);
        } else if (period === "30d") {
            from.setDate(today.getDate() - 30);
        } else if (period === "365d") {
            from.setDate(today.getDate() - 365);
        }
        this.state.date_from = this._fmtDate(from);
        this.state.date_to = this._fmtDate(today);
        await this.fetchData();
    }

    async onBranchChange(ev) {
        const val = ev.target.value;
        this.state.branch_ids = val ? [parseInt(val, 10)] : [];
        await this.fetchData();
    }

    async fetchData() {
        this.state.loading = true;
        try {
            const res = await this.orm.call(
                "retail.loyalty.dashboard",
                "get_dashboard_data",
                [],
                {
                    date_from: this.state.date_from,
                    date_to: this.state.date_to,
                    branch_ids: this.state.branch_ids,
                }
            );
            this.data.kpis = res.kpis || {};
            this.data.branches = res.branches || [];
            this.data.all_branches = res.all_branches || [];
            this.data.tiers = res.tiers || [];
            this.data.top_rewards = res.top_rewards || [];
            this.data.campaigns = res.campaigns || [];
        } finally {
            this.state.loading = false;
        }
    }

    openMembers(filterInactive = false) {
        const domain = [["is_loyalty_member", "=", true]];
        if (filterInactive) {
            const days = this.data.kpis.inactivity_days || 30;
            const d = new Date();
            d.setDate(d.getDate() - days);
            domain.push("|", ["loyalty_last_visit_date", "=", false], ["loyalty_last_visit_date", "<=", d.toISOString().slice(0, 19).replace("T", " ")]);
        }
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: filterInactive ? "Inactive Loyalty Members" : "All Loyalty Members",
            res_model: "res.partner",
            views: [[false, "list"], [false, "form"]],
            domain,
        });
    }

    openLedger() {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: "Loyalty Points Ledger",
            res_model: "retail.loyalty.ledger",
            views: [[false, "list"], [false, "form"]],
        });
    }

    openFeedbackAttention() {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: "Feedback Needing Attention",
            res_model: "retail.loyalty.feedback",
            views: [[false, "list"], [false, "form"]],
            domain: [["needs_attention", "=", true]],
        });
    }
}

registry.category("actions").add("retail_loyalty_dashboard.LoyaltyDashboard", LoyaltyDashboard);
