"""Check the ER diagram upgrade against a disposable database with existing trades.

Runs against MySQL 8.4 via the same CLI options as verify_wallet.py. All fixtures,
including admin accounts, are created only in the random verification database.
"""

from __future__ import annotations

from verify_wallet import WALLET_SCRIPTS, WalletVerifier, run_suite


SCHEMA = "005_marketplace_schema.sql"
LOGIC = "006_marketplace_logic.sql"
STUDENT = "007_student_verification.sql"
MESSAGES = "008_order_messages.sql"
EXTENSIONS = ("009_market_fields.sql", "010_inbox.sql", "011_protection.sql",
              "012_management.sql", "013_negotiated_purchase.sql", "014_campus.sql",
              "015_fulfillment.sql", "016_reports.sql", "017_notifications.sql")
CHECK = "check_marketplace.sql"


class MarketplaceVerifier(WalletVerifier):
    def verify(self, scripts: dict[str, str]) -> None:
        for filename in WALLET_SCRIPTS[:2]:
            self.sql(scripts[filename])
        self.check_version(scripts, "NEED_003")
        self.sql(scripts[WALLET_SCRIPTS[2]])
        self.check_version(scripts, "NEED_004")
        self.rejects("Missing wallet routines stop the upgrade", scripts[SCHEMA])
        self.equals("Preflight failure leaves all three old tables intact", """
            SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
              AND (table_name,column_name) IN (('wallets','opened_at'),('products','listing_tag'),
                                              ('orders','product_tag_snapshot'));
        """, "0")
        # Batch mode stops at SIGNAL before it can run the script's own cleanup.
        self.sql("DROP PROCEDURE IF EXISTS _cm_migrate_005_marketplace;")
        self.sql(scripts[WALLET_SCRIPTS[3]])
        self.check_version(scripts, "BASELINE")
        # Simulate a teammate's unrelated column. Do not modify or adopt it.
        self.sql("ALTER TABLE products ADD COLUMN listing_tag INT;")
        self.check_version(scripts, "CHECK_REQUIRED")
        self.rejects("Same-name column conflict stops the upgrade", scripts[SCHEMA])
        self.equals("The teammate's column is unchanged", """
            SELECT column_type FROM information_schema.columns
            WHERE table_schema=DATABASE() AND table_name='products' AND column_name='listing_tag';
        """, "int")
        self.sql("ALTER TABLE products DROP COLUMN listing_tag;")
        for uid in range(1, 5):
            self.user(uid, admin=uid == 1)
        self.top_up(3, "100", "initial")
        self.product(101, price="10")
        self.product(102, price="20")
        # The old schema permits stray reviews on cancelled orders. Preserve
        # that history, but keep it out of the seller's displayed average.
        self.sql("""
            INSERT INTO orders(product_id,buyer_id,deal_price,product_title,status,cancelled_at)
            VALUES (101,4,10,'Test item 101','cancelled',CURRENT_TIMESTAMP);
            INSERT INTO reviews(order_id,rating,content) VALUES (LAST_INSERT_ID(),1,'Old invalid rating');
        """)
        old, _, _ = self.payment_result("CALL sp_purchase_product(3,101,10,'before-upgrade');")

        self.upgrade(scripts, first_run=True)
        self.equals("Old wallets have unknown opening times", """
            SELECT COUNT(*) FROM wallets WHERE opened_at IS NULL;
        """, "4")
        self.user(5)
        self.test_verification(scripts)
        self.equals("New accounts receive a timestamped zero-balance wallet", """
            SELECT COUNT(*) FROM wallets WHERE user_id=5 AND opened_at IS NOT NULL
              AND available_balance=0 AND frozen_balance=0;
        """, "1")
        self.check("Migration keeps the old hold and available balance", self.wallet(3) == "90.00:10.00")
        self.equals("Ledger links the hold to its order and leaves credit unlinked", f"""
            SELECT CONCAT(COUNT(*),':',SUM(order_id IS NULL),':',SUM(order_id={old}))
            FROM v_wallet_ledger;
        """, "2:1:1")
        self.payment_result(f"CALL sp_cancel_order(2,{old});")
        self.check("Cancelling a pre-upgrade reservation still releases the hold",
                   self.wallet(3) == "100.00:0.00")
        self.rejects("Cancelled orders cannot be reviewed", f"CALL sp_review_order(3,{old},4,'Cancelled');")
        self.sql("UPDATE products SET listing_tag='教材 A' WHERE product_id=101;")
        self.equals("An edited product does not backfill a historical order", f"""
            SELECT COUNT(*) FROM orders WHERE order_id={old} AND product_tag_snapshot IS NULL
              AND product_title='Test item 101' AND deal_price=10;
        """, "1")

        trade, _, _ = self.payment_result("CALL sp_purchase_product(3,102,20,'untagged-item');")
        self.payment_result(f"CALL sp_complete_order(3,{trade});")
        self.equals("An untagged item can still be bought and settled", f"""
            SELECT COUNT(*) FROM orders WHERE order_id={trade} AND product_tag_snapshot IS NULL
              AND status='completed';
        """, "1")
        self.equals("Old review is preserved", "SELECT COUNT(*) FROM reviews WHERE rating=1;", "1")
        self.equals("Cancelled-order reviews do not give an unrated seller a score", """
            SELECT COUNT(*) FROM v_seller_ratings WHERE seller_id=2 AND star_rating IS NULL AND review_count=0;
        """, "1")
        review_id = self.sql(f"CALL sp_review_order(3,{trade},4,'Good');")
        self.equals("Review procedure returns the new review ID",
                    f"SELECT review_id FROM reviews WHERE order_id={trade};", review_id)
        self.test_tagged_order()
        self.test_messages(scripts)
        self.test_reconciliation()
        before = self.full_snapshot()
        self.upgrade(scripts)
        self.check("Replaying 005-017 preserves existing tables' rows", self.full_snapshot() == before)
        self.equals("Seller rating remains usable after replay", """
            SELECT COUNT(*) FROM v_seller_ratings WHERE seller_id=2 AND star_rating=4.50 AND review_count=2;
        """, "1")

    def check_version(self, scripts: dict[str, str], expected: str) -> None:
        state = self.sql(scripts[CHECK]).rsplit("\n", 1)[-1].split("\t", 1)[0]
        self.check(f"Read-only schema check reports {expected}", state == expected, f"got {state!r}")

    def upgrade(self, scripts: dict[str, str], *, first_run: bool = False) -> None:
        self.sql(scripts[SCHEMA])
        if first_run:
            self.check_version(scripts, "NEED_006")
            self.rejects("007 refuses a database without 006", scripts[STUDENT])
        self.sql(scripts[LOGIC])
        if first_run:
            self.check_version(scripts, "NEED_007")
            self.sql("ALTER TABLE users ADD COLUMN student_id INT;")
            self.check_version(scripts, "CHECK_REQUIRED")
            self.rejects("007 preserves unrelated same-name columns", scripts[STUDENT])
            self.equals("007 did not replace a teammate's column", """
                SELECT column_type FROM information_schema.columns
                WHERE table_schema=DATABASE() AND table_name='users' AND column_name='student_id';
            """, "int")
            self.sql("ALTER TABLE users DROP COLUMN student_id;")
        self.sql(scripts[STUDENT])
        if first_run:
            self.check_version(scripts, "NEED_008")
            self.sql("CREATE TABLE order_messages (message_id INT PRIMARY KEY);")
            self.check_version(scripts, "CHECK_REQUIRED")
            self.sql("DROP TABLE order_messages;")
        self.sql(scripts[MESSAGES])
        for number, filename in enumerate(EXTENSIONS, start=9):
            if first_run:
                self.check_version(scripts, f"NEED_{number:03}")
            self.sql(scripts[filename])
            if first_run and number == 14:
                # Simulate interruption between DROP TRIGGER and CREATE TRIGGER in 014.
                self.sql("DROP TRIGGER trg_orders_capture_delivery;")
                self.check_version(scripts, "NEED_014")
                self.sql(scripts[filename])
        self.check_version(scripts, "READY")
        self.equals("Twenty base tables, two views, five procedures and twenty-six triggers", """
            SELECT CONCAT(
               (SELECT COUNT(*) FROM information_schema.tables
                WHERE table_schema=DATABASE() AND table_type='BASE TABLE'),':',
               (SELECT COUNT(*) FROM information_schema.views WHERE table_schema=DATABASE()),':',
               (SELECT COUNT(*) FROM information_schema.routines
                WHERE routine_schema=DATABASE() AND routine_type='PROCEDURE'),':',
               (SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema=DATABASE()));
        """, "20:2:5:26")

    def test_verification(self, scripts: dict[str, str]) -> None:
        self.equals("Existing and new users start unverified without reserved identities", """
            SELECT COUNT(*) FROM users WHERE is_verified=0 AND verified_at IS NULL
              AND verification_method IS NULL AND school_email IS NULL AND student_id IS NULL;
        """, "5")
        self.equals("Migration preserves the admin role", "SELECT role FROM users WHERE user_id=1;", "admin")
        verified = "is_verified=1, verified_at=CURRENT_TIMESTAMP"
        email = f"{verified}, verification_method='email', school_email='demo@example.edu'"
        sso = f"{verified}, verification_method='sso', student_id='000123'"
        for label, fields in (
            ("Flag alone", "is_verified=1"),
            ("Out-of-range Boolean", "is_verified=2"),
            ("Unverified address", "school_email='a@example.edu'"),
            ("Missing method", f"{verified}, school_email='a@example.edu'"),
            ("Missing timestamp", "is_verified=1, verification_method='sso', student_id='123'"),
            ("Missing address", f"{verified}, verification_method='email'"),
            ("Invalid address", email.replace("demo@example.edu", "bad address")),
            ("Email alone cannot certify a student ID", f"{email}, student_id='001'"),
            ("Missing student ID", f"{verified}, verification_method='sso'"),
            ("Whitespace student ID", sso.replace("000123", "  ")),
        ):
            self.rejects(f"Rejected: {label}", f"UPDATE users SET {fields} WHERE user_id=3;", (3819,))
        self.sql(f"UPDATE users SET {email} WHERE user_id=3; UPDATE users SET {sso} WHERE user_id=2;")
        self.equals("Email and SSO bindings preserve the method and leading zeroes", """
            SELECT GROUP_CONCAT(CONCAT(verification_method,':',COALESCE(student_id,school_email))
                                ORDER BY user_id)
              FROM users WHERE is_verified=1;
        """, "sso:000123,email:demo@example.edu")
        self.rejects("An email cannot bind to two accounts",
                     f"UPDATE users SET {email.replace('demo@','DEMO@')} WHERE user_id=4;", (1062,))
        self.rejects("A student ID cannot bind to two accounts",
                     f"UPDATE users SET {sso} WHERE user_id=4;", (1062,))
        self.sql("ALTER TABLE users DROP INDEX uk_users_school_email;")
        self.check_version(scripts, "CHECK_REQUIRED")
        self.sql("ALTER TABLE users ADD UNIQUE KEY uk_users_school_email (school_email);")
        self.check_version(scripts, "READY")

    def full_snapshot(self) -> str:
        return self.snapshot() + self.sql("""
            SELECT * FROM users ORDER BY user_id;
            SELECT * FROM categories ORDER BY category_id;
            SELECT * FROM product_images ORDER BY image_id;
            SELECT * FROM favorites ORDER BY user_id,product_id;
            SELECT * FROM reviews ORDER BY review_id;
            SELECT * FROM order_messages ORDER BY message_id;
            SELECT * FROM inquiry_threads ORDER BY thread_id;
            SELECT * FROM product_offers ORDER BY offer_id;
            SELECT * FROM inquiry_messages ORDER BY message_id;
            SELECT * FROM order_message_reads ORDER BY order_id,user_id;
            SELECT * FROM order_disputes ORDER BY dispute_id;
            SELECT * FROM product_reports ORDER BY report_id;
            SELECT * FROM admin_actions ORDER BY action_id;
        """)

    def test_messages(self, scripts: dict[str, str]) -> None:
        # Database constraints do not replace API participant/status checks.
        self.product(103, price="1")
        order, _, _ = self.payment_result("CALL sp_purchase_product(3,103,1,'message-order');")
        self.sql(f"""
            INSERT INTO order_messages(order_id,sender_id,content)
            VALUES ({order},3,'明天下午在图书馆门口见'),({order},2,'可以，到了留言。');
        """)
        self.equals("Messages preserve both participants and Chinese content in order", f"""
            SELECT GROUP_CONCAT(CONCAT(sender_id,':',content) ORDER BY message_id SEPARATOR '|')
            FROM order_messages WHERE order_id={order};
        """, "3:明天下午在图书馆门口见|2:可以，到了留言。")
        for text in ("", "   "):
            self.rejects("Blank order messages are rejected", f"""
                INSERT INTO order_messages(order_id,sender_id,content) VALUES ({order},3,'{text}');
            """, (3819,))
        self.rejects("Messages require an existing order", """
            INSERT INTO order_messages(order_id,sender_id,content) VALUES (999999,3,'No order');
        """, (1452,))
        self.rejects("Messages require an existing sender", f"""
            INSERT INTO order_messages(order_id,sender_id,content) VALUES ({order},999999,'No sender');
        """, (1452,))
        self.sql(f"""
            INSERT INTO order_messages(order_id,sender_id,content) VALUES ({order},3,REPEAT('字',500));
        """)
        self.equals("A message can contain exactly 500 characters", f"""
            SELECT COUNT(*) FROM order_messages WHERE order_id={order} AND CHAR_LENGTH(content)=500;
        """, "1")
        self.rejects("Overlong messages are rejected in strict mode", f"""
            SET SESSION sql_mode='STRICT_TRANS_TABLES';
            INSERT INTO order_messages(order_id,sender_id,content) VALUES ({order},3,REPEAT('字',501));
        """, (1406,))
        before = self.full_snapshot()
        self.sql(scripts[MESSAGES])
        self.check("Replaying 008 preserves messages and existing business rows", self.full_snapshot() == before)
        self.sql("ALTER TABLE order_messages ADD KEY tmp_messages_order(order_id);")
        self.sql("ALTER TABLE order_messages DROP INDEX idx_messages_order_id;")
        self.check_version(scripts, "CHECK_REQUIRED")
        self.sql("ALTER TABLE order_messages ADD KEY idx_messages_order_id(order_id,message_id);")
        self.sql("ALTER TABLE order_messages DROP INDEX tmp_messages_order;")
        self.check_version(scripts, "READY")
        self.payment_result(f"CALL sp_cancel_order(3,{order});")
        self.equals("Order cancellation retains message history", f"""
            SELECT COUNT(*) FROM order_messages WHERE order_id={order};
        """, "3")

    def test_tagged_order(self) -> None:
        self.rejects("Blank tags are rejected",
                     "UPDATE products SET listing_tag='   ' WHERE product_id=101;", (3819, 1644))
        order, payment, status = self.payment_result("CALL sp_purchase_product(3,101,10,'tagged-order');")
        self.check("Reserving a tagged item freezes the price",
                   status == "held" and self.wallet(3) == "70.00:10.00")
        self.sql("UPDATE products SET listing_tag='新版教材' WHERE product_id=101;")
        self.equals("Order retains its original tag after the listing changes", f"""
            SELECT product_tag_snapshot FROM orders WHERE order_id={order};
        """, "教材 A")
        self.rejects("Tag snapshot cannot be cleared",
                     f"UPDATE orders SET product_tag_snapshot=NULL WHERE order_id={order};")
        self.rejects("Tag snapshot cannot be edited even by case only",
                     f"UPDATE orders SET product_tag_snapshot='教材 a' WHERE order_id={order};")
        self.rejects("Buyer must receive the order before reviewing",
                     f"CALL sp_review_order(3,{order},5,'Early');")
        self.check("Completion preserves the wallet payment contract",
                   self.payment_result(f"CALL sp_complete_order(3,{order});") == (order, payment, "settled")
                   and self.wallet(2) == "30.00:0.00" and self.wallet(3) == "70.00:0.00")
        self.rejects("Unrelated user cannot review a delivered order",
                     f"CALL sp_review_order(4,{order},5,'Wrong user');")
        self.rejects("Seller cannot review their own sale",
                     f"CALL sp_review_order(2,{order},5,'Self');")
        for rating in ("6", "4.5", "NULL"):
            self.rejects(f"Review procedure rejects invalid rating {rating}",
                         f"CALL sp_review_order(3,{order},{rating},'Invalid');")
        review = f"CALL sp_review_order(3,{order},5,'Very good');"
        self.one_winner("Concurrent reviews count once", [review, review])
        self.equals("Seller score averages both completed-order reviews", """
            SELECT COUNT(*) FROM v_seller_ratings WHERE seller_id=2 AND star_rating=4.50 AND review_count=2;
        """, "1")
        self.equals("Ledger exposes the settled order on its three financial entries", f"""
            SELECT COUNT(*) FROM v_wallet_ledger WHERE order_id={order};
        """, "3")


if __name__ == "__main__":
    raise SystemExit(run_suite(MarketplaceVerifier, WALLET_SCRIPTS + (SCHEMA, LOGIC, STUDENT, MESSAGES, *EXTENSIONS, CHECK),
                               suite="marketplace", description=__doc__))
