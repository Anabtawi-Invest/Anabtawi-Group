/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const { DateTime } = luxon;

const RING_RADIUS = 52;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

const STATE_STYLES = {
    valid: "success",
    expiring: "warning",
    expired: "danger",
    renewal: "info",
    no_expiry: "secondary",
};

export class ComplianceDashboard extends Component {
    static template = "anabtawi_compliance_documents.ComplianceDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({
            loading: true,
            companyId: 0,
            scope: "all",
            data: null,
        });
        this.todayLabel = DateTime.local().toLocaleString(DateTime.DATE_HUGE);
        this.ringCircumference = RING_CIRCUMFERENCE;
        this.ringRadius = RING_RADIUS;
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.data = await this.orm.call("compliance.document", "get_dashboard_data", [], {
            company_ids: this.state.companyId ? [this.state.companyId] : null,
            scope: this.state.scope,
        });
        this.state.loading = false;
    }

    get data() {
        return this.state.data;
    }

    get expiredCount() {
        return this.data.states.find((s) => s.key === "expired").count;
    }

    get hasCritical() {
        return this.data.critical_week > 0 || this.expiredCount > 0;
    }

    get criticalWeekLabel() {
        return _t("%(count)s document(s) expire within %(days)s days", {
            count: this.data.critical_week,
            days: this.data.critical_days,
        });
    }

    get expiredLabel() {
        return _t("%(count)s already expired", { count: this.expiredCount });
    }

    get alertsTitle() {
        return _t("Alerts Sent (Last %(days)s Days)", { days: this.data.alert_period_days });
    }

    get stateLabels() {
        return Object.fromEntries(this.data.states.map((s) => [s.key, s.label]));
    }

    get scopes() {
        return [
            { key: "all", label: _t("All Documents") },
            { key: "company", label: _t("Company Documents") },
            { key: "employee", label: _t("Employee Documents") },
        ];
    }

    get ratingLabel() {
        return {
            good: _t("Good"),
            fair: _t("Fair"),
            poor: _t("Poor"),
        }[this.data.score.rating];
    }

    get ratingStyle() {
        return { good: "success", fair: "warning", poor: "danger" }[this.data.score.rating];
    }

    get ringDash() {
        const filled = (RING_CIRCUMFERENCE * this.data.score.value) / 100;
        return `${filled} ${RING_CIRCUMFERENCE}`;
    }

    stateStyle(key) {
        return STATE_STYLES[key] || "secondary";
    }

    barWidth(row, key) {
        return row.total ? `${(100 * row.counts[key]) / row.total}%` : "0%";
    }

    onCompanyChange(ev) {
        this.state.companyId = parseInt(ev.target.value) || 0;
        this.load();
    }

    onScopeChange(scope) {
        this.state.scope = scope;
        this.load();
    }

    openDocuments(name, extraDomain = []) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: "compliance.document",
            views: [
                [false, "list"],
                [false, "kanban"],
                [false, "form"],
            ],
            domain: [...this.data.domain, ...extraDomain],
            target: "current",
        });
    }

    openAll() {
        this.openDocuments(_t("Compliance Documents"));
    }

    openState(state) {
        this.openDocuments(state.label, [["state", "=", state.key]]);
    }

    openCritical() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: _t("Critical Documents"),
            res_model: "compliance.document",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            domain: this.data.critical_domain,
            target: "current",
        });
    }

    openCategory(row) {
        this.openDocuments(row.label, [["category", "=", row.key]]);
    }

    openDocument(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "compliance.document",
            res_id: id,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("anabtawi_compliance_dashboard", ComplianceDashboard);
