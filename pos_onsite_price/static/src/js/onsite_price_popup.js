/** @odoo-module **/

import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";

const SERVICE_TYPE = {
    ON_SITE: "on_site",
    CUTTING: "cutting",
    NONE: "none",
};

export class OnSitePricePopup extends Component {
    static template = "pos_onsite_price.OnSitePricePopup";
    static components = { Dialog };
    static props = {
        close: Function,
        getPayload: Function,
        pos: { type: Object, optional: true },
        previousAnswer: { type: Object, optional: true },
        configuredPrices: { type: Object, optional: true },
    };

    setup() {
        const previous = this.props.previousAnswer || {};
        const previousType = previous.serviceType || null;
        const restoredOverride =
            Boolean(previous.priceOverridden) &&
            (previousType === SERVICE_TYPE.ON_SITE || previousType === SERVICE_TYPE.CUTTING);
        this.state = useState({
            selected: previousType,
            overrideEnabled: restoredOverride,
            otp: "",
            otpVerified: restoredOverride,
            otpChecking: false,
            otpError: "",
            overridePrice: restoredOverride ? String(previous.overridePricePerKilo || "") : "",
            managerEmployeeId: previous.managerEmployeeId || false,
            managerName: previous.managerName || "",
        });
    }

    _isArabicContext() {
        const urlLang = new URLSearchParams(window.location.search).get("lang") || "";
        const htmlLang = document?.documentElement?.lang || "";
        const bodyDir = document?.body ? window.getComputedStyle(document.body).direction : "";
        return urlLang.startsWith("ar") || htmlLang.startsWith("ar") || bodyDir === "rtl";
    }

    _tr(msgid, fallbackArabic) {
        const translated = _t(msgid);
        if (translated === msgid && this._isArabicContext()) {
            return fallbackArabic;
        }
        return translated;
    }

    get popupTitle() {
        return this._tr("Service Type", "نوع الخدمة");
    }

    get popupSubtitle() {
        return this._tr(
            "Choose one option for this order.",
            "اختر خياراً واحداً لهذا الطلب."
        );
    }

    get onSiteLabel() {
        return this._tr("Site Service", "خدمة موقع");
    }

    get cuttingLabel() {
        return this._tr("Cutting Service", "خدمة تقطيع");
    }

    get pledgeLabel() {
        return this._tr("Pledge", "رهن");
    }

    get confirmLabel() {
        return this._tr("Confirm", "تأكيد");
    }

    get cancelLabel() {
        return this._tr("Cancel", "إلغاء");
    }

    get overrideLabel() {
        return this._tr("Override price per kilo", "تعديل السعر للكيلو");
    }

    get otpLabel() {
        return this._tr("Manager OTP", "رمز المدير");
    }

    get verifyLabel() {
        return this._tr("Verify", "تحقق");
    }

    get priceLabel() {
        return this._tr("Price per kilo", "السعر للكيلو");
    }

    get configuredPriceLabel() {
        return this._tr("Configured price per kilo", "السعر المعتمد للكيلو");
    }

    get authorizedLabel() {
        return this._tr("Manager price already authorized for this order.", "تم اعتماد سعر المدير لهذا الطلب.");
    }

    get canOverride() {
        return this.state.selected === SERVICE_TYPE.ON_SITE || this.state.selected === SERVICE_TYPE.CUTTING;
    }

    get configuredPricePerKilo() {
        if (!this.canOverride) {
            return 0;
        }
        const prices = this.props.configuredPrices || {};
        return Number(prices[this.state.selected] || 0);
    }

    get overridePriceNumber() {
        const value = Number(this.state.overridePrice);
        return Number.isFinite(value) ? value : 0;
    }

    get canConfirm() {
        if (!this.state.selected) {
            return false;
        }
        if (!this.canOverride || !this.state.overrideEnabled) {
            return true;
        }
        return this.state.otpVerified && this.overridePriceNumber > 0;
    }

    select(serviceType) {
        this.state.selected = serviceType;
        if (serviceType === SERVICE_TYPE.NONE) {
            this._resetOverride();
        }
    }

    toggleOverride(ev) {
        const enabled = Boolean(ev?.target?.checked);
        this.state.overrideEnabled = enabled;
        if (!enabled) {
            this._resetOverride();
        }
    }

    onOtpInput(ev) {
        this.state.otp = ev.target.value;
        this.state.otpError = "";
        if (this.state.otpVerified && !this.props.previousAnswer?.priceOverridden) {
            this.state.otpVerified = false;
            this.state.overridePrice = "";
            this.state.managerEmployeeId = false;
            this.state.managerName = "";
        }
    }

    onPriceInput(ev) {
        this.state.overridePrice = ev.target.value;
    }

    async verifyOtp() {
        if (!this.state.overrideEnabled || this.state.otpChecking) {
            return;
        }
        const otp = String(this.state.otp || "").trim();
        if (!otp) {
            this.state.otpError = this._tr("OTP is required.", "رمز التحقق مطلوب.");
            return;
        }
        this.state.otpChecking = true;
        this.state.otpError = "";
        try {
            const orm = this.props.pos?.data?.orm || this.props.pos?.env?.services?.orm;
            if (!orm?.call) {
                throw new Error(this._tr("Cannot validate the manager OTP right now.", "تعذر التحقق من رمز المدير الآن."));
            }
            const result = await orm.call(
                "pos.onsite.price.menu",
                "pos_validate_manager_price_override",
                [this.props.pos?.config?.id, otp]
            );
            if (!result?.authorized) {
                this.state.otpVerified = false;
                this.state.otpError = this._tr("Authorization failed.", "فشل التفويض.");
                return;
            }
            this.state.otpVerified = true;
            this.state.managerEmployeeId = result.manager_employee_id || false;
            this.state.managerName = result.manager_name || "";
            if (!this.state.overridePrice && this.configuredPricePerKilo) {
                this.state.overridePrice = String(this.configuredPricePerKilo);
            }
        } catch (error) {
            this.state.otpVerified = false;
            this.state.otpError =
                error?.data?.message ||
                error?.message ||
                this._tr("Authorization failed.", "فشل التفويض.");
        } finally {
            this.state.otpChecking = false;
        }
    }

    async confirm() {
        if (!this.canConfirm) {
            return;
        }
        const priceOverride = this.canOverride && this.state.overrideEnabled;
        if (priceOverride && !this.props.previousAnswer?.priceOverridden) {
            await this.verifyOtp();
            if (!this.state.otpVerified || this.overridePriceNumber <= 0) {
                return;
            }
        }
        this.props.getPayload({
            serviceType: this.state.selected,
            priceOverride,
            overridePricePerKilo: priceOverride ? this.overridePriceNumber : 0,
            configuredPricePerKilo: this.configuredPricePerKilo,
            managerEmployeeId: priceOverride ? this.state.managerEmployeeId : false,
            managerName: priceOverride ? this.state.managerName : "",
        });
        this.props.close();
    }

    cancel() {
        this.props.close();
    }

    _resetOverride() {
        this.state.overrideEnabled = false;
        this.state.otp = "";
        this.state.otpVerified = false;
        this.state.otpChecking = false;
        this.state.otpError = "";
        this.state.overridePrice = "";
        this.state.managerEmployeeId = false;
        this.state.managerName = "";
    }
}
