"""Verify the initial MySQL schema in a disposable database.

Requires Python 3 and the MySQL 8.4 command-line client, with an already running
server. Never reads or modifies the application's campus_market database.
Cross-table authorization and order state transitions remain backend duties.
"""

from __future__ import annotations

import argparse
import getpass
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path


class VerificationError(RuntimeError):
    pass


class Verifier:
    def __init__(self, command: list[str], database: str):
        self.command = command
        self.database = database
        self.passed = 0

    def sql(self, statement: str, *, use_database: bool = True,
            expected_error: int | None = None) -> str:
        prefix = "SET SESSION FOREIGN_KEY_CHECKS = 1;\n"
        if use_database:
            prefix += f"USE `{self.database}`;\n"
        result = subprocess.run(
            self.command,
            input=(prefix + statement + "\n").encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        stdout = result.stdout.decode("utf-8", errors="replace").strip()
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        if expected_error is not None:
            match = re.search(r"ERROR\s+(\d+)\s+\(", stderr)
            actual = int(match.group(1)) if match else None
            if result.returncode == 0 or actual != expected_error:
                raise VerificationError(
                    f"Expected MySQL error {expected_error}; got {actual}. "
                    f"Exit code: {result.returncode}.\n{stderr}\n{stdout}"
                )
        elif result.returncode:
            raise VerificationError(f"MySQL failed:\n{stderr}\n{stdout}")
        return stdout

    def passed_check(self, label: str) -> None:
        self.passed += 1
        print(f"[PASS] {label}")

    def succeeds(self, label: str, sql: str) -> None:
        self.sql(sql)
        self.passed_check(label)

    def rejects(self, label: str, sql: str, error: int) -> None:
        self.sql(sql, expected_error=error)
        self.passed_check(label)

    def equals(self, label: str, sql: str, expected: str) -> None:
        actual = self.sql(sql)
        if actual != expected:
            raise VerificationError(f"{label}: expected {expected!r}, got {actual!r}")
        self.passed_check(label)

    def verify(self, schema: str, seed: str) -> None:
        for attempt in (1, 2):
            self.sql(schema)
            self.sql(seed)
            self.passed_check(f"Schema and seed import #{attempt}")

        expected_tables = {
            "users", "categories", "products", "product_images", "orders",
            "order_status_logs", "favorites", "reviews",
        }
        actual_tables = set(self.sql("SHOW TABLES;").splitlines())
        if actual_tables != expected_tables:
            raise VerificationError(f"Unexpected table set: {sorted(actual_tables)}")
        self.passed_check("Exactly eight application tables")
        self.equals("Repeated seed keeps exactly five categories",
                    "SELECT COUNT(*) FROM categories;", "5")
        self.equals("Chinese category text round-trips",
                    "SELECT COUNT(*) FROM categories WHERE category_name = '教材书籍';", "1")
        category_id = int(self.sql(
            "SELECT category_id FROM categories WHERE category_name = '教材书籍';"
        ))

        self.sql("""
            INSERT INTO users (user_id, username, password_hash, nickname) VALUES
              (101, 'verify_seller', 'test-only-not-a-login-hash', 'Test seller'),
              (102, 'verify_buyer', 'test-only-not-a-login-hash', 'Test buyer'),
              (103, 'verify_buyer_two', 'test-only-not-a-login-hash', 'Another buyer');
        """)
        self.rejects("Duplicate username is rejected", """
            INSERT INTO users (username, password_hash, nickname)
            VALUES ('verify_seller', 'test-only-not-a-login-hash', 'Duplicate');
        """, 1062)
        self.rejects("Duplicate category is rejected",
                     "INSERT INTO categories (category_name) VALUES ('教材书籍');", 1062)

        def product_insert(product_id: int, *, seller: int = 101,
                           category: int = category_id, price: str = "25.50") -> str:
            return f"""
                INSERT INTO products
                  (product_id, seller_id, category_id, title, description, price)
                VALUES ({product_id}, {seller}, {category},
                        'Test textbook', 'Disposable verification fixture', {price});
            """

        self.sql(product_insert(201) + product_insert(202))
        self.rejects("Product requires an existing seller",
                     product_insert(203, seller=999999), 1452)
        self.rejects("Product requires an existing category",
                     product_insert(203, category=999999), 1452)
        self.rejects("Negative product price is rejected",
                     product_insert(203, price="-0.01"), 3819)
        self.succeeds("Zero-price giveaway is allowed", product_insert(203, price="0.00"))
        self.rejects("Referenced seller cannot be deleted",
                     "DELETE FROM users WHERE user_id = 101;", 1451)

        def order_insert(order_id: int, *, product: int = 201,
                         buyer: int = 102, price: str = "25.50") -> str:
            return f"""
                INSERT INTO orders
                  (order_id, product_id, buyer_id, deal_price, product_title)
                VALUES ({order_id}, {product}, {buyer}, {price}, 'Test textbook');
            """

        self.rejects("Order requires an existing buyer",
                     order_insert(301, buyer=999999), 1452)
        self.rejects("Negative order price is rejected",
                     order_insert(301, price="-0.01"), 3819)
        self.succeeds("First pending order is allowed", order_insert(301))
        self.rejects("Two pending orders cannot reserve one product",
                     order_insert(302, buyer=103), 1062)
        self.rejects("Completion requires a completion timestamp",
                     "UPDATE orders SET status = 'completed' WHERE order_id = 301;", 3819)
        self.succeeds("Cancellation releases the unique product slot", """
            UPDATE orders SET status = 'cancelled', cancelled_at = CURRENT_TIMESTAMP
            WHERE order_id = 301;
        """ + order_insert(302, buyer=103))
        self.equals("Cancelled order history is retained", """
            SELECT CONCAT(COUNT(*), ':', COUNT(active_product_id))
            FROM orders WHERE product_id = 201;
        """, "2:1")
        self.sql("""
            UPDATE orders SET status = 'completed', completed_at = CURRENT_TIMESTAMP
            WHERE order_id = 302;
            UPDATE products SET status = 'sold' WHERE product_id = 201;
        """)
        self.rejects("Completed product cannot receive another effective order",
                     order_insert(303), 1062)

        self.sql("INSERT INTO favorites (user_id, product_id) VALUES (102, 201);")
        self.rejects("Duplicate favorite is rejected",
                     "INSERT INTO favorites (user_id, product_id) VALUES (102, 201);", 1062)
        self.rejects("Rating below 1 is rejected",
                     "INSERT INTO reviews (order_id, rating) VALUES (302, 0);", 3819)
        self.rejects("Rating above 5 is rejected",
                     "INSERT INTO reviews (order_id, rating) VALUES (302, 6);", 3819)
        self.sql("INSERT INTO reviews (order_id, rating, content) VALUES (302, 5, 'Test review');")
        self.rejects("Only one review is allowed per order",
                     "INSERT INTO reviews (order_id, rating) VALUES (302, 4);", 1062)
        self.rejects("Review requires an existing order",
                     "INSERT INTO reviews (order_id, rating) VALUES (999999, 5);", 1452)

        self.sql("""
            INSERT INTO order_status_logs (order_id, actor_id, from_status, to_status)
            VALUES (302, 103, 'pending', 'completed');
        """)
        self.rejects("Order log requires an existing actor", """
            INSERT INTO order_status_logs (order_id, actor_id, from_status, to_status)
            VALUES (302, 999999, 'pending', 'completed');
        """, 1452)
        self.rejects("Order log must record a changed status", """
            INSERT INTO order_status_logs (order_id, actor_id, from_status, to_status)
            VALUES (302, 103, 'completed', 'completed');
        """, 3819)

        self.equals("Rollback restores product and removes uncommitted order", """
            START TRANSACTION;
            UPDATE products SET status = 'reserved' WHERE product_id = 202;
        """ + order_insert(399, product=202) + """
            ROLLBACK;
            SELECT CONCAT(status, ':', (SELECT COUNT(*) FROM orders WHERE order_id = 399))
            FROM products WHERE product_id = 202;
        """, "on_sale:0")

        self.sql("""
            INSERT INTO product_images (product_id, image_url)
            VALUES (203, '/test-only/image.jpg');
            INSERT INTO favorites (user_id, product_id) VALUES (102, 203);
            DELETE FROM products WHERE product_id = 203;
        """)
        self.equals("Deleting an untraded product removes its images and favorites", """
            SELECT CONCAT(
              (SELECT COUNT(*) FROM product_images WHERE product_id = 203), ':',
              (SELECT COUNT(*) FROM favorites WHERE product_id = 203)
            );
        """, "0:0")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysql", default="mysql", help="Path to the mysql client executable")
    auth = parser.add_mutually_exclusive_group()
    auth.add_argument("--defaults-file", type=Path, help="Existing private MySQL client option file")
    auth.add_argument("--password-prompt", action="store_true", help="Prompt without displaying password")
    parser.add_argument("--host", help="Server hostname (defaults to client settings)")
    parser.add_argument("--port", type=int, help="Server TCP port")
    parser.add_argument("--user", help="MySQL account (root when no defaults file is supplied)")
    parser.add_argument("--protocol", choices=("TCP", "SOCKET", "PIPE", "MEMORY"))
    parser.add_argument("--shared-memory-base-name", help="Windows MySQL shared-memory server name")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    password_file: Path | None = None
    verifier: Verifier | None = None
    created_database = False
    result = 0
    database = "campus_market_verify_" + uuid.uuid4().hex
    try:
        defaults_file = args.defaults_file
        if defaults_file is not None:
            defaults_file = defaults_file.resolve(strict=True)
        if args.password_prompt:
            password = getpass.getpass("MySQL password: ")
            escaped = (password.replace("\\", "\\\\").replace('"', '\\"')
                       .replace("\n", "\\n").replace("\r", "\\r"))
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".cnf",
                                             prefix="campus-market-verify-", delete=False) as handle:
                password_file = Path(handle.name)
                handle.write(f'[client]\npassword="{escaped}"\n')
            defaults_file = password_file
            del password, escaped

        command = [args.mysql]
        command.append(f"--defaults-file={defaults_file}" if defaults_file else "--no-defaults")
        command += ["--default-character-set=utf8mb4", "--batch", "--skip-column-names",
                    "--raw", "--binary-mode", "--connect-timeout=5"]
        options = {
            "host": args.host, "port": args.port,
            "user": args.user or (None if args.defaults_file else "root"),
            "protocol": args.protocol,
            "shared-memory-base-name": args.shared_memory_base_name,
        }
        for name, value in options.items():
            if value is not None:
                command.append(f"--{name}={value}")

        project = Path(__file__).resolve().parent.parent
        scripts = []
        for filename in ("001_schema.sql", "002_seed_categories.sql"):
            source = (project / "database" / filename).read_text(encoding="utf-8-sig")
            if not re.search(r"\bcampus_market\b", source):
                raise VerificationError(f"Expected database identifier absent from {filename}")
            scripts.append(re.sub(r"\bcampus_market\b", database, source))

        verifier = Verifier(command, database)
        # Claim this unique name before running any scripts. Never reuse an existing database.
        verifier.sql(f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4 "
                     "COLLATE utf8mb4_0900_ai_ci;", use_database=False)
        created_database = True
        print(f"Temporary verification database: {database}")
        verifier.verify(*scripts)
        print(f"All {verifier.passed} checks passed.")
        print("Not tested here: application login, buyer/seller authorization, legal order "
              "transitions, or transactional business services. These still require backend code.")
    except (VerificationError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"[FAIL] {error}", file=sys.stderr)
        result = 1
    finally:
        if created_database and verifier is not None:
            # Only delete the disposable database created by this invocation.
            assert re.fullmatch(r"campus_market_verify_[0-9a-f]{32}", database)
            try:
                verifier.sql(f"DROP DATABASE `{database}`;", use_database=False)
                print("Temporary verification database removed.")
            except (VerificationError, OSError, subprocess.TimeoutExpired) as error:
                print(f"[FAIL] Cleanup failed for {database}: {error}", file=sys.stderr)
                result = 1
        if password_file is not None:
            password_file.unlink(missing_ok=True)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
