# Sistema de inventario multi-tienda (repuestos)

Este repositorio ahora incluye un sistema base para llevar inventario de repuestos en varias tiendas usando **Python + SQLite**.

## Características

- Registro de tiendas.
- Registro de repuestos por SKU.
- Entradas y salidas de inventario.
- Transferencias entre tiendas.
- Reporte consolidado por tienda y repuesto.
- Historial de movimientos en la base de datos.

## Requisitos

- Python 3.10+

## Uso rápido

```bash
python3 inventory_system.py --db inventario.db init-db
python3 inventory_system.py --db inventario.db add-store "Tienda Centro" --ubicacion "San José"
python3 inventory_system.py --db inventario.db add-store "Tienda Norte" --ubicacion "Heredia"
python3 inventory_system.py --db inventario.db add-part ALT-001 "Alternador Toyota" 180.50 --descripcion "12V"
python3 inventory_system.py --db inventario.db stock-in "Tienda Centro" ALT-001 15 --nota "Compra inicial"
python3 inventory_system.py --db inventario.db transfer "Tienda Centro" "Tienda Norte" ALT-001 4 --nota "Reposición"
python3 inventory_system.py --db inventario.db report
```

## Comandos disponibles

```bash
python3 inventory_system.py --help
```

