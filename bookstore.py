from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import re
import sqlite3
from typing import Any


# Complete Algerian Wilayas (codes 01-58 + 11 newly promoted wilayas 59-69)
ALGERIAN_WILAYAS: dict[str, str] = {
    "01": "Adrar",
    "02": "Chlef",
    "03": "Laghouat",
    "04": "Oum El Bouaghi",
    "05": "Batna",
    "06": "Béjaïa",
    "07": "Biskra",
    "08": "Béchar",
    "09": "Blida",
    "10": "Bouira",
    "11": "Tamanrasset",
    "12": "Tébessa",
    "13": "Tlemcen",
    "14": "Tiaret",
    "15": "Tizi Ouzou",
    "16": "Alger",
    "17": "Djelfa",
    "18": "Jijel",
    "19": "Sétif",
    "20": "Saïda",
    "21": "Skikda",
    "22": "Sidi Bel Abbès",
    "23": "Annaba",
    "24": "Guelma",
    "25": "Constantine",
    "26": "Médéa",
    "27": "Mostaganem",
    "28": "M'Sila",
    "29": "Mascara",
    "30": "Ouargla",
    "31": "Oran",
    "32": "El Bayadh",
    "33": "Illizi",
    "34": "Bordj Bou Arréridj",
    "35": "Boumerdès",
    "36": "El Tarf",
    "37": "Tindouf",
    "38": "Tissemsilt",
    "39": "El Oued",
    "40": "Khenchela",
    "41": "Souk Ahras",
    "42": "Tipaza",
    "43": "Mila",
    "44": "Aïn Defla",
    "45": "Naâma",
    "46": "Aïn Témouchent",
    "47": "Ghardaïa",
    "48": "Relizane",
    "49": "Timimoun",
    "50": "Bordj Badji Mokhtar",
    "51": "Ouled Djellal",
    "52": "Béni Abbès",
    "53": "In Salah",
    "54": "In Guezzam",
    "55": "Touggourt",
    "56": "Djanet",
    "57": "El M'Ghair",
    "58": "El Meniaa",
    "59": "Aflou",
    "60": "Barika",
    "61": "Ksar Chellala",
    "62": "Messaad",
    "63": "Aïn Oussera",
    "64": "Boussaâda",
    "65": "El Abiodh Sidi Cheikh",
    "66": "El Kantara",
    "67": "Bir El Ater",
    "68": "Ksar El Boukhari",
    "69": "El Aricha",
}

SUPPORTED_PAYMENT_METHODS: set[str] = {
    "cash",
    "especes",
    "cib",
    "edahabia",
    "baridimob",
    "card",
    "virement",
}

ELECTRONIC_PAYMENT_METHODS: set[str] = {
    "cib",
    "edahabia",
    "baridimob",
    "card",
    "virement",
}

SUPPORTED_DELIVERY_METHODS: set[str] = {
    "in_store",
    "stop_desk",
    "home_delivery",
}


def _normalize_isbn(isbn: str) -> str:
    """Validate and normalize an ISBN-10 or ISBN-13 with full check-digit verification."""
    if not isinstance(isbn, str):
        raise TypeError("ISBN must be a string")
    cleaned = isbn.replace("-", "").replace(" ", "").strip().upper()
    if not cleaned:
        raise ValueError("ISBN must be a non-empty string")

    if len(cleaned) == 10:
        if not (cleaned[:9].isdigit() and (cleaned[9].isdigit() or cleaned[9] == "X")):
            raise ValueError("ISBN must be a valid 10- or 13-digit identifier")
        total = 0
        for idx, ch in enumerate(cleaned):
            val = 10 if ch == "X" else int(ch)
            total += val * (10 - idx)
        if total % 11 != 0:
            raise ValueError("Invalid ISBN-10 check digit")
        return cleaned

    if len(cleaned) == 13 and cleaned.isdigit():
        total = 0
        for idx, ch in enumerate(cleaned[:12]):
            weight = 1 if idx % 2 == 0 else 3
            total += int(ch) * weight
        expected_check = (10 - (total % 10)) % 10
        if int(cleaned[12]) != expected_check:
            raise ValueError("Invalid ISBN-13 check digit")
        return cleaned

    raise ValueError("ISBN must be a valid 10- or 13-digit identifier")


def _normalize_dz_phone(phone: str) -> str:
    """Validate and normalize an Algerian (+213 / 05, 06, 07) or international phone number."""
    if not isinstance(phone, str) or not phone.strip():
        raise ValueError("Phone number must be a non-empty string")
    compact = re.sub(r"[\s\-\.\(\)]", "", phone.strip())
    if compact.startswith("00"):
        compact = "+" + compact[2:]

    # Local Algerian mobile (05/06/07 + 8 digits) or landline (02/03/04 + 7 digits)
    if re.fullmatch(r"0[567]\d{8}", compact):
        return "+213" + compact[1:]
    if re.fullmatch(r"0[234]\d{7}", compact):
        return "+213" + compact[1:]
    if re.fullmatch(r"\+213[567]\d{8}", compact):
        return compact
    if re.fullmatch(r"\+213[234]\d{7}", compact):
        return compact
    # General E.164 international fallback
    if re.fullmatch(r"\+[1-9]\d{7,14}", compact):
        return compact
    raise ValueError(f"Invalid Algerian or international phone number: {phone!r}")


def _normalize_wilaya(wilaya: str | int) -> str:
    """Resolve an Algerian wilaya code ('16', 16) or name ('Alger') to '16 - Alger'."""
    if isinstance(wilaya, bool):
        raise TypeError("Wilaya must be a string or integer code")
    if isinstance(wilaya, int):
        code = f"{wilaya:02d}"
        if code in ALGERIAN_WILAYAS:
            return f"{code} - {ALGERIAN_WILAYAS[code]}"
        raise ValueError(f"Unknown Algerian wilaya code: {wilaya}")
    if not isinstance(wilaya, str) or not wilaya.strip():
        raise ValueError("Wilaya must be a non-empty string or code")

    raw = wilaya.strip()
    code_match = re.match(r"^(\d{1,2})(?:\s*-\s*(.+))?$", raw)
    if code_match:
        code = f"{int(code_match.group(1)):02d}"
        if code in ALGERIAN_WILAYAS:
            return f"{code} - {ALGERIAN_WILAYAS[code]}"
        raise ValueError(f"Unknown Algerian wilaya code: {wilaya!r}")

    lowered = raw.lower()
    for code, name in ALGERIAN_WILAYAS.items():
        if name.lower() == lowered:
            return f"{code} - {name}"
    raise ValueError(f"Unknown Algerian wilaya: {wilaya!r}")


@dataclass(frozen=True)
class SaleItem:
    title: str
    quantity: int
    unit_price: float
    subtotal: float
    unit_cost: float = 0.0
    tax_amount: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "subtotal": self.subtotal,
            "unit_cost": self.unit_cost,
            "tax_amount": self.tax_amount,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SaleItem:
        return cls(
            title=str(data["title"]),
            quantity=int(data["quantity"]),
            unit_price=float(data["unit_price"]),
            subtotal=float(data["subtotal"]),
            unit_cost=float(data.get("unit_cost", 0.0)),
            tax_amount=float(data.get("tax_amount", 0.0)),
        )


