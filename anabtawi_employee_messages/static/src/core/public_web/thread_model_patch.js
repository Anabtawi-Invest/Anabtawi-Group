/** @odoo-module **/

import { fields } from "@mail/core/common/record";
import { Thread } from "@mail/core/common/thread_model";
import { patch } from "@web/core/utils/patch";

function isEmployeeHrThread(thread) {
    const type = thread.channel?.channel_type ?? thread.channel_type;
    return type === "employee_hr";
}

patch(Thread.prototype, {
    setup() {
        super.setup(...arguments);
        this.appAsEmployeeHr = fields.One("DiscussApp", {
            compute() {
                return isEmployeeHrThread(this) ? this.store.discuss : null;
            },
        });
    },

    _computeDiscussAppCategory() {
        if (isEmployeeHrThread(this)) {
            return this.store.discuss.employeeHrCategory;
        }
        return super._computeDiscussAppCategory();
    },

    get isChatChannel() {
        return isEmployeeHrThread(this) || super.isChatChannel;
    },

    get hasMemberList() {
        return isEmployeeHrThread(this) || super.hasMemberList;
    },
});
