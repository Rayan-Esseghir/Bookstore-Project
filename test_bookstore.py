from pathlib import Path
import tempfile
import unittest
from bookstore import Book, BookStore, SaleRecord


class TestBook(unittest.TestCase):
    def setUp(self) -> None:
        self.book = Book("  Clean Code  ", "  Robert Martin  ", 40.0, 5, discount=10)

    # --- Initialization & String Stripping ---
    def test_valid_initialization(self) -> None:
        self.assertEqual(self.book.title, "Clean Code")
        self.assertEqual(self.book.author, "Robert Martin")
        self.assertEqual(self.book.price, 40.0)
        self.assertEqual(self.book.stock, 5)
        self.assertEqual(self.book.discount, 10.0)
        self.assertEqual(self.book.genre, "General")
        self.assertEqual(self.book.language, "fr")
        self.assertEqual(self.book.cost_price, 0.0)
        self.assertIsNone(self.book.isbn)

    def test_valid_genre_isbn_checksums_and_dz_metadata(self) -> None:
        b13 = Book(
            "Fluent Python",
            "Luciano Ramalho",
            50.0,
            3,
            genre="  Programming  ",
            isbn="978-1-4920-5635-5",
            cost_price=30.0,
            language="EN",
            publisher="  O'Reilly  ",
        )
        self.assertEqual(b13.genre, "Programming")
        self.assertEqual(b13.isbn, "9781492056355")
        self.assertEqual(b13.language, "en")
        self.assertEqual(b13.publisher, "O'Reilly")
        self.assertEqual(b13.unit_profit, 20.0)
        self.assertEqual(b13.profit_margin, 40.0)

        # ISBN-10 with numeric & 'X' check digits
        b10 = Book("C Programming", "K&R", 35.0, 2, isbn="0-13-110362-8")
        self.assertEqual(b10.isbn, "0131103628")

        b10_x = Book("Sample", "Author", 20.0, 1, isbn="0-8044-2957-x")
        self.assertEqual(b10_x.isbn, "080442957X")

        # Imported EUR cost conversion to DZD
        b_dz = Book("Nedjma", "Kateb Yacine", 1500.0, 4, language="fr", publisher="ENAG")
        converted = b_dz.set_import_cost(6.0, 146.5)
        self.assertEqual(converted, 879.0)
        self.assertEqual(b_dz.cost_price, 879.0)

    def test_invalid_title_author_genre_and_isbn_checksum(self) -> None:
        for bad_text in ["", "   ", 123, None]:
            with self.subTest(bad_text=bad_text):
                with self.assertRaises(ValueError):
                    Book(bad_text, "Author", 20.0, 1)  # type: ignore[arg-type]
                with self.assertRaises(ValueError):
                    Book("Title", bad_text, 20.0, 1)  # type: ignore[arg-type]
                with self.assertRaises(ValueError):
                    Book("Title", "Author", 20.0, 1, genre=bad_text)  # type: ignore[arg-type]

        for bad_isbn in [
            "",
            "   ",
            "12345",
            "978-149205635A",
            "12345678901234",
            "978-1492056356",  # Wrong ISBN-13 check digit
            "0-13-110362-9",   # Wrong ISBN-10 check digit
        ]:
            with self.subTest(bad_isbn=bad_isbn):
                with self.assertRaises(ValueError):
                    Book("Title", "Author", 20.0, 1, isbn=bad_isbn)

        with self.assertRaises(TypeError):
            Book("Title", "Author", 20.0, 1, isbn=9781492056355)  # type: ignore[arg-type]

    # --- Price Setter Guards ---
    def test_price_validation(self) -> None:
        self.book.price = 0
        self.assertEqual(self.book.price, 0.0)

        with self.assertRaises(ValueError):
            self.book.price = -0.01

        for bad_price in ["40", None, True, False]:
            with self.subTest(bad_price=bad_price):
                with self.assertRaises(TypeError):
                    self.book.price = bad_price  # type: ignore[assignment]

    # --- Stock Setter & Restock Guards ---
    def test_stock_validation_and_restock(self) -> None:
        self.book.stock = 0
        self.assertEqual(self.book.stock, 0)

        self.assertEqual(self.book.restock(4), 4)
        self.assertEqual(self.book.stock, 4)

        with self.assertRaises(ValueError):
            self.book.stock = -1
        with self.assertRaises(ValueError):
            self.book.restock(0)
        with self.assertRaises(ValueError):
            self.book.restock(-3)

        for bad_stock in [2.5, "5", None, True, False]:
            with self.subTest(bad_stock=bad_stock):
                with self.assertRaises(TypeError):
                    self.book.stock = bad_stock  # type: ignore[assignment]
                with self.assertRaises(TypeError):
                    self.book.restock(bad_stock)  # type: ignore[arg-type]

    # --- Discount Setter & Deleter ---
    def test_discount_validation_and_deleter(self) -> None:
        self.book.discount = 0
        self.assertEqual(self.book.discount, 0.0)
        self.book.discount = 100
        self.assertEqual(self.book.discount, 100.0)

        for out_of_range in [-1, 100.01]:
            with self.assertRaises(ValueError):
                self.book.discount = out_of_range

        for bad_type in ["10", None, True, False]:
            with self.assertRaises(TypeError):
                self.book.discount = bad_type  # type: ignore[assignment]

        self.book.discount = 25
        del self.book.discount
        self.assertEqual(self.book.discount, 0.0)

    # --- Read-Only Properties & __repr__ ---
    def test_computed_and_readonly_properties(self) -> None:
        self.assertTrue(self.book.is_available)
        self.assertEqual(self.book.final_price, 36.0)

        self.book.stock = 0
        self.assertFalse(self.book.is_available)

        with self.assertRaises(AttributeError):
            self.book.is_available = True  # type: ignore[misc]
        with self.assertRaises(AttributeError):
            self.book.final_price = 10.0  # type: ignore[misc]

    def test_repr(self) -> None:
        self.assertEqual(
            repr(self.book),
            "Book(title ='Clean Code', price=40.0, stock=5, discount=10.0)",
        )


