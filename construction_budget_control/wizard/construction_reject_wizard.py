from odoo import _, fields, models
from odoo.exceptions import UserError

ALLOWED_MODELS = ("construction.project", "construction.rfq", "construction.po", "construction.payment.request")


class ConstructionRejectWizard(models.TransientModel):
    _name = "construction.reject.wizard"
    _description = "Construction Rejection Reason"

    res_model = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    reason = fields.Text(required=True)

    def action_confirm(self):
        self.ensure_one()
        if self.res_model not in ALLOWED_MODELS:
            raise UserError(_("Invalid document."))
        if not (self.reason or "").strip():
            raise UserError(_("Please enter a rejection reason."))
        record = self.env[self.res_model].browse(self.res_id).exists()
        if not record:
            raise UserError(_("The document no longer exists."))
        record._do_reject(self.reason.strip())
        return {"type": "ir.actions.act_window_close"}
