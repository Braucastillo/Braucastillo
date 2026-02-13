#!/usr/bin/env python3
"""Sistema de inventario multi-tienda para repuestos."""

from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

DB_DEFAULT = "inventario.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS tiendas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    ubicacion TEXT
);

CREATE TABLE IF NOT EXISTS repuestos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL,
    descripcion TEXT,
    precio REAL NOT NULL CHECK(precio >= 0)
);

CREATE TABLE IF NOT EXISTS inventario (
    tienda_id INTEGER NOT NULL,
    repuesto_id INTEGER NOT NULL,
    cantidad INTEGER NOT NULL DEFAULT 0 CHECK(cantidad >= 0),
    PRIMARY KEY (tienda_id, repuesto_id),
    FOREIGN KEY (tienda_id) REFERENCES tiendas(id),
    FOREIGN KEY (repuesto_id) REFERENCES repuestos(id)
);

CREATE TABLE IF NOT EXISTS movimientos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK(tipo IN ('ENTRADA', 'SALIDA', 'TRANSFERENCIA')),
    tienda_origen_id INTEGER,
    tienda_destino_id INTEGER,
    repuesto_id INTEGER NOT NULL,
    cantidad INTEGER NOT NULL CHECK(cantidad > 0),
    nota TEXT,
    FOREIGN KEY (tienda_origen_id) REFERENCES tiendas(id),
    FOREIGN KEY (tienda_destino_id) REFERENCES tiendas(id),
    FOREIGN KEY (repuesto_id) REFERENCES repuestos(id)
);
"""


class InventoryService:
    def __init__(self, db_path: str = DB_DEFAULT) -> None:
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_db(self) -> None:
        with closing(self._connect()) as conn:
            conn.executescript(SCHEMA)
            conn.commit()

    def add_store(self, nombre: str, ubicacion: str | None = None) -> None:
        with closing(self._connect()) as conn:
            conn.execute("INSERT INTO tiendas(nombre, ubicacion) VALUES(?, ?)", (nombre, ubicacion))
            conn.commit()

    def add_part(self, sku: str, nombre: str, precio: float, descripcion: str | None = None) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT INTO repuestos(sku, nombre, descripcion, precio) VALUES(?, ?, ?, ?)",
                (sku, nombre, descripcion, precio),
            )
            conn.commit()

    def _store_id(self, conn: sqlite3.Connection, nombre_tienda: str) -> int:
        row = conn.execute("SELECT id FROM tiendas WHERE nombre = ?", (nombre_tienda,)).fetchone()
        if not row:
            raise ValueError(f"No existe la tienda: {nombre_tienda}")
        return int(row["id"])

    def _part_id(self, conn: sqlite3.Connection, sku: str) -> int:
        row = conn.execute("SELECT id FROM repuestos WHERE sku = ?", (sku,)).fetchone()
        if not row:
            raise ValueError(f"No existe el repuesto con SKU: {sku}")
        return int(row["id"])

    def _change_stock(self, conn: sqlite3.Connection, tienda_id: int, repuesto_id: int, delta: int) -> None:
        row = conn.execute(
            "SELECT cantidad FROM inventario WHERE tienda_id = ? AND repuesto_id = ?",
            (tienda_id, repuesto_id),
        ).fetchone()

        actual = int(row["cantidad"]) if row else 0
        nuevo = actual + delta
        if nuevo < 0:
            raise ValueError("Stock insuficiente para realizar la operación")

        if row:
            conn.execute(
                "UPDATE inventario SET cantidad = ? WHERE tienda_id = ? AND repuesto_id = ?",
                (nuevo, tienda_id, repuesto_id),
            )
        else:
            conn.execute(
                "INSERT INTO inventario(tienda_id, repuesto_id, cantidad) VALUES(?, ?, ?)",
                (tienda_id, repuesto_id, nuevo),
            )

    def stock_in(self, tienda: str, sku: str, cantidad: int, nota: str | None = None) -> None:
        if cantidad <= 0:
            raise ValueError("La cantidad debe ser mayor a 0")

        with closing(self._connect()) as conn:
            tienda_id = self._store_id(conn, tienda)
            repuesto_id = self._part_id(conn, sku)
            self._change_stock(conn, tienda_id, repuesto_id, cantidad)
            conn.execute(
                """
                INSERT INTO movimientos(fecha, tipo, tienda_destino_id, repuesto_id, cantidad, nota)
                VALUES(?, 'ENTRADA', ?, ?, ?, ?)
                """,
                (datetime.utcnow().isoformat(timespec="seconds"), tienda_id, repuesto_id, cantidad, nota),
            )
            conn.commit()

    def stock_out(self, tienda: str, sku: str, cantidad: int, nota: str | None = None) -> None:
        if cantidad <= 0:
            raise ValueError("La cantidad debe ser mayor a 0")

        with closing(self._connect()) as conn:
            tienda_id = self._store_id(conn, tienda)
            repuesto_id = self._part_id(conn, sku)
            self._change_stock(conn, tienda_id, repuesto_id, -cantidad)
            conn.execute(
                """
                INSERT INTO movimientos(fecha, tipo, tienda_origen_id, repuesto_id, cantidad, nota)
                VALUES(?, 'SALIDA', ?, ?, ?, ?)
                """,
                (datetime.utcnow().isoformat(timespec="seconds"), tienda_id, repuesto_id, cantidad, nota),
            )
            conn.commit()

    def transfer(self, origen: str, destino: str, sku: str, cantidad: int, nota: str | None = None) -> None:
        if cantidad <= 0:
            raise ValueError("La cantidad debe ser mayor a 0")
        if origen == destino:
            raise ValueError("La tienda de origen y destino deben ser distintas")

        with closing(self._connect()) as conn:
            origen_id = self._store_id(conn, origen)
            destino_id = self._store_id(conn, destino)
            repuesto_id = self._part_id(conn, sku)
            self._change_stock(conn, origen_id, repuesto_id, -cantidad)
            self._change_stock(conn, destino_id, repuesto_id, cantidad)
            conn.execute(
                """
                INSERT INTO movimientos(fecha, tipo, tienda_origen_id, tienda_destino_id, repuesto_id, cantidad, nota)
                VALUES(?, 'TRANSFERENCIA', ?, ?, ?, ?, ?)
                """,
                (
                    datetime.utcnow().isoformat(timespec="seconds"),
                    origen_id,
                    destino_id,
                    repuesto_id,
                    cantidad,
                    nota,
                ),
            )
            conn.commit()

    def report(self) -> list[sqlite3.Row]:
        with closing(self._connect()) as conn:
            return conn.execute(
                """
                SELECT t.nombre AS tienda, r.sku, r.nombre AS repuesto, i.cantidad, r.precio,
                       ROUND(i.cantidad * r.precio, 2) AS valor_total
                FROM inventario i
                JOIN tiendas t ON t.id = i.tienda_id
                JOIN repuestos r ON r.id = i.repuesto_id
                ORDER BY t.nombre, r.nombre
                """
            ).fetchall()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sistema de inventario de repuestos para varias tiendas")
    parser.add_argument("--db", default=DB_DEFAULT, help="Ruta al archivo SQLite")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="Crear tablas de la base de datos")

    add_store = sub.add_parser("add-store", help="Registrar una tienda")
    add_store.add_argument("nombre")
    add_store.add_argument("--ubicacion")

    add_part = sub.add_parser("add-part", help="Registrar un repuesto")
    add_part.add_argument("sku")
    add_part.add_argument("nombre")
    add_part.add_argument("precio", type=float)
    add_part.add_argument("--descripcion")

    stock_in = sub.add_parser("stock-in", help="Entrada de inventario")
    stock_in.add_argument("tienda")
    stock_in.add_argument("sku")
    stock_in.add_argument("cantidad", type=int)
    stock_in.add_argument("--nota")

    stock_out = sub.add_parser("stock-out", help="Salida de inventario")
    stock_out.add_argument("tienda")
    stock_out.add_argument("sku")
    stock_out.add_argument("cantidad", type=int)
    stock_out.add_argument("--nota")

    transfer = sub.add_parser("transfer", help="Transferir inventario entre tiendas")
    transfer.add_argument("origen")
    transfer.add_argument("destino")
    transfer.add_argument("sku")
    transfer.add_argument("cantidad", type=int)
    transfer.add_argument("--nota")

    sub.add_parser("report", help="Ver inventario consolidado")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    service = InventoryService(args.db)

    try:
        if args.command == "init-db":
            service.init_db()
            print("Base de datos inicializada")
        elif args.command == "add-store":
            service.add_store(args.nombre, args.ubicacion)
            print(f"Tienda '{args.nombre}' registrada")
        elif args.command == "add-part":
            service.add_part(args.sku, args.nombre, args.precio, args.descripcion)
            print(f"Repuesto '{args.sku}' registrado")
        elif args.command == "stock-in":
            service.stock_in(args.tienda, args.sku, args.cantidad, args.nota)
            print("Entrada registrada")
        elif args.command == "stock-out":
            service.stock_out(args.tienda, args.sku, args.cantidad, args.nota)
            print("Salida registrada")
        elif args.command == "transfer":
            service.transfer(args.origen, args.destino, args.sku, args.cantidad, args.nota)
            print("Transferencia registrada")
        elif args.command == "report":
            rows = service.report()
            if not rows:
                print("No hay inventario registrado")
            for row in rows:
                print(
                    f"{row['tienda']:15} | {row['sku']:10} | {row['repuesto']:25} "
                    f"| Cantidad: {row['cantidad']:4} | Valor: ${row['valor_total']:8.2f}"
                )
    except (sqlite3.IntegrityError, ValueError) as exc:
        raise SystemExit(f"Error: {exc}")


if __name__ == "__main__":
    main()