@dataclass(frozen=True)
class SaleRecord:
    sale_id: str
    timestamp: str
    items: tuple[SaleItem, ...]
    subtotal: float
    promo_code: str | None
    discount_amount: float
    total: float
    refunded: bool = False
    tax_amount: float = 0.0
    stamp_duty: float = 0.0
    shipping_fee: float = 0.0
    payment_method: str = "cash"
    delivery_method: str = "in_store"
    wilaya: str | None = None
    customer_id: str | None = None
    loyalty_points_used: int = 0
    loyalty_discount: float = 0.0
    loyalty_points_earned: int = 0
    status: str = "completed"
    refunded_amount: float = 0.0
    refunded_items: tuple[tuple[str, int], ...] = ()

    @property
    def refunded_quantities(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for title, qty in self.refunded_items:
            counts[title] = counts.get(title, 0) + qty
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "sale_id": self.sale_id,
            "timestamp": self.timestamp,
            "items": [item.to_dict() for item in self.items],
            "subtotal": self.subtotal,
            "promo_code": self.promo_code,
            "discount_amount": self.discount_amount,
            "total": self.total,
            "refunded": self.refunded,
            "tax_amount": self.tax_amount,
            "stamp_duty": self.stamp_duty,
            "shipping_fee": self.shipping_fee,
            "payment_method": self.payment_method,
            "delivery_method": self.delivery_method,
            "wilaya": self.wilaya,
            "customer_id": self.customer_id,
            "loyalty_points_used": self.loyalty_points_used,
            "loyalty_discount": self.loyalty_discount,
            "loyalty_points_earned": self.loyalty_points_earned,
            "status": self.status,
            "refunded_amount": self.refunded_amount,
            "refunded_items": [[t, q] for t, q in self.refunded_items],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SaleRecord:
        refunded_flag = bool(data.get("refunded", False))
        default_status = "refunded" if refunded_flag else "completed"
        raw_ref_items = data.get("refunded_items", [])
        ref_items = tuple((str(pair[0]), int(pair[1])) for pair in raw_ref_items)
        return cls(
            sale_id=str(data["sale_id"]),
            timestamp=str(data["timestamp"]),
            items=tuple(SaleItem.from_dict(item) for item in data["items"]),
            subtotal=float(data["subtotal"]),
            promo_code=data.get("promo_code"),
            discount_amount=float(data["discount_amount"]),
            total=float(data["total"]),
            refunded=refunded_flag,
            tax_amount=float(data.get("tax_amount", 0.0)),
            stamp_duty=float(data.get("stamp_duty", 0.0)),
            shipping_fee=float(data.get("shipping_fee", 0.0)),
            payment_method=str(data.get("payment_method", "cash")),
            delivery_method=str(data.get("delivery_method", "in_store")),
            wilaya=data.get("wilaya"),
            customer_id=data.get("customer_id"),
            loyalty_points_used=int(data.get("loyalty_points_used", 0)),
            loyalty_discount=float(data.get("loyalty_discount", 0.0)),
            loyalty_points_earned=int(data.get("loyalty_points_earned", 0)),
            status=str(data.get("status", default_status)),
            refunded_amount=float(
                data.get("refunded_amount", float(data["total"]) if refunded_flag else 0.0)
            ),
            refunded_items=ref_items,
        )


@dataclass
class Customer:
    customer_id: str
    name: str
    phone: str | None = None
    email: str | None = None
    wilaya: str | None = None
    loyalty_points: int = 0
    purchase_ids: list[str] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.customer_id, str) or not self.customer_id.strip():
            raise ValueError("customer_id must be a non-empty string")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Customer name must be a non-empty string")
        self.customer_id = self.customer_id.strip()
        self.name = self.name.strip()
        if self.phone is not None:
            self.phone = _normalize_dz_phone(self.phone)
        if self.email is not None:
            if not isinstance(self.email, str) or "@" not in self.email.strip():
                raise ValueError("Invalid email address")
            self.email = self.email.strip().lower()
        if self.wilaya is not None:
            self.wilaya = _normalize_wilaya(self.wilaya)
        if isinstance(self.loyalty_points, bool) or not isinstance(self.loyalty_points, int) or self.loyalty_points < 0:
            raise ValueError("loyalty_points must be a non-negative integer")
        if self.purchase_ids is None:
            self.purchase_ids = []

    def to_dict(self) -> dict[str, Any]:
        return {
            "customer_id": self.customer_id,
            "name": self.name,
            "phone": self.phone,
            "email": self.email,
            "wilaya": self.wilaya,
            "loyalty_points": self.loyalty_points,
            "purchase_ids": list(self.purchase_ids or []),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Customer:
        return cls(
            customer_id=data["customer_id"],
            name=data["name"],
            phone=data.get("phone"),
            email=data.get("email"),
            wilaya=data.get("wilaya"),
            loyalty_points=int(data.get("loyalty_points", 0)),
            purchase_ids=list(data.get("purchase_ids", [])),
        )


@dataclass(frozen=True)
class Reservation:
    reservation_id: str
    customer_id: str
    title: str
    quantity: int
    created_at: str
    status: str = "pending"

    def to_dict(self) -> dict[str, Any]:
        return {
            "reservation_id": self.reservation_id,
            "customer_id": self.customer_id,
            "title": self.title,
            "quantity": self.quantity,
            "created_at": self.created_at,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Reservation:
        return cls(
            reservation_id=str(data["reservation_id"]),
            customer_id=str(data["customer_id"]),
            title=str(data["title"]),
            quantity=int(data["quantity"]),
            created_at=str(data["created_at"]),
            status=str(data.get("status", "pending")),
        )


@dataclass(frozen=True)
class BookPack:
    name: str
    items: tuple[tuple[str, int], ...]
    pack_discount: float = 10.0
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "items": [[t, q] for t, q in self.items],
            "pack_discount": self.pack_discount,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BookPack:
        return cls(
            name=str(data["name"]),
            items=tuple((str(t), int(q)) for t, q in data["items"]),
            pack_discount=float(data.get("pack_discount", 10.0)),
            description=str(data.get("description", "")),
        )


class Book:
    def __init__(
        self,
        title: str,
        author: str,
        price: float,
        stock: int,
        discount: float = 0.0,
        genre: str = "General",
        isbn: str | None = None,
        cost_price: float = 0.0,
        language: str = "fr",
        publisher: str | None = None,
        original_title: str | None = None,
        tax_exempt: bool | None = None,
    ) -> None:
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Title must be a non-empty string")
        if not isinstance(author, str) or not author.strip():
            raise ValueError("Author must be a non-empty string")
        if not isinstance(genre, str) or not genre.strip():
            raise ValueError("Genre must be a non-empty string")
        if not isinstance(language, str) or not language.strip():
            raise ValueError("Language must be a non-empty string")
        if publisher is not None and (not isinstance(publisher, str) or not publisher.strip()):
            raise ValueError("Publisher must be a non-empty string when provided")
        if original_title is not None and (
            not isinstance(original_title, str) or not original_title.strip()
        ):
            raise ValueError("Original title must be a non-empty string when provided")
        if tax_exempt is not None and not isinstance(tax_exempt, bool):
            raise TypeError("tax_exempt must be a boolean or None")

        self.title: str = title.strip()
        self.author: str = author.strip()
        self.genre: str = genre.strip()
        self.language: str = language.strip().lower()
        self.publisher: str | None = publisher.strip() if publisher is not None else None
        self.original_title: str | None = (
            original_title.strip() if original_title is not None else None
        )
        self.tax_exempt: bool | None = tax_exempt
        self.isbn: str | None = _normalize_isbn(isbn) if isbn is not None else None

        self.cost_price = cost_price  # Triggers @cost_price.setter
        self.price = price            # Triggers @price.setter
        self.stock = stock            # Triggers @stock.setter
        self.discount = discount      # Triggers @discount.setter

    # --- COST PRICE ---
    @property
    def cost_price(self) -> float:
        return self._cost_price

    @cost_price.setter
    def cost_price(self, value: float) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError("Cost price must be a number")
        if value < 0:
            raise ValueError("Cost price cannot be negative")
        self._cost_price = float(value)

    def set_import_cost(
        self, foreign_cost: float, exchange_rate: float
    ) -> float:
        """Convert an imported supplier unit cost (e.g., EUR/USD) into store currency (DZD)."""
        if isinstance(foreign_cost, bool) or not isinstance(foreign_cost, (int, float)) or foreign_cost < 0:
            raise ValueError("foreign_cost must be a non-negative number")
        if isinstance(exchange_rate, bool) or not isinstance(exchange_rate, (int, float)) or exchange_rate <= 0:
            raise ValueError("exchange_rate must be a positive number")
        self.cost_price = round(float(foreign_cost) * float(exchange_rate), 2)
        return self._cost_price

    # --- PRICE ---
    @property
    def price(self) -> float:
        return self._price

    @price.setter
    def price(self, value: float) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError("Price must be a number")
        if value < 0:
            raise ValueError("Price cannot be negative")
        self._price = float(value)

    # --- STOCK ---
    @property
    def stock(self) -> int:
        return self._stock

    @stock.setter
    def stock(self, value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("Stock must be an integer")
        if value < 0:
            raise ValueError("Stock cannot be negative")
        self._stock = value

    def restock(self, quantity: int) -> int:
        if isinstance(quantity, bool) or not isinstance(quantity, int):
            raise TypeError("Quantity must be an integer")
        if quantity <= 0:
            raise ValueError("Quantity must be a strictly positive integer")
        self._stock += quantity
        return self._stock

    # --- DISCOUNT ---
    @property
    def discount(self) -> float:
        return self._discount

    @discount.setter
    def discount(self, value: float) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError("discount must be a number")
        if value > 100 or value < 0:
            raise ValueError("discount must be between 0 and 100")
        self._discount = float(value)

    @discount.deleter
    def discount(self) -> None:
        self._discount = 0.0

    # --- READ-ONLY PROPERTIES ---
    @property
    def is_available(self) -> bool:
        return self._stock > 0

    @property
    def final_price(self) -> float:
        return round(self._price * (1 - self._discount / 100), 2)

    @property
    def unit_profit(self) -> float:
        return round(self.final_price - self._cost_price, 2)

    @property
    def profit_margin(self) -> float:
        if self.final_price <= 0:
            return 0.0
        return round(((self.final_price - self._cost_price) / self.final_price) * 100, 2)

    # --- SERIALIZATION ---
    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "author": self.author,
            "price": self.price,
            "stock": self.stock,
            "discount": self.discount,
            "genre": self.genre,
            "isbn": self.isbn,
            "cost_price": self.cost_price,
            "language": self.language,
            "publisher": self.publisher,
            "original_title": self.original_title,
            "tax_exempt": self.tax_exempt,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Book:
        return cls(
            title=data["title"],
            author=data["author"],
            price=data["price"],
            stock=data["stock"],
            discount=data.get("discount", 0.0),
            genre=data.get("genre", "General"),
            isbn=data.get("isbn"),
            cost_price=data.get("cost_price", 0.0),
            language=data.get("language", "fr"),
            publisher=data.get("publisher"),
            original_title=data.get("original_title"),
            tax_exempt=data.get("tax_exempt"),
        )

    def __repr__(self) -> str:
        return (
            f"Book(title ={self.title!r}, price={self.price}, "
            f"stock={self.stock}, discount={self.discount})"
        )


class BookStore:
    def __init__(
        self,
        name: str,
        currency: str = "DZD",
        tax_rate: float = 0.0,
        enforce_margin: bool = True,
        cash_stamp_duty_rate: float = 0.0,
        cash_stamp_threshold: float = 300.0,
        points_per_currency_unit: float = 0.01,
        point_redemption_value: float = 1.0,
    ) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name must be a non-empty string")
        if not isinstance(currency, str) or not currency.strip():
            raise ValueError("currency must be a non-empty string")
        if isinstance(tax_rate, bool) or not isinstance(tax_rate, (int, float)) or not (0 <= tax_rate <= 100):
            raise ValueError("tax_rate must be between 0 and 100")
        if isinstance(cash_stamp_duty_rate, bool) or not isinstance(cash_stamp_duty_rate, (int, float)) or not (0 <= cash_stamp_duty_rate <= 100):
            raise ValueError("cash_stamp_duty_rate must be between 0 and 100")
        if isinstance(cash_stamp_threshold, bool) or not isinstance(cash_stamp_threshold, (int, float)) or cash_stamp_threshold < 0:
            raise ValueError("cash_stamp_threshold must be non-negative")

        self.name: str = name.strip()
        self.currency: str = currency.strip().upper()
        self.tax_rate: float = float(tax_rate)
        self.enforce_margin: bool = bool(enforce_margin)
        self.cash_stamp_duty_rate: float = float(cash_stamp_duty_rate)
        self.cash_stamp_threshold: float = float(cash_stamp_threshold)
        self.points_per_currency_unit: float = float(points_per_currency_unit)
        self.point_redemption_value: float = float(point_redemption_value)

        # In Algeria, cultural/educational books are typically TVA-exempt by default
        self._tax_exempt_genres: set[str] = {
            "books",
            "literature",
            "academic",
            "school",
            "scolaire",
            "universitaire",
            "religious",
        }

        self._books: dict[str, Book] = {}
        self._revenue: float = 0.0
        self._sales: list[SaleRecord] = []
        self._promo_codes: dict[str, float] = {}
        self._sale_counter: int = 0

        self._exchange_rates: dict[str, float] = {self.currency: 1.0}

        self._wilaya_shipping: dict[str, tuple[float, float]] = {}
        self.default_home_delivery_fee: float = 600.0
        self.default_stop_desk_fee: float = 350.0
        self.free_shipping_threshold: float | None = None

        self._customers: dict[str, Customer] = {}
        self._customer_counter: int = 0
        self._reservations: list[Reservation] = []
        self._reservation_counter: int = 0
        self._packs: dict[str, BookPack] = {}
        self._pre_fair_discounts: dict[str, float] | None = None

    # --- READ-ONLY PROPERTIES ---
    @property
    def revenue(self) -> float:
        return round(self._revenue, 2)

    @property
    def books(self) -> list[Book]:
        return list(self._books.values())

    @property
    def total_units(self) -> int:
        return sum(book.stock for book in self._books.values())

    @property
    def total_inventory_value(self) -> float:
        return round(
            sum(book.final_price * book.stock for book in self._books.values()), 2
        )

    @property
    def total_inventory_cost(self) -> float:
        return round(
            sum(book.cost_price * book.stock for book in self._books.values()), 2
        )

    @property
    def potential_inventory_profit(self) -> float:
        return round(self.total_inventory_value - self.total_inventory_cost, 2)

    @property
    def net_profit(self) -> float:
        """Net merchandise profit across collected/non-refunded sales."""
        total_profit = 0.0
        for sale in self._sales:
            if sale.status in {"refunded", "returned", "pending_delivery"}:
                continue
            refunded_map = sale.refunded_quantities
            gross_merch = 0.0
            cogs = 0.0
            for item in sale.items:
                net_qty = max(0, item.quantity - refunded_map.get(item.title, 0))
                gross_merch += item.unit_price * net_qty
                cogs += item.unit_cost * net_qty
            if sale.subtotal > 0:
                kept_ratio = gross_merch / sale.subtotal
                effective_discounts = (sale.discount_amount + sale.loyalty_discount) * kept_ratio
            else:
                effective_discounts = 0.0
            total_profit += (gross_merch - effective_discounts) - cogs
        return round(total_profit, 2)

    @property
    def available_books(self) -> list[Book]:
        return [book for book in self._books.values() if book.is_available]

    @property
    def out_of_stock_books(self) -> list[Book]:
        return [book for book in self._books.values() if not book.is_available]

    @property
    def sales_history(self) -> list[SaleRecord]:
        return list(self._sales)

    @property
    def promo_codes(self) -> dict[str, float]:
        return dict(self._promo_codes)

    @property
    def customers(self) -> list[Customer]:
        return list(self._customers.values())

    @property
    def reservations(self) -> list[Reservation]:
        return list(self._reservations)

    @property
    def ready_reservations(self) -> list[Reservation]:
        return [r for r in self._reservations if r.status == "ready"]

    @property
    def packs(self) -> list[BookPack]:
        return list(self._packs.values())

    @property
    def tax_exempt_genres(self) -> set[str]:
        return set(self._tax_exempt_genres)

    # --- CURRENCY & IMPORT EXCHANGE RATES ---
    def set_exchange_rate(self, currency: str, rate_to_store_currency: float) -> None:
        if not isinstance(currency, str) or not currency.strip():
            raise ValueError("currency must be a non-empty string")
        if (
            isinstance(rate_to_store_currency, bool)
            or not isinstance(rate_to_store_currency, (int, float))
            or rate_to_store_currency <= 0
        ):
            raise ValueError("exchange rate must be a positive number")
        self._exchange_rates[currency.strip().upper()] = float(rate_to_store_currency)

    def get_exchange_rate(self, currency: str) -> float:
        code = currency.strip().upper()
        if code not in self._exchange_rates:
            raise ValueError(f"Exchange rate for {code!r} is not configured")
        return self._exchange_rates[code]

    def add_imported_book(
        self,
        title: str,
        author: str,
        foreign_price: float,
        foreign_cost: float,
        source_currency: str,
        stock: int,
        retail_markup_multiplier: float = 1.0,
        **book_kwargs: Any,
    ) -> Book:
        """Create and add an imported book using the store's configured FX rate (e.g. EUR -> DZD)."""
        rate = self.get_exchange_rate(source_currency)
        dzd_cost = round(float(foreign_cost) * rate, 2)
        dzd_price = round(float(foreign_price) * rate * float(retail_markup_multiplier), 2)
        book = Book(
            title=title,
            author=author,
            price=dzd_price,
            stock=stock,
            cost_price=dzd_cost,
            **book_kwargs,
        )
        self.add_book(book)
        return book

    # --- TAX & WILAYA SHIPPING CONFIGURATION ---
    def add_tax_exempt_genre(self, genre: str) -> None:
        if not isinstance(genre, str) or not genre.strip():
            raise ValueError("genre must be a non-empty string")
        self._tax_exempt_genres.add(genre.strip().lower())

    def remove_tax_exempt_genre(self, genre: str) -> None:
        self._tax_exempt_genres.discard(genre.strip().lower())

    def _is_book_tax_exempt(self, book: Book) -> bool:
        if book.tax_exempt is not None:
            return book.tax_exempt
        return book.genre.lower() in self._tax_exempt_genres

    def set_wilaya_shipping(
        self, wilaya: str | int, home_delivery_fee: float, stop_desk_fee: float
    ) -> str:
        normalized = _normalize_wilaya(wilaya)
        if home_delivery_fee < 0 or stop_desk_fee < 0:
            raise ValueError("Shipping fees cannot be negative")
        self._wilaya_shipping[normalized] = (float(home_delivery_fee), float(stop_desk_fee))
        return normalized

    def get_shipping_fee(
        self,
        delivery_method: str,
        wilaya: str | int | None = None,
        order_amount: float = 0.0,
    ) -> float:
        method = delivery_method.strip().lower()
        if method not in SUPPORTED_DELIVERY_METHODS:
            raise ValueError(f"Unsupported delivery method: {delivery_method!r}")
        if method == "in_store":
            return 0.0
        if wilaya is None:
            raise ValueError("wilaya is required for stop_desk or home_delivery")
        normalized = _normalize_wilaya(wilaya)
        if (
            self.free_shipping_threshold is not None
            and order_amount >= self.free_shipping_threshold
        ):
            return 0.0
        home_fee, desk_fee = self._wilaya_shipping.get(
            normalized,
            (self.default_home_delivery_fee, self.default_stop_desk_fee),
        )
        return home_fee if method == "home_delivery" else desk_fee

    # --- CATALOG MANAGEMENT ---
    def add_book(self, book: Book) -> None:
        if not isinstance(book, Book):
            raise TypeError("the entry must be a book")
        key = book.title.lower()
        if key in self._books:
            raise ValueError("book already exists in catalog")
        if book.isbn is not None and any(
            existing.isbn == book.isbn for existing in self._books.values()
        ):
            raise ValueError("book with this ISBN already exists in catalog")
        self._books[key] = book

    def get_book(self, title: str) -> Book:
        if not isinstance(title, str) or not title.strip():
            raise ValueError("title must be a non-empty string")
        key = title.strip().lower()
        if key not in self._books:
            raise ValueError(f"the book {title} not found")
        return self._books[key]

    def find_by_isbn(self, isbn: str) -> Book:
        normalized = _normalize_isbn(isbn)
        for book in self._books.values():
            if book.isbn == normalized:
                return book
        raise ValueError(f"book with ISBN {isbn} not found")

    def remove_book(self, title: str) -> Book:
        if not isinstance(title, str) or not title.strip():
            raise ValueError("title must be a non-empty string")
        key = title.strip().lower()
        if key not in self._books:
            raise ValueError("book not found")
        return self._books.pop(key)

    def restock_book(self, title: str, quantity: int) -> int:
        book = self.get_book(title)
        new_stock = book.restock(quantity)
        self._update_reservations_for_book(book)
        return new_stock

    def update_price(self, title: str, new_price: float) -> None:
        book = self.get_book(title)
        book.price = new_price

    # --- CUSTOMERS & LOYALTY ---
    def register_customer(
        self,
        name: str,
        phone: str | None = None,
        email: str | None = None,
        wilaya: str | int | None = None,
        loyalty_points: int = 0,
    ) -> Customer:
        normalized_phone = _normalize_dz_phone(phone) if phone is not None else None
        if normalized_phone is not None and any(
            c.phone == normalized_phone for c in self._customers.values()
        ):
            raise ValueError(f"A customer with phone {normalized_phone} is already registered")
        normalized_wilaya = _normalize_wilaya(wilaya) if wilaya is not None else None
        self._customer_counter += 1
        cid = f"CUST-{self._customer_counter:04d}"
        customer = Customer(
            customer_id=cid,
            name=name,
            phone=normalized_phone,
            email=email,
            wilaya=normalized_wilaya,
            loyalty_points=loyalty_points,
        )
        self._customers[cid] = customer
        return customer

    def get_customer(self, customer_id: str) -> Customer:
        if not isinstance(customer_id, str) or not customer_id.strip():
            raise ValueError("customer_id must be a non-empty string")
        cid = customer_id.strip().upper()
        if cid not in self._customers:
            raise ValueError(f"Customer {customer_id!r} not found")
        return self._customers[cid]

    def find_customer_by_phone(self, phone: str) -> Customer:
        normalized = _normalize_dz_phone(phone)
        for customer in self._customers.values():
            if customer.phone == normalized:
                return customer
        raise ValueError(f"No customer found with phone {phone!r}")

    # --- RESERVATIONS & WAITLISTS ---
    def reserve_book(
        self, customer_id: str, title: str, quantity: int = 1
    ) -> Reservation:
        customer = self.get_customer(customer_id)
        book = self.get_book(title)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a strictly positive integer")

        self._reservation_counter += 1
        allocated = sum(
            r.quantity
            for r in self._reservations
            if r.title.lower() == book.title.lower() and r.status == "ready"
        )
        available_unreserved = max(0, book.stock - allocated)
        status = "ready" if available_unreserved >= quantity else "pending"
        reservation = Reservation(
            reservation_id=f"RES-{self._reservation_counter:04d}",
            customer_id=customer.customer_id,
            title=book.title,
            quantity=quantity,
            created_at=datetime.now(timezone.utc).isoformat(),
            status=status,
        )
        self._reservations.append(reservation)
        return reservation

    def _update_reservations_for_book(self, book: Book) -> list[Reservation]:
        """Promote pending reservations to 'ready' in FIFO order as stock becomes available."""
        allocated = sum(
            r.quantity
            for r in self._reservations
            if r.title.lower() == book.title.lower() and r.status == "ready"
        )
        available_for_waitlist = max(0, book.stock - allocated)
        newly_ready: list[Reservation] = []

        for idx, res in enumerate(self._reservations):
            if res.title.lower() == book.title.lower() and res.status == "pending":
                if available_for_waitlist >= res.quantity:
                    updated = replace(res, status="ready")
                    self._reservations[idx] = updated
                    available_for_waitlist -= res.quantity
                    newly_ready.append(updated)
        return newly_ready

    def get_reservations(
        self, title: str | None = None, status: str | None = None
    ) -> list[Reservation]:
        results = self._reservations
        if title is not None:
            t_low = title.strip().lower()
            results = [r for r in results if r.title.lower() == t_low]
        if status is not None:
            s_low = status.strip().lower()
            results = [r for r in results if r.status == s_low]
        return list(results)

    def cancel_reservation(self, reservation_id: str) -> None:
        target = reservation_id.strip().upper()
        for idx, res in enumerate(self._reservations):
            if res.reservation_id.upper() == target:
                if res.status in {"fulfilled", "cancelled"}:
                    raise ValueError(f"Reservation {res.reservation_id} is already {res.status}")
                self._reservations[idx] = replace(res, status="cancelled")
                book = self._books.get(res.title.lower())
                if book is not None:
                    self._update_reservations_for_book(book)
                return
        raise ValueError(f"Reservation {reservation_id!r} not found")

    def fulfill_reservation(
        self,
        reservation_id: str,
        promo_code: str | None = None,
        payment_method: str = "cash",
        delivery_method: str = "in_store",
        wilaya: str | int | None = None,
    ) -> SaleRecord:
        target = reservation_id.strip().upper()
        for idx, res in enumerate(self._reservations):
            if res.reservation_id.upper() == target:
                if res.status not in {"pending", "ready"}:
                    raise ValueError(f"Cannot fulfill reservation in status {res.status!r}")
                customer = self.get_customer(res.customer_id)
                chosen_wilaya = wilaya if wilaya is not None else customer.wilaya
                record = self.sell_cart(
                    [(res.title, res.quantity)],
                    promo_code=promo_code,
                    customer_id=res.customer_id,
                    payment_method=payment_method,
                    delivery_method=delivery_method,
                    wilaya=chosen_wilaya,
                )
                self._reservations[idx] = replace(res, status="fulfilled")
                return record
        raise ValueError(f"Reservation {reservation_id!r} not found")

    # --- SCHOOL & UNIVERSITY PACKS ---
    def create_pack(
        self,
        name: str,
        items: dict[str, int] | list[tuple[str, int]],
        pack_discount: float = 10.0,
        description: str = "",
    ) -> BookPack:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Pack name must be a non-empty string")
        if isinstance(pack_discount, bool) or not isinstance(pack_discount, (int, float)) or not (0 <= pack_discount <= 100):
            raise ValueError("pack_discount must be between 0 and 100")

        pairs = list(items.items()) if isinstance(items, dict) else list(items)
        if not pairs:
            raise ValueError("Pack must contain at least one book")

        normalized_items: dict[str, int] = {}
        for title, qty in pairs:
            if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
                raise ValueError("Pack item quantity must be a positive integer")
            book = self.get_book(title)
            normalized_items[book.title] = normalized_items.get(book.title, 0) + qty

        pack = BookPack(
            name=name.strip(),
            items=tuple(normalized_items.items()),
            pack_discount=float(pack_discount),
            description=description.strip(),
        )
        self._packs[pack.name.lower()] = pack
        return pack

    def get_pack(self, name: str) -> BookPack:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Pack name must be a non-empty string")
        key = name.strip().lower()
        if key not in self._packs:
            raise ValueError(f"Pack {name!r} not found")
        return self._packs[key]

    def sell_pack(
        self,
        pack_name: str,
        quantity: int = 1,
        customer_id: str | None = None,
        redeem_points: int = 0,
        payment_method: str = "cash",
        delivery_method: str = "in_store",
        wilaya: str | int | None = None,
        allow_below_cost: bool = False,
    ) -> SaleRecord:
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a strictly positive integer")
        pack = self.get_pack(pack_name)
        expanded_items = [(title, qty * quantity) for title, qty in pack.items]
        temp_code = f"__PACK_{pack.name.upper()}__"
        had_code = temp_code in self._promo_codes
        prev_val = self._promo_codes.get(temp_code)
        try:
            if pack.pack_discount > 0:
                self._promo_codes[temp_code] = pack.pack_discount
            record = self.sell_cart(
                expanded_items,
                promo_code=temp_code if pack.pack_discount > 0 else None,
                customer_id=customer_id,
                redeem_points=redeem_points,
                payment_method=payment_method,
                delivery_method=delivery_method,
                wilaya=wilaya,
                allow_below_cost=allow_below_cost,
            )
            return record
        finally:
            if had_code and prev_val is not None:
                self._promo_codes[temp_code] = prev_val
            else:
                self._promo_codes.pop(temp_code, None)

    # --- SEARCH, FILTER & SORT ---
    def search_books(
        self,
        query: str = "",
        *,
        author: str | None = None,
        genre: str | None = None,
        language: str | None = None,
        publisher: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        in_stock_only: bool = False,
    ) -> list[Book]:
        if not isinstance(query, str):
            raise TypeError("query must be a string")
        if min_price is not None and (
            isinstance(min_price, bool) or not isinstance(min_price, (int, float))
        ):
            raise TypeError("min_price must be a number")
        if max_price is not None and (
            isinstance(max_price, bool) or not isinstance(max_price, (int, float))
        ):
            raise TypeError("max_price must be a number")
        if (
            min_price is not None
            and max_price is not None
            and min_price > max_price
        ):
            raise ValueError("min_price cannot exceed max_price")

        q = query.strip().lower()
        author_q = author.strip().lower() if author is not None else None
        genre_q = genre.strip().lower() if genre is not None else None
        lang_q = language.strip().lower() if language is not None else None
        pub_q = publisher.strip().lower() if publisher is not None else None

        results: list[Book] = []
        for book in self._books.values():
            if in_stock_only and not book.is_available:
                continue
            if q and not (
                q in book.title.lower()
                or (book.original_title is not None and q in book.original_title.lower())
                or q in book.author.lower()
                or q in book.genre.lower()
                or (book.publisher is not None and q in book.publisher.lower())
                or (book.isbn is not None and q.replace("-", "") in book.isbn.lower())
            ):
                continue
            if author_q is not None and author_q not in book.author.lower():
                continue
            if genre_q is not None and book.genre.lower() != genre_q:
                continue
            if lang_q is not None and book.language.lower() != lang_q:
                continue
            if pub_q is not None and (
                book.publisher is None or pub_q not in book.publisher.lower()
            ):
                continue
            if min_price is not None and book.final_price < min_price:
                continue
            if max_price is not None and book.final_price > max_price:
                continue
            results.append(book)
        return results

    def list_books(
        self, sort_by: str = "title", descending: bool = False
    ) -> list[Book]:
        sort_keys: dict[str, Any] = {
            "title": lambda b: b.title.lower(),
            "author": lambda b: b.author.lower(),
            "genre": lambda b: b.genre.lower(),
            "language": lambda b: b.language.lower(),
            "price": lambda b: b.price,
            "final_price": lambda b: b.final_price,
            "cost_price": lambda b: b.cost_price,
            "unit_profit": lambda b: b.unit_profit,
            "stock": lambda b: b.stock,
            "discount": lambda b: b.discount,
        }
        if sort_by not in sort_keys:
            raise ValueError(
                f"Invalid sort_by field {sort_by!r}. "
                f"Choose from: {', '.join(sort_keys)}"
            )
        return sorted(self._books.values(), key=sort_keys[sort_by], reverse=descending)

    def low_stock_books(
        self, threshold: int = 3, include_out_of_stock: bool = True
    ) -> list[Book]:
        if isinstance(threshold, bool) or not isinstance(threshold, int):
            raise TypeError("threshold must be an integer")
        if threshold < 0:
            raise ValueError("threshold cannot be negative")
        if include_out_of_stock:
            return [b for b in self._books.values() if b.stock <= threshold]
        return [b for b in self._books.values() if 0 < b.stock <= threshold]

    def below_cost_books(self) -> list[Book]:
        return [
            b for b in self._books.values() if b.cost_price > 0 and b.final_price < b.cost_price
        ]

    # --- DISCOUNTS, PROMO CODES & SILA BOOK FAIR MODE ---
    def apply_store_discount(
        self, discount: float, allow_below_cost: bool = False
    ) -> None:
        if isinstance(discount, bool) or not isinstance(discount, (int, float)):
            raise TypeError("discount must be a number")
        if discount > 100 or discount < 0:
            raise ValueError("discount must be between 0 and 100")

        if self.enforce_margin and not allow_below_cost:
            for book in self._books.values():
                projected = round(book.price * (1 - float(discount) / 100), 2)
                if book.cost_price > 0 and projected < book.cost_price:
                    raise ValueError(
                        f"Discount {discount}% would price {book.title!r} ({projected}) "
                        f"below its cost price ({book.cost_price})"
                    )

        for book in self._books.values():
            book.discount = discount

    def clear_store_discount(self) -> None:
        for book in self._books.values():
            del book.discount

    def activate_book_fair_mode(
        self, discount: float = 15.0, allow_below_cost: bool = False
    ) -> None:
        """Apply a book-fair (e.g., SILA Algiers) discount while saving prior per-book discounts."""
        if self._pre_fair_discounts is None:
            self._pre_fair_discounts = {
                key: book.discount for key, book in self._books.items()
            }
        self.apply_store_discount(discount, allow_below_cost=allow_below_cost)

    def deactivate_book_fair_mode(self) -> None:
        """Restore per-book discounts from before book-fair mode was activated."""
        if self._pre_fair_discounts is None:
            self.clear_store_discount()
            return
        for key, prev_discount in self._pre_fair_discounts.items():
            if key in self._books:
                self._books[key].discount = prev_discount
        self._pre_fair_discounts = None

    def add_promo_code(self, code: str, discount: float) -> None:
        if not isinstance(code, str) or not code.strip():
            raise ValueError("promo code must be a non-empty string")
        if isinstance(discount, bool) or not isinstance(discount, (int, float)):
            raise TypeError("discount must be a number")
        if discount <= 0 or discount > 100:
            raise ValueError("promo discount must be greater than 0 and at most 100")
        self._promo_codes[code.strip().upper()] = float(discount)

    def remove_promo_code(self, code: str) -> None:
        if not isinstance(code, str) or not code.strip():
            raise ValueError("promo code must be a non-empty string")
        normalized = code.strip().upper()
        if normalized not in self._promo_codes:
            raise ValueError(f"promo code {code!r} not found")
        del self._promo_codes[normalized]

    # --- POINT OF SALE, CART, COD & PARTIAL/FULL REFUNDS ---
    def sell_cart(
        self,
        items: dict[str, int] | list[tuple[str, int]],
        promo_code: str | None = None,
        *,
        customer_id: str | None = None,
        redeem_points: int = 0,
        payment_method: str = "cash",
        delivery_method: str = "in_store",
        wilaya: str | int | None = None,
        allow_below_cost: bool = False,
    ) -> SaleRecord:
        if isinstance(items, dict):
            raw_pairs = list(items.items())
        elif isinstance(items, list):
            raw_pairs = items
        else:
            raise TypeError("items must be a dict or list of (title, quantity) tuples")

        if not raw_pairs:
            raise ValueError("cart cannot be empty")

        pay_method = payment_method.strip().lower()
        if pay_method not in SUPPORTED_PAYMENT_METHODS:
            raise ValueError(f"Unsupported payment method: {payment_method!r}")

        deliv_method = delivery_method.strip().lower()
        if deliv_method not in SUPPORTED_DELIVERY_METHODS:
            raise ValueError(f"Unsupported delivery method: {delivery_method!r}")

        customer: Customer | None = None
        if customer_id is not None:
            customer = self.get_customer(customer_id)

        if isinstance(redeem_points, bool) or not isinstance(redeem_points, int) or redeem_points < 0:
            raise ValueError("redeem_points must be a non-negative integer")
        if redeem_points > 0:
            if customer is None:
                raise ValueError("customer_id is required to redeem loyalty points")
            if redeem_points > customer.loyalty_points:
                raise ValueError("Insufficient loyalty points")

        resolved_wilaya: str | None = None
        if wilaya is not None:
            resolved_wilaya = _normalize_wilaya(wilaya)
        elif deliv_method != "in_store" and customer is not None and customer.wilaya is not None:
            resolved_wilaya = customer.wilaya

        # Aggregate quantities by normalized title first
        aggregated: dict[str, tuple[Book, int]] = {}
        for title, quantity in raw_pairs:
            if not isinstance(title, str) or not title.strip():
                raise ValueError("title must be a non-empty string")
            if isinstance(quantity, bool) or not isinstance(quantity, int):
                raise TypeError("quantity must be an integer")
            if quantity <= 0:
                raise ValueError("quantity must be a strictly positive integer")

            book = self.get_book(title)
            key = book.title.lower()
            prev_qty = aggregated[key][1] if key in aggregated else 0
            aggregated[key] = (book, prev_qty + quantity)

        # Atomic stock check
        for book, total_qty in aggregated.values():
            if total_qty > book.stock:
                raise ValueError("insufficient stock")

        normalized_promo: str | None = None
        promo_pct = 0.0
        if promo_code is not None:
            if not isinstance(promo_code, str) or not promo_code.strip():
                raise ValueError("promo code must be a non-empty string")
            normalized_promo = promo_code.strip().upper()
            if normalized_promo not in self._promo_codes:
                raise ValueError(f"invalid promo code {promo_code!r}")
            promo_pct = self._promo_codes[normalized_promo]

        # Pre-calculate pricing, discounts, margin guardrails, tax, shipping & stamp duty
        subtotal = round(
            sum(book.final_price * total_qty for book, total_qty in aggregated.values()), 2
        )
        discount_amount = round(subtotal * (promo_pct / 100), 2)
        after_promo = round(subtotal - discount_amount, 2)

        requested_loyalty_discount = round(redeem_points * self.point_redemption_value, 2)
        loyalty_discount = min(after_promo, requested_loyalty_discount)
        actual_points_used = (
            int(round(loyalty_discount / self.point_redemption_value))
            if self.point_redemption_value > 0
            else 0
        )

        merchandise_net = round(after_promo - loyalty_discount, 2)

        # Below-cost guardrail check across effective unit prices
        if self.enforce_margin and not allow_below_cost and subtotal > 0:
            effective_ratio = merchandise_net / subtotal
            for book, _ in aggregated.values():
                effective_unit = round(book.final_price * effective_ratio, 2)
                if book.cost_price > 0 and effective_unit < book.cost_price:
                    raise ValueError(
                        f"Effective unit price ({effective_unit}) for {book.title!r} "
                        f"is below its cost price ({book.cost_price})"
                    )

        # Compute line items and TVA (respecting tax-exempt books/genres)
        sale_items: list[SaleItem] = []
        total_tax = 0.0
        discount_ratio = (merchandise_net / subtotal) if subtotal > 0 else 1.0

        for book, total_qty in aggregated.values():
            line_sub = round(book.final_price * total_qty, 2)
            discounted_line = round(line_sub * discount_ratio, 2)
            line_tax = (
                0.0
                if self._is_book_tax_exempt(book) or self.tax_rate <= 0
                else round(discounted_line * (self.tax_rate / 100), 2)
            )
            total_tax = round(total_tax + line_tax, 2)
            sale_items.append(
                SaleItem(
                    title=book.title,
                    quantity=total_qty,
                    unit_price=book.final_price,
                    subtotal=line_sub,
                    unit_cost=book.cost_price,
                    tax_amount=line_tax,
                )
            )

        shipping_fee = self.get_shipping_fee(
            deliv_method, wilaya=resolved_wilaya, order_amount=merchandise_net
        )

        pre_stamp_total = round(merchandise_net + total_tax + shipping_fee, 2)

        # Algerian Droit de Timbre applies only to cash payments above threshold
        stamp_duty = 0.0
        if (
            pay_method not in ELECTRONIC_PAYMENT_METHODS
            and self.cash_stamp_duty_rate > 0
            and pre_stamp_total >= self.cash_stamp_threshold
        ):
            stamp_duty = round(pre_stamp_total * (self.cash_stamp_duty_rate / 100), 2)

        total = round(pre_stamp_total + stamp_duty, 2)

        # Commit mutations atomically
        for book, total_qty in aggregated.values():
            book.stock -= total_qty

        is_cod_pending = deliv_method != "in_store" and pay_method in {"cash", "especes"}
        order_status = "pending_delivery" if is_cod_pending else "completed"

        if not is_cod_pending:
            self._revenue = round(self._revenue + total, 2)

        points_earned = int(merchandise_net * self.points_per_currency_unit)
        self._sale_counter += 1
        sale_id = f"SALE-{self._sale_counter:04d}"

        if customer is not None:
            customer.loyalty_points = max(0, customer.loyalty_points - actual_points_used) + points_earned
            if customer.purchase_ids is not None:
                customer.purchase_ids.append(sale_id)

        record = SaleRecord(
            sale_id=sale_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            items=tuple(sale_items),
            subtotal=subtotal,
            promo_code=normalized_promo,
            discount_amount=discount_amount,
            total=total,
            refunded=False,
            tax_amount=total_tax,
            stamp_duty=stamp_duty,
            shipping_fee=shipping_fee,
            payment_method=pay_method,
            delivery_method=deliv_method,
            wilaya=resolved_wilaya,
            customer_id=customer.customer_id if customer is not None else None,
            loyalty_points_used=actual_points_used,
            loyalty_discount=loyalty_discount,
            loyalty_points_earned=points_earned,
            status=order_status,
            refunded_amount=0.0,
            refunded_items=(),
        )
        self._sales.append(record)
        return record

    def sell_book(
        self,
        title: str,
        quantity: int = 1,
        promo_code: str | None = None,
        **checkout_kwargs: Any,
    ) -> float:
        record = self.sell_cart(
            [(title, quantity)], promo_code=promo_code, **checkout_kwargs
        )
        return record.total

    def confirm_cod_delivery(self, sale_id: str) -> float:
        """Mark a pending Cash-on-Delivery order as delivered and recognize its revenue."""
        target_id = sale_id.strip().upper()
        for idx, record in enumerate(self._sales):
            if record.sale_id.upper() == target_id:
                if record.status != "pending_delivery":
                    raise ValueError(
                        f"Sale {record.sale_id} is in status {record.status!r}, not 'pending_delivery'"
                    )
                self._revenue = round(self._revenue + record.total, 2)
                self._sales[idx] = replace(record, status="delivered")
                return record.total
        raise ValueError(f"sale {sale_id!r} not found")

    def mark_cod_returned(self, sale_id: str) -> None:
        """Handle a refused/returned COD parcel by restocking items without adding revenue."""
        target_id = sale_id.strip().upper()
        for idx, record in enumerate(self._sales):
            if record.sale_id.upper() == target_id:
                if record.status != "pending_delivery":
                    raise ValueError(
                        f"Sale {record.sale_id} is in status {record.status!r}, not 'pending_delivery'"
                    )
                for item in record.items:
                    key = item.title.lower()
                    if key in self._books:
                        self._books[key].stock += item.quantity
                        self._update_reservations_for_book(self._books[key])
                self._sales[idx] = replace(record, status="returned")
                return
        raise ValueError(f"sale {sale_id!r} not found")

    def refund_sale(
        self,
        sale_id: str,
        items: dict[str, int] | list[tuple[str, int]] | None = None,
    ) -> float:
        """Full or partial refund of a completed/delivered sale with stock restoration."""
        if not isinstance(sale_id, str) or not sale_id.strip():
            raise ValueError("sale_id must be a non-empty string")
        target_id = sale_id.strip().upper()

        for idx, record in enumerate(self._sales):
            if record.sale_id.upper() == target_id:
                if record.refunded or record.status == "refunded":
                    raise ValueError(f"sale {record.sale_id} has already been refunded")
                if record.status in {"pending_delivery", "returned"}:
                    raise ValueError(
                        f"Cannot refund an uncollected COD order in status {record.status!r}"
                    )

                already_refunded = record.refunded_quantities
                sold_lookup: dict[str, SaleItem] = {
                    it.title.lower(): it for it in record.items
                }

                if items is None:
                    to_refund: dict[str, int] = {}
                    for it in record.items:
                        rem = it.quantity - already_refunded.get(it.title, 0)
                        if rem > 0:
                            to_refund[it.title] = rem
                else:
                    raw_pairs = list(items.items()) if isinstance(items, dict) else list(items)
                    if not raw_pairs:
                        raise ValueError("Refund items cannot be empty")
                    to_refund = {}
                    for title, qty in raw_pairs:
                        if not isinstance(title, str) or not title.strip():
                            raise ValueError("title must be a non-empty string")
                        if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
                            raise ValueError("Refund quantity must be a positive integer")
                        key = title.strip().lower()
                        if key not in sold_lookup:
                            raise ValueError(f"Book {title!r} was not part of sale {record.sale_id}")
                        sold_item = sold_lookup[key]
                        canonical = sold_item.title
                        to_refund[canonical] = to_refund.get(canonical, 0) + qty

                    for canonical, req_qty in to_refund.items():
                        sold_item = sold_lookup[canonical.lower()]
                        rem = sold_item.quantity - already_refunded.get(canonical, 0)
                        if req_qty > rem:
                            raise ValueError(
                                f"Cannot refund {req_qty} of {canonical!r}; only {rem} remaining"
                            )

                new_refunded_map = dict(already_refunded)
                for canonical, q in to_refund.items():
                    new_refunded_map[canonical] = new_refunded_map.get(canonical, 0) + q

                all_returned = all(
                    new_refunded_map.get(it.title, 0) >= it.quantity
                    for it in record.items
                )

                remaining_refundable_money = round(record.total - record.refunded_amount, 2)
                if all_returned:
                    refund_value = remaining_refundable_money
                else:
                    merch_base = round(
                        record.subtotal - record.discount_amount - record.loyalty_discount + record.tax_amount,
                        2,
                    )
                    returned_gross = 0.0
                    returned_tax = 0.0
                    for canonical, q in to_refund.items():
                        it = sold_lookup[canonical.lower()]
                        returned_gross += it.unit_price * q
                        returned_tax += (it.tax_amount / it.quantity) * q
                    ratio = (returned_gross / record.subtotal) if record.subtotal > 0 else 0.0
                    discounted_part = (
                        record.subtotal - record.discount_amount - record.loyalty_discount
                    ) * ratio
                    refund_value = min(
                        remaining_refundable_money,
                        round(discounted_part + returned_tax, 2),
                    )
                    if merch_base <= 0:
                        refund_value = 0.0

                for canonical, q in to_refund.items():
                    key = canonical.lower()
                    if key in self._books:
                        self._books[key].stock += q
                        self._update_reservations_for_book(self._books[key])

                self._revenue = max(0.0, round(self._revenue - refund_value, 2))
                updated_refunded_items = tuple(new_refunded_map.items())
                updated_refunded_amount = round(record.refunded_amount + refund_value, 2)
                new_status = "refunded" if all_returned else "partially_refunded"

                self._sales[idx] = replace(
                    record,
                    refunded=all_returned,
                    status=new_status,
                    refunded_amount=updated_refunded_amount,
                    refunded_items=updated_refunded_items,
                )
                return refund_value

        raise ValueError(f"sale {sale_id!r} not found")

    # --- ANALYTICS, RECEIPTS & REPORTING ---
    def top_selling_books(self, limit: int = 5) -> list[tuple[str, int]]:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            raise ValueError("limit must be a positive integer")
        counts: dict[str, int] = {}
        for record in self._sales:
            if record.status in {"refunded", "returned"}:
                continue
            ref_map = record.refunded_quantities
            for item in record.items:
                net_qty = max(0, item.quantity - ref_map.get(item.title, 0))
                if net_qty > 0:
                    counts[item.title] = counts.get(item.title, 0) + net_qty
        ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0].lower()))
        return ranked[:limit]

    def format_receipt(self, sale_id: str) -> str:
        target_id = sale_id.strip().upper()
        for record in self._sales:
            if record.sale_id.upper() == target_id:
                lines = [
                    "========================================",
                    f"{self.name.center(40)}",
                    "========================================",
                    f"Receipt : {record.sale_id} [{record.status.upper()}]",
                    f"Date    : {record.timestamp}",
                    f"Payment : {record.payment_method.upper()}",
                    f"Delivery: {record.delivery_method}"
                    + (f" ({record.wilaya})" if record.wilaya else ""),
                ]
                if record.customer_id:
                    lines.append(f"Customer: {record.customer_id}")
                lines.append("----------------------------------------")
                for item in record.items:
                    lines.append(
                        f"{item.quantity}x {item.title} @ {item.unit_price:,.2f} {self.currency} = {item.subtotal:,.2f} {self.currency}"
                    )
                lines.append("----------------------------------------")
                lines.append(f"Subtotal        : {record.subtotal:,.2f} {self.currency}")
                if record.discount_amount > 0:
                    lines.append(
                        f"Promo ({record.promo_code}) : -{record.discount_amount:,.2f} {self.currency}"
                    )
                if record.loyalty_discount > 0:
                    lines.append(
                        f"Loyalty ({record.loyalty_points_used} pts): -{record.loyalty_discount:,.2f} {self.currency}"
                    )
                if record.tax_amount > 0:
                    lines.append(f"TVA             : {record.tax_amount:,.2f} {self.currency}")
                if record.shipping_fee > 0:
                    lines.append(f"Shipping        : {record.shipping_fee:,.2f} {self.currency}")
                if record.stamp_duty > 0:
                    lines.append(f"Droit de Timbre : {record.stamp_duty:,.2f} {self.currency}")
                lines.append(f"TOTAL           : {record.total:,.2f} {self.currency}")
                if record.refunded_amount > 0:
                    lines.append(f"Refunded        : -{record.refunded_amount:,.2f} {self.currency}")
                lines.append("========================================")
                return "\n".join(lines)
        raise ValueError(f"sale {sale_id!r} not found")

    def get_report(self) -> str:
        active_sales = [
            s for s in self._sales if s.status not in {"refunded", "returned"}
        ]
        pending_cod = [s for s in self._sales if s.status == "pending_delivery"]
        low_stock = self.low_stock_books(threshold=3)
        lines = [
            f"=== {self.name} — Store Summary ({self.currency}) ===",
            f"Catalog Titles     : {len(self._books)}",
            f"Total Units        : {self.total_units}",
            f"Inventory Retail   : {self.total_inventory_value:,.2f} {self.currency}",
            f"Inventory Cost     : {self.total_inventory_cost:,.2f} {self.currency}",
            f"Completed Sales    : {len(active_sales)} (Pending COD: {len(pending_cod)})",
            f"Collected Revenue  : {self.revenue:,.2f} {self.currency}",
            f"Net Profit         : {self.net_profit:,.2f} {self.currency}",
            f"Registered Clients : {len(self._customers)}",
            f"Pending/Ready Res. : {len([r for r in self._reservations if r.status in {'pending', 'ready'}])}",
            f"Active Promo Codes : {', '.join(sorted(self._promo_codes)) or 'None'}",
            f"Low/Out-of-Stock   : {len(low_stock)} title(s)",
        ]
        return "\n".join(lines)

    # --- CSV BULK IMPORT / EXPORT ---
    def import_catalog_csv(
        self, filepath: str | Path, update_existing: bool = False
    ) -> dict[str, int]:
        path = Path(filepath)
        added = 0
        updated = 0
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                title = (row.get("title") or "").strip()
                author = (row.get("author") or "").strip()
                price = float(row["price"])
                stock = int(row["stock"])
                discount = float(row["discount"]) if row.get("discount") else 0.0
                genre = (row.get("genre") or "General").strip()
                isbn = (row.get("isbn") or "").strip() or None
                cost_price = float(row["cost_price"]) if row.get("cost_price") else 0.0
                language = (row.get("language") or "fr").strip()
                publisher = (row.get("publisher") or "").strip() or None
                original_title = (row.get("original_title") or "").strip() or None

                key = title.lower()
                if key in self._books and update_existing:
                    existing = self._books[key]
                    existing.author = author
                    existing.price = price
                    existing.stock = stock
                    existing.discount = discount
                    existing.genre = genre
                    existing.cost_price = cost_price
                    existing.language = language.lower()
                    existing.publisher = publisher
                    existing.original_title = original_title
                    if isbn is not None:
                        existing.isbn = _normalize_isbn(isbn)
                    self._update_reservations_for_book(existing)
                    updated += 1
                else:
                    book = Book(
                        title=title,
                        author=author,
                        price=price,
                        stock=stock,
                        discount=discount,
                        genre=genre,
                        isbn=isbn,
                        cost_price=cost_price,
                        language=language,
                        publisher=publisher,
                        original_title=original_title,
                    )
                    self.add_book(book)
                    added += 1
        return {"added": added, "updated": updated}

    def export_catalog_csv(self, filepath: str | Path) -> None:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "title",
            "author",
            "price",
            "stock",
            "discount",
            "genre",
            "isbn",
            "cost_price",
            "language",
            "publisher",
            "original_title",
        ]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for book in self._books.values():
                writer.writerow(
                    {
                        "title": book.title,
                        "author": book.author,
                        "price": book.price,
                        "stock": book.stock,
                        "discount": book.discount,
                        "genre": book.genre,
                        "isbn": book.isbn or "",
                        "cost_price": book.cost_price,
                        "language": book.language,
                        "publisher": book.publisher or "",
                        "original_title": book.original_title or "",
                    }
                )

    def export_sales_csv(self, filepath: str | Path) -> None:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "sale_id",
            "timestamp",
            "status",
            "customer_id",
            "payment_method",
            "delivery_method",
            "wilaya",
            "subtotal",
            "discount_amount",
            "loyalty_discount",
            "tax_amount",
            "shipping_fee",
            "stamp_duty",
            "total",
            "refunded_amount",
        ]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for sale in self._sales:
                writer.writerow(
                    {
                        "sale_id": sale.sale_id,
                        "timestamp": sale.timestamp,
                        "status": sale.status,
                        "customer_id": sale.customer_id or "",
                        "payment_method": sale.payment_method,
                        "delivery_method": sale.delivery_method,
                        "wilaya": sale.wilaya or "",
                        "subtotal": sale.subtotal,
                        "discount_amount": sale.discount_amount,
                        "loyalty_discount": sale.loyalty_discount,
                        "tax_amount": sale.tax_amount,
                        "shipping_fee": sale.shipping_fee,
                        "stamp_duty": sale.stamp_duty,
                        "total": sale.total,
                        "refunded_amount": sale.refunded_amount,
                    }
                )

    # --- JSON PERSISTENCE ---
    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "currency": self.currency,
            "tax_rate": self.tax_rate,
            "enforce_margin": self.enforce_margin,
            "cash_stamp_duty_rate": self.cash_stamp_duty_rate,
            "cash_stamp_threshold": self.cash_stamp_threshold,
            "points_per_currency_unit": self.points_per_currency_unit,
            "point_redemption_value": self.point_redemption_value,
            "tax_exempt_genres": sorted(self._tax_exempt_genres),
            "exchange_rates": dict(self._exchange_rates),
            "wilaya_shipping": {
                w: [fees[0], fees[1]] for w, fees in self._wilaya_shipping.items()
            },
            "default_home_delivery_fee": self.default_home_delivery_fee,
            "default_stop_desk_fee": self.default_stop_desk_fee,
            "free_shipping_threshold": self.free_shipping_threshold,
            "revenue": self.revenue,
            "sale_counter": self._sale_counter,
            "customer_counter": self._customer_counter,
            "reservation_counter": self._reservation_counter,
            "promo_codes": dict(self._promo_codes),
            "books": [book.to_dict() for book in self._books.values()],
            "customers": [c.to_dict() for c in self._customers.values()],
            "reservations": [r.to_dict() for r in self._reservations],
            "packs": [p.to_dict() for p in self._packs.values()],
            "sales": [sale.to_dict() for sale in self._sales],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BookStore:
        store = cls(
            name=data["name"],
            currency=data.get("currency", "DZD"),
            tax_rate=float(data.get("tax_rate", 0.0)),
            enforce_margin=bool(data.get("enforce_margin", True)),
            cash_stamp_duty_rate=float(data.get("cash_stamp_duty_rate", 0.0)),
            cash_stamp_threshold=float(data.get("cash_stamp_threshold", 300.0)),
            points_per_currency_unit=float(data.get("points_per_currency_unit", 0.01)),
            point_redemption_value=float(data.get("point_redemption_value", 1.0)),
        )
        if "tax_exempt_genres" in data:
            store._tax_exempt_genres = {g.lower() for g in data["tax_exempt_genres"]}
        for curr, rate in data.get("exchange_rates", {}).items():
            store.set_exchange_rate(curr, rate)
        for w, fees in data.get("wilaya_shipping", {}).items():
            store.set_wilaya_shipping(w, fees[0], fees[1])
        store.default_home_delivery_fee = float(data.get("default_home_delivery_fee", 600.0))
        store.default_stop_desk_fee = float(data.get("default_stop_desk_fee", 350.0))
        store.free_shipping_threshold = data.get("free_shipping_threshold")

        for book_data in data.get("books", []):
            store.add_book(Book.from_dict(book_data))
        for code, pct in data.get("promo_codes", {}).items():
            store.add_promo_code(code, pct)
        for cust_data in data.get("customers", []):
            c = Customer.from_dict(cust_data)
            store._customers[c.customer_id] = c
        store._reservations = [
            Reservation.from_dict(r) for r in data.get("reservations", [])
        ]
        for pack_data in data.get("packs", []):
            p = BookPack.from_dict(pack_data)
            store._packs[p.name.lower()] = p
        store._sales = [SaleRecord.from_dict(s) for s in data.get("sales", [])]
        store._sale_counter = int(data.get("sale_counter", len(store._sales)))
        store._customer_counter = int(data.get("customer_counter", len(store._customers)))
        store._reservation_counter = int(
            data.get("reservation_counter", len(store._reservations))
        )
        store._revenue = round(float(data.get("revenue", 0.0)), 2)
        return store

    def save_to_file(self, filepath: str | Path) -> None:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load_from_file(cls, filepath: str | Path) -> BookStore:
        path = Path(filepath)
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_dict(data)

    # --- SQLITE STORAGE BACKEND ---
    def save_to_sqlite(self, db_path: str | Path) -> None:
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as conn:
            conn.executescript(
                """
                DROP TABLE IF EXISTS store_meta;
                DROP TABLE IF EXISTS books;
                DROP TABLE IF EXISTS promo_codes;
                DROP TABLE IF EXISTS wilaya_shipping;
                DROP TABLE IF EXISTS customers;
                DROP TABLE IF EXISTS reservations;
                DROP TABLE IF EXISTS book_packs;
                DROP TABLE IF EXISTS sales;
                DROP TABLE IF EXISTS sale_items;

                CREATE TABLE store_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE books (
                    title TEXT PRIMARY KEY,
                    author TEXT NOT NULL,
                    price REAL NOT NULL,
                    stock INTEGER NOT NULL,
                    discount REAL NOT NULL,
                    genre TEXT NOT NULL,
                    isbn TEXT,
                    cost_price REAL NOT NULL,
                    language TEXT NOT NULL,
                    publisher TEXT,
                    original_title TEXT,
                    tax_exempt INTEGER
                );

                CREATE TABLE promo_codes (
                    code TEXT PRIMARY KEY,
                    discount REAL NOT NULL
                );

                CREATE TABLE wilaya_shipping (
                    wilaya TEXT PRIMARY KEY,
                    home_fee REAL NOT NULL,
                    desk_fee REAL NOT NULL
                );

                CREATE TABLE customers (
                    customer_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    phone TEXT,
                    email TEXT,
                    wilaya TEXT,
                    loyalty_points INTEGER NOT NULL,
                    purchase_ids TEXT NOT NULL
                );

                CREATE TABLE reservations (
                    reservation_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL
                );

                CREATE TABLE book_packs (
                    name TEXT PRIMARY KEY,
                    items TEXT NOT NULL,
                    pack_discount REAL NOT NULL,
                    description TEXT NOT NULL
                );

                CREATE TABLE sales (
                    sale_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    subtotal REAL NOT NULL,
                    promo_code TEXT,
                    discount_amount REAL NOT NULL,
                    total REAL NOT NULL,
                    refunded INTEGER NOT NULL,
                    tax_amount REAL NOT NULL,
                    stamp_duty REAL NOT NULL,
                    shipping_fee REAL NOT NULL,
                    payment_method TEXT NOT NULL,
                    delivery_method TEXT NOT NULL,
                    wilaya TEXT,
                    customer_id TEXT,
                    loyalty_points_used INTEGER NOT NULL,
                    loyalty_discount REAL NOT NULL,
                    loyalty_points_earned INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    refunded_amount REAL NOT NULL,
                    refunded_items TEXT NOT NULL
                );

                CREATE TABLE sale_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sale_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    unit_price REAL NOT NULL,
                    subtotal REAL NOT NULL,
                    unit_cost REAL NOT NULL,
                    tax_amount REAL NOT NULL
                );
                """
            )

            meta_rows = [
                ("name", self.name),
                ("currency", self.currency),
                ("tax_rate", str(self.tax_rate)),
                ("enforce_margin", "1" if self.enforce_margin else "0"),
                ("cash_stamp_duty_rate", str(self.cash_stamp_duty_rate)),
                ("cash_stamp_threshold", str(self.cash_stamp_threshold)),
                ("points_per_currency_unit", str(self.points_per_currency_unit)),
                ("point_redemption_value", str(self.point_redemption_value)),
                ("tax_exempt_genres", json.dumps(sorted(self._tax_exempt_genres))),
                ("exchange_rates", json.dumps(self._exchange_rates)),
                ("default_home_delivery_fee", str(self.default_home_delivery_fee)),
                ("default_stop_desk_fee", str(self.default_stop_desk_fee)),
                ("free_shipping_threshold", json.dumps(self.free_shipping_threshold)),
                ("revenue", str(self.revenue)),
                ("sale_counter", str(self._sale_counter)),
                ("customer_counter", str(self._customer_counter)),
                ("reservation_counter", str(self._reservation_counter)),
            ]
            conn.executemany("INSERT INTO store_meta (key, value) VALUES (?, ?)", meta_rows)

            conn.executemany(
                """
                INSERT INTO books (
                    title, author, price, stock, discount, genre, isbn,
                    cost_price, language, publisher, original_title, tax_exempt
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        b.title,
                        b.author,
                        b.price,
                        b.stock,
                        b.discount,
                        b.genre,
                        b.isbn,
                        b.cost_price,
                        b.language,
                        b.publisher,
                        b.original_title,
                        None if b.tax_exempt is None else (1 if b.tax_exempt else 0),
                    )
                    for b in self._books.values()
                ],
            )

            conn.executemany(
                "INSERT INTO promo_codes (code, discount) VALUES (?, ?)",
                list(self._promo_codes.items()),
            )

            conn.executemany(
                "INSERT INTO wilaya_shipping (wilaya, home_fee, desk_fee) VALUES (?, ?, ?)",
                [(w, fees[0], fees[1]) for w, fees in self._wilaya_shipping.items()],
            )

            conn.executemany(
                """
                INSERT INTO customers (
                    customer_id, name, phone, email, wilaya, loyalty_points, purchase_ids
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.customer_id,
                        c.name,
                        c.phone,
                        c.email,
                        c.wilaya,
                        c.loyalty_points,
                        json.dumps(c.purchase_ids or []),
                    )
                    for c in self._customers.values()
                ],
            )

            conn.executemany(
                """
                INSERT INTO reservations (
                    reservation_id, customer_id, title, quantity, created_at, status
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r.reservation_id,
                        r.customer_id,
                        r.title,
                        r.quantity,
                        r.created_at,
                        r.status,
                    )
                    for r in self._reservations
                ],
            )

            conn.executemany(
                "INSERT INTO book_packs (name, items, pack_discount, description) VALUES (?, ?, ?, ?)",
                [
                    (
                        p.name,
                        json.dumps([[t, q] for t, q in p.items]),
                        p.pack_discount,
                        p.description,
                    )
                    for p in self._packs.values()
                ],
            )

            for s in self._sales:
                conn.execute(
                    """
                    INSERT INTO sales (
                        sale_id, timestamp, subtotal, promo_code, discount_amount, total,
                        refunded, tax_amount, stamp_duty, shipping_fee, payment_method,
                        delivery_method, wilaya, customer_id, loyalty_points_used,
                        loyalty_discount, loyalty_points_earned, status, refunded_amount,
                        refunded_items
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s.sale_id,
                        s.timestamp,
                        s.subtotal,
                        s.promo_code,
                        s.discount_amount,
                        s.total,
                        1 if s.refunded else 0,
                        s.tax_amount,
                        s.stamp_duty,
                        s.shipping_fee,
                        s.payment_method,
                        s.delivery_method,
                        s.wilaya,
                        s.customer_id,
                        s.loyalty_points_used,
                        s.loyalty_discount,
                        s.loyalty_points_earned,
                        s.status,
                        s.refunded_amount,
                        json.dumps([[t, q] for t, q in s.refunded_items]),
                    ),
                )
                conn.executemany(
                    """
                    INSERT INTO sale_items (
                        sale_id, title, quantity, unit_price, subtotal, unit_cost, tax_amount
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            s.sale_id,
                            it.title,
                            it.quantity,
                            it.unit_price,
                            it.subtotal,
                            it.unit_cost,
                            it.tax_amount,
                        )
                        for it in s.items
                    ],
                )

    @classmethod
    def load_from_sqlite(cls, db_path: str | Path) -> BookStore:
        path = Path(db_path)
        with sqlite3.connect(path) as conn:
            conn.row_factory = sqlite3.Row
            meta = {
                row["key"]: row["value"]
                for row in conn.execute("SELECT key, value FROM store_meta")
            }
            store = cls(
                name=meta["name"],
                currency=meta["currency"],
                tax_rate=float(meta["tax_rate"]),
                enforce_margin=meta["enforce_margin"] == "1",
                cash_stamp_duty_rate=float(meta["cash_stamp_duty_rate"]),
                cash_stamp_threshold=float(meta["cash_stamp_threshold"]),
                points_per_currency_unit=float(meta["points_per_currency_unit"]),
                point_redemption_value=float(meta["point_redemption_value"]),
            )
            store._tax_exempt_genres = set(json.loads(meta["tax_exempt_genres"]))
            for curr, rate in json.loads(meta["exchange_rates"]).items():
                store.set_exchange_rate(curr, rate)
            store.default_home_delivery_fee = float(meta["default_home_delivery_fee"])
            store.default_stop_desk_fee = float(meta["default_stop_desk_fee"])
            store.free_shipping_threshold = json.loads(meta["free_shipping_threshold"])

            for row in conn.execute("SELECT * FROM books"):
                tax_ex = (
                    None
                    if row["tax_exempt"] is None
                    else bool(row["tax_exempt"])
                )
                store.add_book(
                    Book(
                        title=row["title"],
                        author=row["author"],
                        price=row["price"],
                        stock=row["stock"],
                        discount=row["discount"],
                        genre=row["genre"],
                        isbn=row["isbn"],
                        cost_price=row["cost_price"],
                        language=row["language"],
                        publisher=row["publisher"],
                        original_title=row["original_title"],
                        tax_exempt=tax_ex,
                    )
                )

            for row in conn.execute("SELECT * FROM promo_codes"):
                store.add_promo_code(row["code"], row["discount"])

            for row in conn.execute("SELECT * FROM wilaya_shipping"):
                store.set_wilaya_shipping(row["wilaya"], row["home_fee"], row["desk_fee"])

            for row in conn.execute("SELECT * FROM customers"):
                c = Customer(
                    customer_id=row["customer_id"],
                    name=row["name"],
                    phone=row["phone"],
                    email=row["email"],
                    wilaya=row["wilaya"],
                    loyalty_points=row["loyalty_points"],
                    purchase_ids=json.loads(row["purchase_ids"]),
                )
                store._customers[c.customer_id] = c

            for row in conn.execute("SELECT * FROM reservations"):
                store._reservations.append(
                    Reservation(
                        reservation_id=row["reservation_id"],
                        customer_id=row["customer_id"],
                        title=row["title"],
                        quantity=row["quantity"],
                        created_at=row["created_at"],
                        status=row["status"],
                    )
                )

            for row in conn.execute("SELECT * FROM book_packs"):
                p = BookPack(
                    name=row["name"],
                    items=tuple((t, int(q)) for t, q in json.loads(row["items"])),
                    pack_discount=row["pack_discount"],
                    description=row["description"],
                )
                store._packs[p.name.lower()] = p

            for srow in conn.execute("SELECT * FROM sales"):
                item_rows = conn.execute(
                    "SELECT * FROM sale_items WHERE sale_id = ? ORDER BY id ASC",
                    (srow["sale_id"],),
                ).fetchall()
                items = tuple(
                    SaleItem(
                        title=ir["title"],
                        quantity=ir["quantity"],
                        unit_price=ir["unit_price"],
                        subtotal=ir["subtotal"],
                        unit_cost=ir["unit_cost"],
                        tax_amount=ir["tax_amount"],
                    )
                    for ir in item_rows
                )
                store._sales.append(
                    SaleRecord(
                        sale_id=srow["sale_id"],
                        timestamp=srow["timestamp"],
                        items=items,
                        subtotal=srow["subtotal"],
                        promo_code=srow["promo_code"],
                        discount_amount=srow["discount_amount"],
                        total=srow["total"],
                        refunded=bool(srow["refunded"]),
                        tax_amount=srow["tax_amount"],
                        stamp_duty=srow["stamp_duty"],
                        shipping_fee=srow["shipping_fee"],
                        payment_method=srow["payment_method"],
                        delivery_method=srow["delivery_method"],
                        wilaya=srow["wilaya"],
                        customer_id=srow["customer_id"],
                        loyalty_points_used=srow["loyalty_points_used"],
                        loyalty_discount=srow["loyalty_discount"],
                        loyalty_points_earned=srow["loyalty_points_earned"],
                        status=srow["status"],
                        refunded_amount=srow["refunded_amount"],
                        refunded_items=tuple(
                            (t, int(q)) for t, q in json.loads(srow["refunded_items"])
                        ),
                    )
                )

            store._sale_counter = int(meta["sale_counter"])
            store._customer_counter = int(meta["customer_counter"])
            store._reservation_counter = int(meta["reservation_counter"])
            store._revenue = round(float(meta["revenue"]), 2)
            return store

    def __repr__(self) -> str:
        return (
            f"Bookstore(name={self.name!r}, titles={len(self._books)}, "
            f"revenue={self.revenue})"
        )


def run_cli() -> None:
    """Interactive terminal interface tailored for an Algerian bookstore."""
    store = BookStore(
        "Librairie El-Djazair",
        currency="DZD",
        tax_rate=9.0,
        cash_stamp_duty_rate=1.0,
        cash_stamp_threshold=300.0,
    )
    store.set_exchange_rate("EUR", 146.5)
    store.set_wilaya_shipping("16", 400.0, 200.0)
    store.set_wilaya_shipping("31", 600.0, 350.0)
    store.set_wilaya_shipping("25", 600.0, 350.0)

    store.add_book(
        Book(
            "Nedjma",
            "Kateb Yacine",
            1200.0,
            10,
            genre="Literature",
            isbn="978-2020289221",
            cost_price=750.0,
            language="fr",
            publisher="Éditions du Seuil / ENAG",
        )
    )
    store.add_book(
        Book(
            "ذاكرة الجسد",
            "أحلام مستغانمي",
            1400.0,
            8,
            genre="Literature",
            cost_price=850.0,
            language="ar",
            publisher="دار الآداب",
            original_title="Dhakirat al-Jasad",
        )
    )
    store.add_book(
        Book(
            "Clean Code",
            "Robert Martin",
            5800.0,
            4,
            genre="Academic",
            isbn="978-0132350884",
            cost_price=4200.0,
            language="en",
            publisher="Pearson",
        )
    )
    store.add_promo_code("SILA15", 15.0)

    menu = (
        "\n--- Librairie El-Djazair (DZD) ---\n"
        "1. List catalog\n"
        "2. Search books (keyword / language / publisher)\n"
        "3. Register customer\n"
        "4. Sell book (CIB / Edahabia / Cash / Wilaya COD)\n"
        "5. Confirm COD delivery\n"
        "6. Full or partial refund\n"
        "7. Print receipt\n"
        "8. Store financial & inventory report\n"
        "9. Save to SQLite\n"
        "0. Exit\n"
    )

    while True:
        print(menu)
        choice = input("Select an option: ").strip()
        try:
            if choice == "1":
                for b in store.list_books():
                    print(
                        f"- {b.title} ({b.language.upper()}) by {b.author} "
                        f"[{b.publisher or b.genre}] | {b.final_price:,.2f} DZD (stock: {b.stock})"
                    )
            elif choice == "2":
                q = input("Keyword (optional): ")
                lang = input("Language [ar/fr/en/ber] (optional): ").strip() or None
                for b in store.search_books(q, language=lang):
                    print(f"- {b.title} [{b.language}] by {b.author} | {b.final_price:,.2f} DZD")
            elif choice == "3":
                name = input("Customer name: ")
                phone = input("Algerian phone (05/06/07...): ").strip() or None
                wilaya = input("Wilaya code or name (e.g., 16 or Alger): ").strip() or None
                c = store.register_customer(name, phone=phone, wilaya=wilaya)
                print(f"Registered {c.customer_id}: {c.name} ({c.phone}, {c.wilaya})")
            elif choice == "4":
                title = input("Book title: ")
                qty = int(input("Quantity: "))
                pay = input("Payment [cash/cib/edahabia/baridimob]: ").strip() or "cash"
                deliv = input("Delivery [in_store/stop_desk/home_delivery]: ").strip() or "in_store"
                wilaya = input("Wilaya (if delivery): ").strip() or None
                promo = input("Promo code (optional): ").strip() or None
                rec = store.sell_cart(
                    [(title, qty)],
                    promo_code=promo,
                    payment_method=pay,
                    delivery_method=deliv,
                    wilaya=wilaya,
                )
                print(store.format_receipt(rec.sale_id))
            elif choice == "5":
                sid = input("COD Sale ID: ")
                amt = store.confirm_cod_delivery(sid)
                print(f"Confirmed {sid}. Collected {amt:,.2f} DZD.")
            elif choice == "6":
                sid = input("Sale ID: ")
                part = input("Partial return 'Title:Qty' (blank for full): ").strip()
                if part:
                    t, q = part.split(":", 1)
                    amt = store.refund_sale(sid, {t.strip(): int(q.strip())})
                else:
                    amt = store.refund_sale(sid)
                print(f"Refunded {amt:,.2f} DZD.")
            elif choice == "7":
                sid = input("Sale ID: ")
                print(store.format_receipt(sid))
            elif choice == "8":
                print(store.get_report())
            elif choice == "9":
                path = input("SQLite DB path [bookstore.db]: ").strip() or "bookstore.db"
                store.save_to_sqlite(path)
                print(f"Saved to {path}.")
            elif choice == "0":
                break
            else:
                print("Invalid option.")
        except Exception as exc:
            print(f"Error: {exc}")


if __name__ == "__main__":
    run_cli()
