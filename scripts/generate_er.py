"""Genera docs/modelo-datos.md con el diagrama ER (Mermaid) a partir de los modelos ORM.

Uso (desde la raíz del repo):  python scripts/generate_er.py
Así el diagrama siempre coincide con src/tcgask_common/models.py.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from sqlalchemy import Integer, Numeric, String  # noqa: E402

from tcgask_common import models  # noqa: E402,F401
from tcgask_common.db import Base  # noqa: E402

DESCRIPTIONS = {
    "clients": "Clientes registrados que consumen la API.",
    "api_keys": "Llaves de acceso. Solo se guarda el hash SHA-256 y un prefijo para identificarlas.",
    "cards": "Cartas consultadas en TCGdex (copia local, se actualiza en cada consulta).",
    "prices": "Historial de precios por carta, mercado y variante.",
}


def column_type(col) -> str:
    t = col.type
    if isinstance(t, String):
        return f"varchar_{t.length}" if t.length else "varchar"
    if isinstance(t, Numeric):
        return f"numeric_{t.precision}_{t.scale}"
    if isinstance(t, Integer):
        return "int"
    return type(t).__name__.lower()


def mermaid() -> str:
    lines = ["erDiagram"]
    tables = Base.metadata.sorted_tables
    for table in tables:
        for fk in table.foreign_keys:
            parent = fk.column.table.name
            lines.append(f'    {parent} ||--o{{ {table.name} : "{fk.parent.name}"')
    for table in tables:
        lines.append(f"    {table.name} {{")
        for col in table.columns:
            keys = []
            if col.primary_key:
                keys.append("PK")
            if col.foreign_keys:
                keys.append("FK")
            if col.unique:
                keys.append("UK")
            key = f" {','.join(keys)}" if keys else ""
            null = "" if col.nullable is False or col.primary_key else ' "nullable"'
            lines.append(f"        {column_type(col)} {col.name}{key}{null}")
        lines.append("    }")
    return "\n".join(lines)


def main() -> None:
    parts = [
        "# Modelo de datos de TCGask API",
        "",
        "Generado con `python scripts/generate_er.py` a partir de `src/tcgask_common/models.py`.",
        "SGBD: PostgreSQL 16 (SQLite en desarrollo). ORM: SQLAlchemy 2 (asíncrono). Migraciones: Alembic.",
        "",
        "```mermaid",
        mermaid(),
        "```",
        "",
        "## Tablas",
        "",
    ]
    for table in Base.metadata.sorted_tables:
        parts += [f"### {table.name}", "", DESCRIPTIONS.get(table.name, ""), "", "| Columna | Tipo | Restricciones |", "|---|---|---|"]
        for col in table.columns:
            rules = []
            if col.primary_key:
                rules.append("PK")
            for fk in col.foreign_keys:
                rules.append(f"FK → {fk.column.table.name}.{fk.column.name} (ON DELETE {fk.ondelete or 'NO ACTION'})")
            if col.unique:
                rules.append("único")
            if col.index:
                rules.append("índice")
            rules.append("NULL" if col.nullable and not col.primary_key else "NOT NULL")
            parts.append(f"| {col.name} | {col.type} | {', '.join(rules)} |")
        for idx in table.indexes:
            if len(idx.columns) > 1:
                parts.append(f"\nÍndice compuesto `{idx.name}`: ({', '.join(c.name for c in idx.columns)}).")
        parts.append("")
    parts += [
        "## Relaciones",
        "",
        "- `clients` 1:N `api_keys`: un cliente puede tener varias llaves (máximo 5 activas).",
        "- `cards` 1:N `prices`: cada consulta de precios guarda una fila por mercado y variante.",
        "",
    ]
    out = ROOT / "docs" / "modelo-datos.md"
    out.write_text("\n".join(parts), encoding="utf-8")
    print(f"Escrito {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
