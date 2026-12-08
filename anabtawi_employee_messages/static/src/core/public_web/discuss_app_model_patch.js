/** @odoo-module **/

import { fields } from "@mail/core/common/record";
import { DiscussApp } from "@mail/core/public_web/discuss_app_model";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(DiscussApp.prototype, {
    setup() {
        super.setup(...arguments);
        this.employeeHrCategory = fields.One("DiscussAppCategory", {
            compute() {
                return {
                    extraClass: "o-mail-DiscussSidebarCategory-employeeHr",
                    hideWhenEmpty: true,
                    icon: "fa fa-id-badge",
                    id: "anabtawi_employee_messages.category_employee_hr",
                    name: _t("Employees Messages"),
                    sequence: 23,
                };
            },
            eager: true,
        });
        this.employeeHrThreads = fields.Many("Thread", { inverse: "appAsEmployeeHr" });
    },
});