class TestBookStore(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BookStore("  Algiers Tech Books  ")
        self.b1 = Book(
            "Clean Code",
            "Robert Martin",
            40.0,
            5,
            genre="Software",
            isbn="978-0132350884",
        )
        self.b2 = Book(
            "Fluent Python",
            "Luciano Ramalho",
            50.0,
            2,
            genre="Programming",
            isbn="978-1492056355",
        )
        self.b3 = Book(
            "Out of Print",
            "Jane Doe",
            30.0,
            0,
            genre="History",
        )

        self.store.add_book(self.b1)
        self.store.add_book(self.b2)
        self.store.add_book(self.b3)

    # --- Initialization & Read-Only Locks ---
    def test_store_init_and_readonly_locks(self) -> None:
        self.assertEqual(self.store.name, "Algiers Tech Books")
        self.assertEqual(self.store.currency, "DZD")
        self.assertEqual(self.store.revenue, 0.0)

        for bad_name in ["", "   ", 42, None]:
            with self.assertRaises(ValueError):
                BookStore(bad_name)  # type: ignore[arg-type]

        for attr in [
            "revenue",
            "books",
            "total_units",
            "total_inventory_value",
            "total_inventory_cost",
            "potential_inventory_profit",
            "net_profit",
            "available_books",
            "out_of_stock_books",
            "sales_history",
            "promo_codes",
            "customers",
            "reservations",
            "packs",
        ]:
            with self.assertRaises(AttributeError):
                setattr(self.store, attr, None)

    def test_books_returns_defensive_copy(self) -> None:
        external_list = self.store.books
        external_list.clear()
        self.assertEqual(len(self.store.books), 3)

    # --- Catalog Management ---
    def test_add_book_guards_and_isbn_uniqueness(self) -> None:
        with self.assertRaises(TypeError):
            self.store.add_book("Not a Book object")  # type: ignore[arg-type]

        duplicate_title = Book("clean code", "Another Author", 25.0, 3)
        with self.assertRaises(ValueError):
            self.store.add_book(duplicate_title)

        duplicate_isbn = Book("Different Title", "Another Author", 25.0, 3, isbn="9780132350884")
        with self.assertRaises(ValueError):
            self.store.add_book(duplicate_isbn)

    def test_get_find_isbn_and_remove_book(self) -> None:
        found = self.store.get_book("  FLUENT PYTHON  ")
        self.assertIs(found, self.b2)

        by_isbn = self.store.find_by_isbn("978-0-13-235088-4")
        self.assertIs(by_isbn, self.b1)

        with self.assertRaises(ValueError):
            self.store.find_by_isbn("978-1449373320")
        with self.assertRaises(ValueError):
            self.store.get_book("")
        with self.assertRaises(ValueError):
            self.store.get_book("Nonexistent Book")

        removed = self.store.remove_book("out of print")
        self.assertIs(removed, self.b3)
        self.assertEqual(len(self.store.books), 2)

        with self.assertRaises(ValueError):
            self.store.remove_book("Out of Print")

    def test_restock_and_update_price(self) -> None:
        new_stock = self.store.restock_book("Out of Print", 4)
        self.assertEqual(new_stock, 4)
        self.assertTrue(self.b3.is_available)

        self.store.update_price("Clean Code", 45.0)
        self.assertEqual(self.b1.price, 45.0)

    # --- Search, Filter, Sort & Low Stock ---
    def test_search_filter_and_sort(self) -> None:
        self.assertEqual(self.store.search_books("python"), [self.b2])
        self.assertEqual(self.store.search_books("978-0132350884"), [self.b1])
        self.assertEqual(self.store.search_books(genre="software"), [self.b1])
        self.assertEqual(
            self.store.search_books(min_price=35.0, max_price=45.0, in_stock_only=True),
            [self.b1],
        )

        with self.assertRaises(ValueError):
            self.store.search_books(min_price=50.0, max_price=10.0)

        sorted_by_price_desc = self.store.list_books(sort_by="price", descending=True)
        self.assertEqual(sorted_by_price_desc, [self.b2, self.b1, self.b3])

        with self.assertRaises(ValueError):
            self.store.list_books(sort_by="invalid_field")

        self.assertEqual(self.store.out_of_stock_books, [self.b3])
        self.assertEqual(self.store.low_stock_books(threshold=2), [self.b2, self.b3])
        self.assertEqual(
            self.store.low_stock_books(threshold=2, include_out_of_stock=False),
            [self.b2],
        )

    # --- Sales, Cart Checkout, Promo Codes & Refunds ---
    def test_sell_book_success_and_guards(self) -> None:
        self.b1.discount = 10  # final_price = 36.0
        paid = self.store.sell_book("clean code", 2)

        self.assertEqual(paid, 72.0)
        self.assertEqual(self.store.revenue, 72.0)
        self.assertEqual(self.b1.stock, 3)
        self.assertEqual(len(self.store.sales_history), 1)

        for bad_qty in [1.5, "2", True, False]:
            with self.assertRaises(TypeError):
                self.store.sell_book("Clean Code", bad_qty)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            self.store.sell_book("Clean Code", 0)
        with self.assertRaises(ValueError):
            self.store.sell_book("Clean Code", -2)
        with self.assertRaises(ValueError):
            self.store.sell_book("Clean Code", 4)
        with self.assertRaises(ValueError):
            self.store.sell_book("Out of Print", 1)

    def test_atomic_cart_promo_codes_and_full_refunds(self) -> None:
        self.store.add_promo_code("save20", 20)
        self.assertEqual(self.store.promo_codes, {"SAVE20": 20.0})

        with self.assertRaises(ValueError):
            self.store.sell_cart({"Clean Code": 2, "Fluent Python": 3})
        self.assertEqual(self.b1.stock, 5)
        self.assertEqual(self.b2.stock, 2)
        self.assertEqual(self.store.revenue, 0.0)

        with self.assertRaises(ValueError):
            self.store.sell_cart([("Fluent Python", 2), ("fluent python", 1)])
        self.assertEqual(self.b2.stock, 2)

        receipt = self.store.sell_cart(
            {"Clean Code": 2, "Fluent Python": 1}, promo_code="SAVE20"
        )
        self.assertIsInstance(receipt, SaleRecord)
        self.assertEqual(receipt.sale_id, "SALE-0001")
        self.assertEqual(receipt.subtotal, 130.0)
        self.assertEqual(receipt.discount_amount, 26.0)
        self.assertEqual(receipt.total, 104.0)
        self.assertEqual(self.store.revenue, 104.0)
        self.assertEqual(self.b1.stock, 3)
        self.assertEqual(self.b2.stock, 1)
        self.assertEqual(
            self.store.top_selling_books(),
            [("Clean Code", 2), ("Fluent Python", 1)],
        )

        refunded_amount = self.store.refund_sale("sale-0001")
        self.assertEqual(refunded_amount, 104.0)
        self.assertEqual(self.store.revenue, 0.0)
        self.assertEqual(self.b1.stock, 5)
        self.assertEqual(self.b2.stock, 2)
        self.assertTrue(self.store.sales_history[0].refunded)
        self.assertEqual(self.store.top_selling_books(), [])

        with self.assertRaises(ValueError):
            self.store.refund_sale("SALE-0001")

        self.store.remove_promo_code("SAVE20")
        self.assertEqual(self.store.promo_codes, {})

    def test_partial_refunds(self) -> None:
        receipt = self.store.sell_cart({"Clean Code": 2, "Fluent Python": 1})
        self.assertEqual(receipt.total, 130.0)

        part_1 = self.store.refund_sale("SALE-0001", {"Clean Code": 1})
        self.assertEqual(part_1, 40.0)
        self.assertEqual(self.store.revenue, 90.0)
        self.assertEqual(self.b1.stock, 4)
        self.assertEqual(self.store.sales_history[0].status, "partially_refunded")
        self.assertFalse(self.store.sales_history[0].refunded)

        with self.assertRaises(ValueError):
            self.store.refund_sale("SALE-0001", {"Clean Code": 2})

        part_2 = self.store.refund_sale("SALE-0001", {"Clean Code": 1, "Fluent Python": 1})
        self.assertEqual(part_2, 90.0)
        self.assertEqual(self.store.revenue, 0.0)
        self.assertEqual(self.b1.stock, 5)
        self.assertEqual(self.b2.stock, 2)
        self.assertTrue(self.store.sales_history[0].refunded)
        self.assertEqual(self.store.sales_history[0].status, "refunded")

    # --- Margin Guardrails, Net Profit, TVA & Droit de Timbre ---
    def test_cost_price_margin_guardrails_and_algerian_fiscal_rules(self) -> None:
        dz_store = BookStore(
            "Librairie Alger",
            currency="DZD",
            tax_rate=9.0,
            enforce_margin=True,
            cash_stamp_duty_rate=1.0,
            cash_stamp_threshold=300.0,
        )
        dz_store.set_exchange_rate("EUR", 145.0)
        b_book = dz_store.add_imported_book(
            "Algorithmique",
            "Thomas Cormen",
            foreign_price=20.0,
            foreign_cost=10.0,
            source_currency="EUR",
            stock=5,
            genre="Academic",
            language="fr",
        )
        self.assertEqual(b_book.cost_price, 1450.0)
        self.assertEqual(b_book.price, 2900.0)

        b_kit = Book("Coffret Calligraphie", "Artisan DZ", 1000.0, 5, genre="Stationery", cost_price=600.0)
        dz_store.add_book(b_kit)

        with self.assertRaises(ValueError):
            dz_store.apply_store_discount(60)

        # Cash purchase of Algorithmique (2900 DZD): TVA=0 (exempt), Stamp Duty = 1% (29.0 DZD) -> 2929.0 DZD
        cash_sale = dz_store.sell_cart({"Algorithmique": 1}, payment_method="cash")
        self.assertEqual(cash_sale.tax_amount, 0.0)
        self.assertEqual(cash_sale.stamp_duty, 29.0)
        self.assertEqual(cash_sale.total, 2929.0)

        # Edahabia purchase of Coffret Calligraphie (1000 DZD): TVA=9% (90.0 DZD), Stamp Duty = 0.0 -> 1090.0 DZD
        card_sale = dz_store.sell_cart({"Coffret Calligraphie": 1}, payment_method="edahabia")
        self.assertEqual(card_sale.tax_amount, 90.0)
        self.assertEqual(card_sale.stamp_duty, 0.0)
        self.assertEqual(card_sale.total, 1090.0)

        # Net profit = (2900 - 1450) + (1000 - 600) = 1850 DZD
        self.assertEqual(dz_store.net_profit, 1850.0)

    # --- Algerian Customers, Loyalty Points, Reservations, Packs & Wilaya COD ---
    def test_algerian_customers_loyalty_reservations_packs_and_cod(self) -> None:
        dz_store = BookStore(
            "Librairie Casbah",
            currency="DZD",
            points_per_currency_unit=0.1,
            point_redemption_value=1.0,
        )
        dz_store.set_wilaya_shipping("16", home_delivery_fee=400.0, stop_desk_fee=200.0)
        dz_store.set_wilaya_shipping("31", home_delivery_fee=650.0, stop_desk_fee=350.0)

        b_ar = Book(
            "ذاكرة الجسد",
            "أحلام مستغانمي",
            1500.0,
            5,
            genre="Literature",
            cost_price=900.0,
            language="ar",
            publisher="دار الآداب",
        )
        b_fr = Book(
            "Nedjma",
            "Kateb Yacine",
            1200.0,
            0,
            genre="Literature",
            cost_price=700.0,
            language="fr",
            publisher="ENAG",
        )
        dz_store.add_book(b_ar)
        dz_store.add_book(b_fr)

        client = dz_store.register_customer("Amina Benali", phone="0550 12 34 56", wilaya="16")
        self.assertEqual(client.phone, "+213550123456")
        self.assertEqual(client.wilaya, "16 - Alger")
        self.assertIs(dz_store.find_customer_by_phone("0550123456"), client)

        with self.assertRaises(ValueError):
            dz_store.register_customer("Bad Phone", phone="12345")

        res = dz_store.reserve_book(client.customer_id, "Nedjma", quantity=2)
        self.assertEqual(res.status, "pending")
        dz_store.restock_book("Nedjma", 5)
        self.assertEqual(dz_store.ready_reservations[0].reservation_id, res.reservation_id)

        fulfilled_sale = dz_store.fulfill_reservation(res.reservation_id, payment_method="cib")
        self.assertEqual(fulfilled_sale.total, 2400.0)
        self.assertEqual(client.loyalty_points, 240)
        self.assertEqual(dz_store.reservations[0].status, "fulfilled")

        dz_store.create_pack(
            "Pack Littérature Algérienne",
            {"ذاكرة الجسد": 1, "Nedjma": 1},
            pack_discount=10.0,
        )
        cod_sale = dz_store.sell_pack(
            "Pack Littérature Algérienne",
            customer_id=client.customer_id,
            redeem_points=130,
            payment_method="cash",
            delivery_method="stop_desk",
            wilaya=31,
        )
        self.assertEqual(cod_sale.status, "pending_delivery")
        self.assertEqual(cod_sale.wilaya, "31 - Oran")
        self.assertEqual(cod_sale.shipping_fee, 350.0)
        self.assertEqual(cod_sale.total, 2650.0)
        self.assertEqual(dz_store.revenue, 2400.0)

        dz_store.confirm_cod_delivery(cod_sale.sale_id)
        self.assertEqual(dz_store.revenue, 5050.0)

        dz_store.activate_book_fair_mode(discount=15.0)
        self.assertEqual(b_ar.discount, 15.0)
        dz_store.deactivate_book_fair_mode()
        self.assertEqual(b_ar.discount, 0.0)

        receipt_txt = dz_store.format_receipt(cod_sale.sale_id)
        self.assertIn("31 - Oran", receipt_txt)
        self.assertIn("2,650.00 DZD", receipt_txt)

    # --- CSV Import/Export, JSON & SQLite Persistence ---
    def test_csv_json_and_sqlite_persistence(self) -> None:
        self.store.add_promo_code("DEV10", 10)
        self.store.register_customer("Karim Hadj", phone="0661998877", wilaya="Constantine")
        self.store.sell_book("Clean Code", 1, promo_code="DEV10", payment_method="cib")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)

            csv_path = tmp / "catalog.csv"
            sales_csv = tmp / "sales.csv"
            self.store.export_catalog_csv(csv_path)
            self.store.export_sales_csv(sales_csv)
            self.assertTrue(sales_csv.exists())

            csv_store = BookStore("Imported CSV Store")
            stats = csv_store.import_catalog_csv(csv_path)
            self.assertEqual(stats, {"added": 3, "updated": 0})
            self.assertEqual(csv_store.find_by_isbn("978-0132350884").stock, 4)

            json_path = tmp / "store.json"
            self.store.save_to_file(json_path)
            from_json = BookStore.load_from_file(json_path)
            self.assertEqual(from_json.revenue, 36.0)
            self.assertEqual(len(from_json.customers), 1)

            db_path = tmp / "store.db"
            self.store.save_to_sqlite(db_path)
            from_db = BookStore.load_from_sqlite(db_path)
            self.assertEqual(from_db.name, self.store.name)
            self.assertEqual(from_db.revenue, 36.0)
            self.assertEqual(from_db.total_units, 6)
            self.assertEqual(from_db.promo_codes, {"DEV10": 10.0})
            self.assertEqual(len(from_db.sales_history), 1)
            self.assertEqual(from_db.customers[0].wilaya, "25 - Constantine")
            self.assertEqual(from_db.find_by_isbn("978-0132350884").stock, 4)

    def test_analytics_and_store_discount(self) -> None:
        self.assertEqual(self.store.total_units, 7)
        self.assertEqual(self.store.total_inventory_value, 300.0)
        self.assertEqual(self.store.available_books, [self.b1, self.b2])

        self.store.apply_store_discount(20)
        self.assertEqual(self.store.total_inventory_value, 240.0)

        self.store.clear_store_discount()
        self.assertEqual(self.store.total_inventory_value, 300.0)

        with self.assertRaises(ValueError):
            self.store.apply_store_discount(150)

    def test_repr(self) -> None:
        self.assertEqual(
            repr(self.store),
            "Bookstore(name='Algiers Tech Books', titles=3, revenue=0.0)",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
