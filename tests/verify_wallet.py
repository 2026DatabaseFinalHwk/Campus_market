"""Verify simulated-wallet SQL in a new disposable MySQL 8.4 database.

Uses only Python's standard library and mysql.exe. Exercises transactions,
authorization checks, idempotency, ledger reconciliation and independent
concurrent database sessions. Does not read or modify campus_market.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
import getpass
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from threading import Barrier
import uuid


class VerificationError(RuntimeError):
    pass


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str

    @property
    def errors(self) -> list[int]:
        return [int(value) for value in re.findall(r"ERROR\s+(\d+)\s+\(", self.stderr)]

    @property
    def successful(self) -> bool:
        return self.returncode == 0 and not self.errors


class WalletVerifier:
    def __init__(self, command: list[str], database: str):
        self.command = command
        self.database = database
        self.passed = 0

    def run(self, statement: str, *, use_database: bool = True,
            keep_going: bool = False) -> Result:
        prefix = "SET SESSION FOREIGN_KEY_CHECKS = 1;\n"
        if use_database:
            prefix += f"USE `{self.database}`;\n"
        command = self.command + (["--force"] if keep_going else [])
        completed = subprocess.run(
            command, input=(prefix + statement + "\n").encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=False,
        )
        return Result(completed.returncode,
                      completed.stdout.decode("utf-8", errors="replace").strip(),
                      completed.stderr.decode("utf-8", errors="replace").strip())

    def sql(self, statement: str, *, use_database: bool = True) -> str:
        result = self.run(statement, use_database=use_database)
        if not result.successful:
            raise VerificationError(f"MySQL failed:\n{result.stderr}\n{result.stdout}")
        return result.stdout

    def check(self, label: str, condition: bool, detail: str = "") -> None:
        if not condition:
            raise VerificationError(f"{label}: {detail or 'condition was false'}")
        self.passed += 1
        print(f"[PASS] {label}", flush=True)

    def equals(self, label: str, statement: str, expected: str) -> None:
        actual = self.sql(statement)
        self.check(label, actual == expected, f"expected {expected!r}, got {actual!r}")

    def rejects(self, label: str, statement: str,
                errors: tuple[int, ...] = (1644,)) -> None:
        result = self.run(statement)
        self.check(label, not result.successful and len(result.errors) == 1
                   and result.errors[0] in errors,
                   f"expected error {errors}, got {result.errors}: {result.stderr}")

    def payment_result(self, statement: str) -> tuple[int, int, str]:
        output = self.sql(statement)
        fields = output.split("\t")
        if len(fields) != 3 or "\n" in output:
            raise VerificationError(f"Expected one payment result row, got {output!r}")
        return int(fields[0]), int(fields[1]), fields[2]

    def wallet(self, user_id: int) -> str:
        return self.sql("SELECT CONCAT(available_balance, ':', frozen_balance) "
                        f"FROM wallets WHERE user_id = {user_id};")

    def snapshot(self) -> str:
        return self.sql("""
            SELECT * FROM wallets ORDER BY user_id;
            SELECT * FROM payments ORDER BY payment_id;
            SELECT * FROM wallet_transactions ORDER BY transaction_id;
            SELECT * FROM orders ORDER BY order_id;
            SELECT * FROM order_status_logs ORDER BY log_id;
            SELECT * FROM products ORDER BY product_id;
        """)

    def race(self, statements: list[str]) -> list[Result]:
        # A barrier starts independent client processes together, without sleeps.
        # Results are checked independently of which transaction wins the race.
        barrier = Barrier(len(statements))

        def worker(statement: str) -> Result:
            barrier.wait(timeout=20)
            return self.run(statement)

        with ThreadPoolExecutor(max_workers=len(statements)) as executor:
            futures = [executor.submit(worker, statement) for statement in statements]
            return [future.result(timeout=90) for future in futures]

    def one_winner(self, label: str, statements: list[str],
                   errors: tuple[int, ...] = (1644,)) -> list[Result]:
        results = self.race(statements)
        self.check(label, sum(result.successful for result in results) == 1
                   and all(result.successful or (len(result.errors) == 1
                                                 and result.errors[0] in errors)
                           for result in results),
                   repr([(r.returncode, r.stdout, r.stderr) for r in results]))
        return results

    def user(self, user_id: int, *, admin: bool = False) -> None:
        self.sql("INSERT INTO users (user_id,username,password_hash,nickname,role) "
                 f"VALUES ({user_id},'wallet_test_{user_id}',"
                 "'test-only-not-a-login-hash',"
                 f"'Wallet test {user_id}','{'admin' if admin else 'user'}');")

    def product(self, product_id: int, *, seller: int = 2, price: str = "30.00",
                status: str = "on_sale") -> None:
        self.sql("INSERT INTO products "
                 "(product_id,seller_id,category_id,title,description,price,status) "
                 f"SELECT {product_id},{seller},MIN(category_id),'Test item {product_id}',"
                 f"'Disposable wallet verification fixture',{price},'{status}' FROM categories;")

    def top_up(self, user_id: int, amount: str, key: str) -> str:
        return self.sql(f"CALL sp_admin_top_up(1,{user_id},{amount},'{key}','Test credit');")

    def verify(self, scripts: dict[str, str]) -> None:
        self.sql(scripts["001_schema.sql"])
        self.sql(scripts["002_seed_categories.sql"])
        for user_id in range(1, 7):
            self.user(user_id, admin=user_id == 1)
        self.sql(scripts["003_wallet_schema.sql"])
        self.sql(scripts["004_wallet_routines.sql"])
        self.equals("Migration backfills zero-balance wallets for existing users", """
            SELECT CONCAT(COUNT(*), ':', SUM(available_balance), ':', SUM(frozen_balance))
            FROM wallets;
        """, "6:0.00:0.00")
        self.equals("Exactly eleven application tables", """
            SELECT COUNT(*) FROM information_schema.tables
            WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE';
        """, "11")
        self.user(7)
        self.check("New users receive a wallet automatically", self.wallet(7) == "0.00:0.00")

        credit = self.top_up(3, "100.00", "initial-buyer-credit")
        credit_fields = credit.split("\t")
        self.check("Administrator credit returns the credited wallet and transaction",
                   len(credit_fields) == 4 and credit_fields[1:] == ["3", "100.00", "0.00"])
        credit_id = int(credit_fields[0])
        before = self.snapshot()
        self.equals("Retrying a credit returns the same result",
                    "CALL sp_admin_top_up(1,3,100.00,'initial-buyer-credit','Test credit');", credit)
        self.check("Credit retry does not change balances or ledger", self.snapshot() == before)
        for label, call in [
            ("Credit key cannot be reused with another amount",
             "CALL sp_admin_top_up(1,3,100.01,'initial-buyer-credit','Test credit');"),
            ("Credit key cannot be reused for another user",
             "CALL sp_admin_top_up(1,4,100.00,'initial-buyer-credit','Test credit');"),
            ("Credit key cannot be reused with another remark",
             "CALL sp_admin_top_up(1,3,100.00,'initial-buyer-credit','Changed remark');"),
            ("Ordinary users cannot issue credit",
             "CALL sp_admin_top_up(3,3,100.00,'unauthorized-credit','Test');"),
            ("Unknown actor cannot issue credit",
             "CALL sp_admin_top_up(999999,3,100.00,'unknown-actor','Test');"),
            ("Unknown recipient cannot receive credit",
             "CALL sp_admin_top_up(1,999999,100.00,'unknown-recipient','Test');"),
            ("Zero credit is rejected", "CALL sp_admin_top_up(1,3,0,'zero-credit','Test');"),
            ("Negative credit is rejected", "CALL sp_admin_top_up(1,3,-1,'negative-credit','Test');"),
            ("Fractional cents are rejected", "CALL sp_admin_top_up(1,3,0.001,'fraction-credit','Test');"),
            ("Null credit is rejected", "CALL sp_admin_top_up(1,3,NULL,'null-credit','Test');"),
            ("Blank credit key is rejected", "CALL sp_admin_top_up(1,3,1,'   ','Test');"),
            ("Null credit key is rejected", "CALL sp_admin_top_up(1,3,1,NULL,'Test');"),
            ("Credit key ending in LF is rejected",
             "CALL sp_admin_top_up(1,3,1,CONCAT('credit-key',CHAR(10)),'Test');"),
            ("Credit key ending in CRLF is rejected",
             "CALL sp_admin_top_up(1,3,1,CONCAT('credit-key',CHAR(13),CHAR(10)),'Test');"),
            ("Credit key containing a newline is rejected",
             "CALL sp_admin_top_up(1,3,1,CONCAT('credit',CHAR(10),'key'),'Test');"),
            ("Credit key containing a space is rejected",
             "CALL sp_admin_top_up(1,3,1,'credit key','Test');"),
            ("Non-ASCII credit key is rejected",
             "CALL sp_admin_top_up(1,3,1,'credit-测试','Test');"),
            ("Credit key longer than 64 characters is rejected",
             "CALL sp_admin_top_up(1,3,1,REPEAT('a',65),'Test');"),
        ]:
            self.rejects(label, call)
        self.check("Invalid credits leave the whole transaction state unchanged", self.snapshot() == before)
        self.top_up(4, "100.00", "initial-second-buyer-credit")

        for product_id, price in [(101, "30.00"), (102, "20.00"), (105, "50.00"), (108, "12.30")]:
            self.product(product_id, price=price)
        self.product(103, seller=4, price="15.00")
        self.product(104, price="0.00")
        self.product(106, status="offline")
        self.product(107, seller=3)

        before = self.snapshot()
        for label, call in [
            ("Insufficient funds reject the entire purchase",
             "CALL sp_purchase_product(6,105,50.00,'poor-buyer');"),
            ("Users cannot buy their own item",
             "CALL sp_purchase_product(3,107,30.00,'self-purchase');"),
            ("Offline items cannot be purchased",
             "CALL sp_purchase_product(3,106,30.00,'offline-purchase');"),
            ("Outdated displayed price is rejected",
             "CALL sp_purchase_product(3,108,12.29,'stale-price');"),
            ("Unknown product is rejected",
             "CALL sp_purchase_product(3,999999,1.00,'missing-item');"),
            ("Unknown buyer is rejected",
             "CALL sp_purchase_product(999999,108,12.30,'missing-buyer');"),
            ("Blank purchase key is rejected", "CALL sp_purchase_product(3,108,12.30,' ');"),
            ("Null purchase key is rejected", "CALL sp_purchase_product(3,108,12.30,NULL);"),
            ("Null expected price is rejected", "CALL sp_purchase_product(3,108,NULL,'null-price');"),
            ("Expected price with fractional cents is rejected",
             "CALL sp_purchase_product(3,108,12.301,'fraction-price');"),
            ("Purchase key ending in LF is rejected",
             "CALL sp_purchase_product(3,108,12.30,CONCAT('purchase-key',CHAR(10)));"),
            ("Purchase key ending in CRLF is rejected",
             "CALL sp_purchase_product(3,108,12.30,CONCAT('purchase-key',CHAR(13),CHAR(10)));"),
            ("Purchase key containing a newline is rejected",
             "CALL sp_purchase_product(3,108,12.30,CONCAT('purchase',CHAR(10),'key'));"),
            ("Purchase key containing a space is rejected",
             "CALL sp_purchase_product(3,108,12.30,'purchase key');"),
            ("Non-ASCII purchase key is rejected",
             "CALL sp_purchase_product(3,108,12.30,'purchase-测试');"),
            ("Purchase key longer than 64 characters is rejected",
             "CALL sp_purchase_product(3,108,12.30,REPEAT('a',65));"),
        ]:
            self.rejects(label, call)
        self.check("Rejected purchases create no orders, holds or logs", self.snapshot() == before)

        order, payment, status = self.payment_result("CALL sp_purchase_product(3,101,30.00,'buy-first');")
        self.check("Purchase returns a held payment", status == "held")
        self.check("Purchase moves available balance into frozen balance", self.wallet(3) == "70.00:30.00")
        self.check("Seller receives no funds before confirmation", self.wallet(2) == "0.00:0.00")
        self.equals("Purchase reserves the item and creates a pending order", f"""
            SELECT CONCAT(o.status, ':', p.status, ':', o.deal_price)
            FROM orders o JOIN products p ON p.product_id=o.product_id WHERE o.order_id={order};
        """, "pending:reserved:30.00")
        before = self.snapshot()
        self.check("Purchase retry returns the original order and payment",
                   self.payment_result("CALL sp_purchase_product(3,101,30.00,'buy-first');")
                   == (order, payment, "held"))
        self.rejects("Purchase key cannot identify another item",
                     "CALL sp_purchase_product(3,102,20.00,'buy-first');")
        self.rejects("Purchase key cannot identify another price",
                     "CALL sp_purchase_product(3,101,31.00,'buy-first');")
        self.rejects("Another buyer cannot purchase a reserved item",
                     "CALL sp_purchase_product(4,101,30.00,'second-buyer-first-item');")
        self.rejects("Seller cannot confirm receipt", f"CALL sp_complete_order(2,{order});")
        self.rejects("Unrelated user cannot confirm receipt", f"CALL sp_complete_order(5,{order});")
        self.rejects("Unrelated user cannot cancel", f"CALL sp_cancel_order(5,{order});")
        self.check("Retries and unauthorized actions do not change transaction state", self.snapshot() == before)

        self.check("Buyer confirms receipt and settles payment",
                   self.payment_result(f"CALL sp_complete_order(3,{order});") == (order, payment, "settled"))
        self.check("Settlement removes frozen money and credits seller",
                   self.wallet(3) == "70.00:0.00" and self.wallet(2) == "30.00:0.00")
        self.equals("Settlement completes the order and marks item sold", f"""
            SELECT CONCAT(o.status, ':', p.status, ':', o.completed_at IS NOT NULL)
            FROM orders o JOIN products p ON p.product_id=o.product_id WHERE o.order_id={order};
        """, "completed:sold:1")
        before = self.snapshot()
        self.check("Repeated confirmation returns settled result",
                   self.payment_result(f"CALL sp_complete_order(3,{order});") == (order, payment, "settled"))
        self.check("Original purchase retry after settlement returns the same order",
                   self.payment_result("CALL sp_purchase_product(3,101,30.00,'buy-first');")
                   == (order, payment, "settled"))
        self.rejects("Completed trade cannot be cancelled", f"CALL sp_cancel_order(3,{order});")
        self.check("Completed trade cannot be charged or credited twice", self.snapshot() == before)

        cancel_order, cancel_payment, _ = self.payment_result(
            "CALL sp_purchase_product(3,102,20.00,'buy-cancel');")
        self.check("Seller can cancel an uncompleted trade",
                   self.payment_result(f"CALL sp_cancel_order(2,{cancel_order});")
                   == (cancel_order, cancel_payment, "refunded"))
        self.check("Cancellation returns the entire hold to the buyer", self.wallet(3) == "70.00:0.00")
        self.equals("Cancellation reopens the item and preserves cancelled history", f"""
            SELECT CONCAT(o.status, ':', p.status, ':', o.cancelled_at IS NOT NULL)
            FROM orders o JOIN products p ON p.product_id=o.product_id WHERE o.order_id={cancel_order};
        """, "cancelled:on_sale:1")
        before = self.snapshot()
        self.check("Repeated cancellation returns refunded result",
                   self.payment_result(f"CALL sp_cancel_order(3,{cancel_order});")
                   == (cancel_order, cancel_payment, "refunded"))
        self.check("Purchase retry after cancellation cannot create another trade",
                   self.payment_result("CALL sp_purchase_product(3,102,20.00,'buy-cancel');")
                   == (cancel_order, cancel_payment, "refunded"))
        self.rejects("Cancelled order cannot later be confirmed", f"CALL sp_complete_order(3,{cancel_order});")
        self.check("Cancelled trade cannot refund twice", self.snapshot() == before)
        rebuy_order, _, _ = self.payment_result("CALL sp_purchase_product(4,102,20.00,'buy-reopened');")
        self.check("Another buyer can purchase an item after cancellation", rebuy_order != cancel_order)
        before = self.snapshot()
        self.payment_result(f"CALL sp_cancel_order(3,{cancel_order});")
        self.check("Retrying an old cancellation cannot reopen another buyer's reservation",
                   self.snapshot() == before)
        self.payment_result(f"CALL sp_cancel_order(1,{rebuy_order});")
        self.check("Administrator can cancel and return a pending hold", self.wallet(4) == "100.00:0.00")

        income_order, _, _ = self.payment_result("CALL sp_purchase_product(2,103,15.00,'spend-sale-income');")
        self.payment_result(f"CALL sp_complete_order(2,{income_order});")
        self.check("Seller can spend received money using the same wallet",
                   self.wallet(2) == "15.00:0.00" and self.wallet(4) == "115.00:0.00")
        free_order, free_payment, _ = self.payment_result("CALL sp_purchase_product(6,104,0,'free-giveaway');")
        self.check("Zero-price item can be bought without a positive balance", self.wallet(6) == "0.00:0.00")
        self.check("Zero-price transaction can complete",
                   self.payment_result(f"CALL sp_complete_order(6,{free_order});")
                   == (free_order, free_payment, "settled"))

        before = self.snapshot()
        self.sql(scripts["003_wallet_schema.sql"])
        self.sql(scripts["004_wallet_routines.sql"])
        self.check("Re-importing wallet scripts preserves existing balances and history", self.snapshot() == before)
        self.rejects("Negative available balance is rejected",
                     "UPDATE wallets SET available_balance=-0.01 WHERE user_id=3;", (3819,))
        self.rejects("Negative frozen balance is rejected",
                     "UPDATE wallets SET frozen_balance=-0.01 WHERE user_id=3;", (3819,))
        self.rejects("Ledger rows cannot be edited",
                     f"UPDATE wallet_transactions SET remark='changed' WHERE transaction_id={credit_id};")
        self.rejects("Ledger rows cannot be deleted",
                     f"DELETE FROM wallet_transactions WHERE transaction_id={credit_id};")
        self.rejects("Order buyer snapshot cannot be changed",
                     f"UPDATE orders SET buyer_id=4 WHERE order_id={order};")
        self.rejects("Order price snapshot cannot be changed",
                     f"UPDATE orders SET deal_price=29.99 WHERE order_id={order};")
        self.rejects("Product seller cannot be reassigned after trading",
                     "UPDATE products SET seller_id=4 WHERE product_id=101;")
        self.rejects("Payment recipient snapshot cannot be changed",
                     f"UPDATE payments SET seller_id=4 WHERE payment_id={payment};")
        self.check("Rejected direct edits preserve transaction state", self.snapshot() == before)

        self.test_outer_transactions(order)
        self.test_failure_rollback()
        self.test_limits_and_legacy()
        self.test_concurrency()
        self.test_reconciliation()

    def test_outer_transactions(self, order: int) -> None:
        calls = [
            "CALL sp_admin_top_up(1,3,1,'nested-credit','Test');",
            "CALL sp_purchase_product(3,108,12.30,'nested-purchase');",
            f"CALL sp_complete_order(3,{order});",
            f"CALL sp_cancel_order(3,{order});",
        ]
        before = self.snapshot()
        for number, call in enumerate(calls):
            marker = f"verify_nested_{number}"
            result = self.run(f"""
                START TRANSACTION;
                INSERT INTO categories(category_name) VALUES('{marker}');
                {call}
                SELECT CONCAT('inside:',COUNT(*)) FROM categories WHERE category_name='{marker}';
                ROLLBACK;
                SELECT CONCAT('after:',COUNT(*)) FROM categories WHERE category_name='{marker}';
            """, keep_going=True)
            self.check(f"Routine {number + 1} refuses nested transaction without committing or rolling it back",
                       result.errors == [1568] and result.stdout.splitlines() == ["inside:1", "after:0"],
                       f"{result.stdout}\n{result.stderr}")
        result = self.run("SET autocommit=0; " + calls[0], keep_going=True)
        self.check("Manual-commit session is refused", result.errors == [1644], result.stderr)
        self.check("Rejected nested calls do not change wallet business state", self.snapshot() == before)

    def test_failure_rollback(self) -> None:
        self.product(150, price="10.00")
        before = self.snapshot()
        self.sql("""
            CREATE TRIGGER verify_fail_ledger BEFORE INSERT ON wallet_transactions
            FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Injected ledger failure';
        """)
        try:
            self.rejects("Injected credit failure is reported",
                         "CALL sp_admin_top_up(1,3,5,'fail-credit','Test credit');")
            self.check("Credit ledger failure rolls back the balance update", self.snapshot() == before)
            self.rejects("Injected purchase failure is reported",
                         "CALL sp_purchase_product(3,150,10.00,'fail-purchase');")
            self.check("Purchase ledger failure rolls back item, order, hold and logs", self.snapshot() == before)
        finally:
            self.sql("DROP TRIGGER IF EXISTS verify_fail_ledger;")

        order, _, _ = self.payment_result("CALL sp_purchase_product(3,150,10.00,'fail-purchase');")
        before = self.snapshot()
        # Failure after buyer's debit, while inserting seller's credit ledger.
        self.sql("""
            DELIMITER $$
            CREATE TRIGGER verify_fail_settlement BEFORE INSERT ON wallet_transactions
            FOR EACH ROW
            BEGIN
                IF NEW.kind = 'settle_in' THEN
                    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Injected settlement failure';
                END IF;
            END$$
            DELIMITER ;
        """)
        try:
            self.rejects("Injected settlement failure is reported", f"CALL sp_complete_order(3,{order});")
            self.check("Settlement failure rolls back both wallets, statuses and ledger", self.snapshot() == before)
        finally:
            self.sql("DROP TRIGGER IF EXISTS verify_fail_settlement;")

        self.sql("""
            CREATE TRIGGER verify_fail_order_log BEFORE INSERT ON order_status_logs
            FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Injected order-log failure';
        """)
        try:
            self.rejects("Injected cancellation failure is reported", f"CALL sp_cancel_order(3,{order});")
            self.check("Cancellation failure rolls back refund and every status change", self.snapshot() == before)
        finally:
            self.sql("DROP TRIGGER IF EXISTS verify_fail_order_log;")
        self.payment_result(f"CALL sp_cancel_order(3,{order});")
        self.check("Failed operation can be retried after transient failure is removed", self.wallet(3) == "70.00:0.00")

    def test_concurrency(self) -> None:
        for user_id in range(10, 17):
            self.user(user_id)
        for user_id, amount in [(10, "100"), (11, "100"), (13, "50"), (15, "50"), (16, "50")]:
            self.top_up(user_id, amount, f"race-credit-{user_id}")
        for product_id, amount in [(201, "40"), (202, "40"), (203, "40"), (204, "15"), (205, "25")]:
            self.product(product_id, seller=12, price=amount)

        self.one_winner("Concurrent buyers have exactly one successful reservation", [
            "CALL sp_purchase_product(10,201,40,'race-item-a');",
            "CALL sp_purchase_product(11,201,40,'race-item-b');",
        ])
        self.equals("Concurrent reservation leaves one order and one hold", """
            SELECT CONCAT((SELECT COUNT(*) FROM orders WHERE product_id=201), ':',
                          (SELECT COUNT(*) FROM payments p JOIN orders o ON o.order_id=p.order_id
                           WHERE o.product_id=201 AND p.status='held'), ':',
                          SUM(available_balance), ':', SUM(frozen_balance))
            FROM wallets WHERE user_id IN (10,11);
        """, "1:1:160.00:40.00")

        self.one_winner("Concurrent purchases cannot overspend one wallet", [
            "CALL sp_purchase_product(13,202,40,'overspend-a');",
            "CALL sp_purchase_product(13,203,40,'overspend-b');",
        ])
        self.check("Overspend race preserves nonnegative available balance", self.wallet(13) == "10.00:40.00")
        self.equals("Failed overspend leaves its item unreserved", """
            SELECT CONCAT(SUM(status='reserved'),':',SUM(status='on_sale'))
            FROM products WHERE product_id IN(202,203);
        """, "1:1")

        results = self.race([
            "CALL sp_admin_top_up(1,14,25,'duplicate-credit','Same request');",
            "CALL sp_admin_top_up(1,14,25,'duplicate-credit','Same request');",
        ])
        self.check("Concurrent duplicate credits both return the same transaction",
                   all(r.successful for r in results) and results[0].stdout == results[1].stdout,
                   repr([(r.stdout, r.stderr) for r in results]))
        self.check("Concurrent duplicate credits add money only once", self.wallet(14) == "25.00:0.00")
        self.equals("Concurrent duplicate credit creates one ledger row", """
            SELECT COUNT(*) FROM wallet_transactions WHERE actor_id=1 AND request_key='duplicate-credit';
        """, "1")

        results = self.race([
            "CALL sp_purchase_product(15,204,15,'duplicate-purchase');",
            "CALL sp_purchase_product(15,204,15,'duplicate-purchase');",
        ])
        self.check("Concurrent duplicate purchases both return the same order",
                   all(r.successful for r in results) and results[0].stdout == results[1].stdout,
                   repr([(r.stdout, r.stderr) for r in results]))
        self.check("Concurrent duplicate purchase freezes money once", self.wallet(15) == "35.00:15.00")

        order, payment, _ = self.payment_result("CALL sp_purchase_product(16,205,25,'finish-or-cancel');")
        seller_before = Decimal(self.wallet(12).split(":")[0])
        self.one_winner("Concurrent confirmation and cancellation have only one outcome", [
            f"CALL sp_complete_order(16,{order});",
            f"CALL sp_cancel_order(16,{order});",
        ])
        outcome = self.sql(f"SELECT status FROM payments WHERE payment_id={payment};")
        if outcome == "settled":
            self.check("Winning confirmation settles once and never refunds",
                       self.wallet(16) == "25.00:0.00"
                       and self.wallet(12) == f"{seller_before + Decimal('25'):.2f}:0.00")
        elif outcome == "refunded":
            self.check("Winning cancellation refunds once and never credits seller",
                       self.wallet(16) == "50.00:0.00"
                       and self.wallet(12) == f"{seller_before:.2f}:0.00")
        else:
            raise VerificationError(f"Unexpected outcome after terminal-state race: {outcome}")

        # The same administrator can concurrently submit one key for different
        # target wallets. Either a duplicate-key error or a business conflict is
        # valid, but the losing transaction must leave its target unchanged.
        for user_id in range(20, 26):
            self.user(user_id)
        self.one_winner("One credit key cannot concurrently credit two different wallets", [
            "CALL sp_admin_top_up(1,20,25,'race-credit-target','Same request');",
            "CALL sp_admin_top_up(1,21,25,'race-credit-target','Same request');",
        ], errors=(1644, 1062))
        self.check("Conflicting concurrent credit leaves the losing wallet unchanged",
                   (self.wallet(20), self.wallet(21)) in {
                       ("25.00:0.00", "0.00:0.00"), ("0.00:0.00", "25.00:0.00")})
        self.equals("Conflicting concurrent credit has one ledger row matching its recipient", """
            SELECT CONCAT(COUNT(*), ':', SUM(l.available_delta), ':',
                          SUM(l.available_delta=w.available_balance))
            FROM wallet_transactions l JOIN wallets w ON w.user_id=l.user_id
            WHERE l.actor_id=1 AND l.request_key='race-credit-target';
        """, "1:25.00:1")

        self.top_up(22, "50", "race-credit-22")
        self.product(220, seller=23, price="15")
        self.product(221, seller=23, price="20")
        self.one_winner("One purchase key cannot concurrently buy two different items", [
            "CALL sp_purchase_product(22,220,15,'race-purchase-target');",
            "CALL sp_purchase_product(22,221,20,'race-purchase-target');",
        ])
        self.check("Conflicting concurrent purchase freezes only the successful price",
                   self.wallet(22) in {"35.00:15.00", "30.00:20.00"})
        self.equals("Conflicting concurrent purchase leaves one order, payment and reservation", """
            SELECT CONCAT((SELECT COUNT(*) FROM orders WHERE product_id IN(220,221)), ':',
                          (SELECT COUNT(*) FROM payments WHERE buyer_id=22), ':',
                          SUM(status='reserved'), ':', SUM(status='on_sale'))
            FROM products WHERE product_id IN(220,221);
        """, "1:1:1:1")

        # Both participants are simultaneously buyers and sellers. These calls
        # exercise the fixed wallet lock order from opposite business directions.
        self.top_up(24, "100", "mutual-credit-24")
        self.top_up(25, "100", "mutual-credit-25")
        self.product(240, seller=24, price="10")
        self.product(241, seller=25, price="20")
        results = self.race([
            "CALL sp_purchase_product(25,240,10,'mutual-buy-25');",
            "CALL sp_purchase_product(24,241,20,'mutual-buy-24');",
        ])
        self.check("Two users can concurrently buy each other's items without a deadlock",
                   all(result.successful for result in results),
                   repr([(r.stdout, r.stderr) for r in results]))
        self.check("Mutual purchases hold each buyer's correct amount",
                   self.wallet(24) == "80.00:20.00" and self.wallet(25) == "90.00:10.00")
        order_25 = int(results[0].stdout.split("\t")[0])
        order_24 = int(results[1].stdout.split("\t")[0])
        results = self.race([
            f"CALL sp_complete_order(25,{order_25});",
            f"CALL sp_complete_order(24,{order_24});",
        ])
        self.check("Mutual trades can concurrently settle without a wallet deadlock",
                   all(result.successful and result.stdout.split("\t")[-1] == "settled"
                       for result in results), repr([(r.stdout, r.stderr) for r in results]))
        self.check("Mutual settlement credits both sellers and preserves total funds",
                   self.wallet(24) == "90.00:0.00" and self.wallet(25) == "110.00:0.00")

    def test_limits_and_legacy(self) -> None:
        self.top_up(7, "9999999999.99", "capacity-credit")
        before = self.snapshot()
        self.rejects("Credit cannot overflow a wallet's monetary capacity",
                     "CALL sp_admin_top_up(1,7,0.01,'capacity-overflow','Test credit');")
        self.rejects("Credit amount cannot exceed supported monetary capacity",
                     "CALL sp_admin_top_up(1,3,10000000000,'amount-overflow','Test credit');")
        self.check("Rejected overflow credits do not create partial money or ledger entries",
                   self.snapshot() == before)
        self.product(160, seller=7, price="1.00")
        order, _, _ = self.payment_result("CALL sp_purchase_product(3,160,1,'capacity-purchase');")
        before = self.snapshot()
        self.rejects("Settlement refuses to overflow the seller wallet",
                     f"CALL sp_complete_order(3,{order});")
        self.check("Failed seller credit preserves the buyer's hold and pending trade",
                   self.snapshot() == before)
        self.payment_result(f"CALL sp_cancel_order(3,{order});")

        # Simulate an old offline order imported before wallet support existed.
        # It must never be treated as if a payment had already been made.
        self.product(161, price="2.00")
        old_order = int(self.sql("""
            INSERT INTO orders(product_id,buyer_id,deal_price,product_title)
            VALUES(161,3,2.00,'Legacy unpaid order');
            SELECT LAST_INSERT_ID();
            UPDATE products SET status='reserved' WHERE product_id=161;
        """))
        before = self.snapshot()
        self.rejects("Legacy order without payment cannot credit a seller",
                     f"CALL sp_complete_order(3,{old_order});")
        self.rejects("Legacy order without payment cannot create a refund",
                     f"CALL sp_cancel_order(3,{old_order});")
        self.check("Legacy order rejection does not invent money or payment history",
                   self.snapshot() == before)

    def test_reconciliation(self) -> None:
        self.equals("Every wallet reconciles to the sum of its immutable ledger deltas", """
            SELECT COUNT(*) FROM wallets w
            LEFT JOIN (SELECT user_id,SUM(available_delta) AS a,SUM(frozen_delta) AS f
                       FROM wallet_transactions GROUP BY user_id) l ON l.user_id=w.user_id
            WHERE w.available_balance<>COALESCE(l.a,0) OR w.frozen_balance<>COALESCE(l.f,0);
        """, "0")
        self.equals("Frozen balance equals the sum of each buyer's held payments", """
            SELECT COUNT(*) FROM wallets w
            LEFT JOIN (SELECT buyer_id,SUM(amount) AS total FROM payments WHERE status='held'
                       GROUP BY buyer_id) p ON p.buyer_id=w.user_id
            WHERE w.frozen_balance<>COALESCE(p.total,0);
        """, "0")
        self.equals("Only administrator credits create money; trades conserve total balance", """
            SELECT (SELECT COALESCE(SUM(available_balance+frozen_balance),0) FROM wallets)
                   = (SELECT COALESCE(SUM(available_delta+frozen_delta),0)
                      FROM wallet_transactions WHERE kind='top_up');
        """, "1")
        self.equals("Each ledger snapshot matches the running balance in transaction order", """
            SELECT COUNT(*) FROM (
                SELECT available_after,frozen_after,
                       SUM(available_delta) OVER(PARTITION BY user_id ORDER BY transaction_id
                                                ROWS UNBOUNDED PRECEDING) AS a,
                       SUM(frozen_delta) OVER(PARTITION BY user_id ORDER BY transaction_id
                                             ROWS UNBOUNDED PRECEDING) AS f
                FROM wallet_transactions
            ) l WHERE available_after<>a OR frozen_after<>f;
        """, "0")
        self.equals("Every payment has the correct hold and terminal ledger entries", """
            SELECT COUNT(*) FROM payments p
            WHERE (SELECT COUNT(*) FROM wallet_transactions l WHERE l.payment_id=p.payment_id
                   AND l.kind='hold')<>1
               OR (SELECT COUNT(*) FROM wallet_transactions l WHERE l.payment_id=p.payment_id)
                  <>CASE p.status WHEN 'held' THEN 1 WHEN 'settled' THEN 3 WHEN 'refunded' THEN 2 END;
        """, "0")
        self.equals("Payment status agrees with its order state", """
            SELECT COUNT(*) FROM payments p JOIN orders o ON o.order_id=p.order_id
            WHERE NOT ((p.status='held' AND o.status='pending')
                    OR (p.status='settled' AND o.status='completed')
                    OR (p.status='refunded' AND o.status='cancelled'));
        """, "0")


def parse_args(description: str | None = __doc__) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--mysql", default="mysql", help="Path to MySQL 8.4 client")
    auth = parser.add_mutually_exclusive_group()
    auth.add_argument("--defaults-file", type=Path, help="Existing private client option file")
    auth.add_argument("--password-prompt", action="store_true", help="Prompt without displaying password")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--user")
    parser.add_argument("--protocol", choices=("TCP", "SOCKET", "PIPE", "MEMORY"))
    parser.add_argument("--shared-memory-base-name")
    return parser.parse_args()


WALLET_SCRIPTS = ("001_schema.sql", "002_seed_categories.sql",
                  "003_wallet_schema.sql", "004_wallet_routines.sql")


def run_suite(verifier_class: type[WalletVerifier], filenames: tuple[str, ...],
              *, suite: str, description: str | None) -> int:
    """Run a fixed SQL suite in a database exclusively created by this process."""
    args = parse_args(description)
    password_file: Path | None = None
    verifier: WalletVerifier | None = None
    created_database = False
    exit_code = 0
    prefix = {"wallet": "campus_market_verify_wallet_", "marketplace": "campus_market_verify_v2_"}[suite]
    database = prefix + uuid.uuid4().hex
    try:
        defaults_file = args.defaults_file
        if defaults_file is not None:
            defaults_file = defaults_file.resolve(strict=True)
        if args.password_prompt:
            password = getpass.getpass("MySQL password: ")
            escaped = (password.replace("\\", "\\\\").replace('"', '\\"')
                       .replace("\n", "\\n").replace("\r", "\\r"))
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".cnf",
                                             prefix="campus-wallet-verify-", delete=False) as handle:
                password_file = Path(handle.name)
                handle.write(f'[client]\npassword="{escaped}"\n')
            defaults_file = password_file
            del password, escaped

        command = [args.mysql,
                   f"--defaults-file={defaults_file}" if defaults_file else "--no-defaults",
                   "--default-character-set=utf8mb4", "--batch", "--skip-column-names",
                   "--raw", "--binary-mode", "--connect-timeout=5"]
        options = {"host": args.host, "port": args.port,
                   "user": args.user or (None if args.defaults_file else "root"),
                   "protocol": args.protocol, "shared-memory-base-name": args.shared_memory_base_name}
        command.extend(f"--{name}={value}" for name, value in options.items() if value is not None)

        project = Path(__file__).resolve().parent.parent
        scripts = {}
        for filename in filenames:
            source = (project / "database" / filename).read_text(encoding="utf-8-sig")
            if not re.search(r"\bcampus_market\b", source):
                raise VerificationError(f"Expected database identifier absent from {filename}")
            scripts[filename] = re.sub(r"\bcampus_market\b", database, source)

        verifier = verifier_class(command, database)
        verifier.sql(f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4 "
                     "COLLATE utf8mb4_0900_ai_ci;", use_database=False)
        created_database = True
        print(f"Temporary verification database: {database}", flush=True)
        verifier.verify(scripts)
        print(f"All {verifier.passed} {suite} checks passed.")
        print("HTTP login/session authentication and frontend integration are not tested here.")
    except (VerificationError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"[FAIL] {error}", file=sys.stderr)
        exit_code = 1
    finally:
        if created_database and verifier is not None:
            # Delete only the database exclusively created by this invocation.
            assert re.fullmatch(re.escape(prefix) + r"[0-9a-f]{32}", database)
            try:
                verifier.sql(f"DROP DATABASE `{database}`;", use_database=False)
                print("Temporary verification database removed.")
            except (VerificationError, OSError, subprocess.TimeoutExpired) as error:
                print(f"[FAIL] Cleanup failed for {database}: {error}", file=sys.stderr)
                exit_code = 1
        if password_file is not None:
            password_file.unlink(missing_ok=True)
    return exit_code


def main() -> int:
    return run_suite(WalletVerifier, WALLET_SCRIPTS, suite="wallet", description=__doc__)


if __name__ == "__main__":
    raise SystemExit(main())
