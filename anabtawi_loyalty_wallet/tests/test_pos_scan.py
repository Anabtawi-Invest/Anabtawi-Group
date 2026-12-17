from odoo import Command
from odoo.tests import HttpCase, tagged, new_test_user


@tagged("post_install", "-at_install")
class TestWalletScan(HttpCase):
    def test_registered_wallet_scan(self):
        shop = self.env["pos.config"].sudo().search(
            [("payment_method_ids", "!=", False)], limit=1)
        if not shop:
            self.skipTest("A configured local point of sale is required.")
        company = shop.company_id
        cashier = new_test_user(self.env, login="wallet_scan_test",
            groups="base.group_user,point_of_sale.group_pos_user,stock.group_stock_user",
            context={"no_reset_password": True},
            company_id=company.id, company_ids=[Command.set(company.ids)])
        config = self.env["pos.config"].with_company(company).create({
            "name": "Wallet scan test", "module_pos_hr": False,
        })
        self.env["loyalty.program"].sudo().search([("an_wallet_enabled", "=", True)]).an_wallet_enabled = False
        customer = self.env["res.partner"].create({
            "name": "AAA Test Partner", "phone": "+12025550144",
        })
        program = self.env["loyalty.program"].with_company(company).create({
            "name": "Wallet scan test", "program_type": "loyalty",
            "an_wallet_enabled": True, "pos_ok": True,
            "reward_ids": [Command.create({"discount": 5, "required_points": 500})],
        })
        self.env["loyalty.card"].create({
            "partner_id": customer.id, "program_id": program.id, "code": "0444-e050-4548",
        })
        self.assertEqual(customer.with_user(cashier)._wallet_card().code, "0444-e050-4548")
        config.with_user(cashier).open_ui()
        self.start_tour(f"/pos/ui/{config.id}", "test_scan_loyalty_card_select_customer",
                        login=cashier.login)

