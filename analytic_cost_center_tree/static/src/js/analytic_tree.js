/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class AnalyticCostCenterTree extends Component {
    static template = "analytic_cost_center_tree.Tree";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.state = useState({
            loading: true,
            error: "",
            companies: [],
            companyId: false,
            dateFrom: "",
            dateTo: "",
            includeArchived: true,
            search: "",
            currency: { symbol: "", position: "after", decimals: 3 },
            counts: { plans: 0, accounts: 0 },
            rows: [],
            expanded: {},
        });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.error = "";
        try {
            const data = await this.orm.call("analytic.cost.center.tree", "get_tree", [], {
                company_id: this.state.companyId || false,
                date_from: this.state.dateFrom || false,
                date_to: this.state.dateTo || false,
                include_archived: this.state.includeArchived,
            });
            this.state.companies = data.companies || [];
            this.state.companyId = data.company_id;
            this.state.currency = data.currency || this.state.currency;
            this.state.counts = data.counts || { plans: 0, accounts: 0 };
            this.state.rows = data.rows || [];
            this.state.expanded = {};
        } catch (error) {
            this.state.rows = [];
            this.state.counts = { plans: 0, accounts: 0 };
            this.state.error = error?.data?.message || error?.message || "Could not load the analytic tree.";
        } finally {
            this.state.loading = false;
        }
    }

    onCompanyChange(ev) {
        this.state.companyId = Number(ev.target.value);
        this.load();
    }

    onDateFrom(ev) {
        this.state.dateFrom = ev.target.value;
    }

    onDateTo(ev) {
        this.state.dateTo = ev.target.value;
    }

    onArchived(ev) {
        this.state.includeArchived = ev.target.checked;
        this.load();
    }

    onSearch(ev) {
        this.state.search = ev.target.value;
    }

    onRowClick(row) {
        if (row.has_children && !this.state.search.trim()) {
            this.toggle(row);
        }
    }

    toggle(row) {
        const expanded = Object.assign({}, this.state.expanded);
        if (expanded[row.key]) {
            delete expanded[row.key];
        } else {
            expanded[row.key] = true;
        }
        this.state.expanded = expanded;
    }

    expandAll() {
        const expanded = {};
        for (const row of this.state.rows) {
            if (row.has_children) {
                expanded[row.key] = true;
            }
        }
        this.state.expanded = expanded;
    }

    collapseAll() {
        this.state.expanded = {};
    }

    isOpen(row) {
        if (this.state.search.trim()) {
            return true;
        }
        return !!this.state.expanded[row.key];
    }

    formatAmount(value) {
        const decimals = Number.isInteger(this.state.currency.decimals) ? this.state.currency.decimals : 3;
        const formatted = Number(value || 0).toLocaleString(undefined, {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
        });
        const symbol = this.state.currency.symbol || "";
        if (!symbol) {
            return formatted;
        }
        return this.state.currency.position === "before" ? `${symbol}\u00a0${formatted}` : `${formatted}\u00a0${symbol}`;
    }

    formatCount(value) {
        return Number(value || 0).toLocaleString();
    }

    get visibleRows() {
        const rows = this.state.rows;
        const query = (this.state.search || "").trim().toLowerCase();
        const children = { "": [] };
        for (const row of rows) {
            const parent = row.parent_key || "";
            if (!children[parent]) {
                children[parent] = [];
            }
            children[parent].push(row);
        }

        const matches = (row) => {
            const blob = `${row.name || ""} ${row.code || ""} ${row.record_id}`.toLowerCase();
            return blob.includes(query);
        };
        const keep = {};
        const retain = (row) => {
            if (keep[row.key] !== undefined) {
                return keep[row.key];
            }
            let visible = !query || matches(row);
            for (const child of children[row.key] || []) {
                if (retain(child)) {
                    visible = true;
                }
            }
            keep[row.key] = visible;
            return visible;
        };
        for (const row of children[""]) {
            retain(row);
        }

        const out = [];
        const walk = (parent, depth, force) => {
            for (const row of children[parent] || []) {
                const selfMatch = !!query && matches(row);
                if (query && !force && !keep[row.key]) {
                    continue;
                }
                out.push(Object.assign({}, row, { depth }));
                if (!row.has_children) {
                    continue;
                }
                const open = query
                    ? force || selfMatch || !!keep[row.key]
                    : !!this.state.expanded[row.key];
                if (open) {
                    walk(row.key, depth + 1, force || selfMatch);
                }
            }
        };
        walk("", 0, false);
        return out;
    }
}

registry.category("actions").add("analytic_cost_center_tree", AnalyticCostCenterTree);
