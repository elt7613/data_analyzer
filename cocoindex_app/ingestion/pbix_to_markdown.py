from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from pbixray import PBIXRay

from cocoindex_app.config import PBIX_PATH, PBIX_DOCS_DIR


def _table_markdown(table_name: str, table_df: pd.DataFrame, schema_df: pd.DataFrame) -> str:
    lines: list[str] = []
    lines.append(f"# Table: {table_name}")
    lines.append("")

    if not schema_df.empty:
        lines.append("## Columns")
        for _, row in schema_df.iterrows():
            col = row["ColumnName"]
            dtype = row.get("PandasDataType", "")
            lines.append(f"- **{col}** ({dtype})")
        lines.append("")

    if not table_df.empty:
        lines.append("## Sample rows (first 50)")
        sample = table_df.head(50)
        lines.append(sample.to_markdown(index=False))
        lines.append("")

    return "\n".join(lines)


def _relationships_markdown(relationships_df: pd.DataFrame) -> str:
    lines: list[str] = ["# Relationships", ""]

    if relationships_df.empty:
        lines.append("(No relationships found in PBIX model.)")
        return "\n".join(lines)

    for _, row in relationships_df.iterrows():
        from_table = row["FromTableName"]
        from_col = row["FromColumnName"]
        to_table = row["ToTableName"]
        to_col = row["ToColumnName"]
        cardinality = row.get("Cardinality", "?")
        is_active = row.get("IsActive", "?")
        lines.append(
            f"- **{from_table}.{from_col}** --({cardinality}, active={is_active})--> **{to_table}.{to_col}**"
        )

    lines.append("")
    return "\n".join(lines)


def generate_markdown_from_pbix(pbix_path: str | os.PathLike | None = None, output_dir: str | os.PathLike | None = None) -> None:
    """Parse the PBIX file and emit markdown docs for CocoIndex.

    One markdown file per table + a relationships.md summarizing model relationships.
    """

    pbix_file = Path(pbix_path or PBIX_PATH)
    docs_dir = Path(output_dir or PBIX_DOCS_DIR)
    docs_dir.mkdir(parents=True, exist_ok=True)

    model = PBIXRay(str(pbix_file))

    # Export each table as a markdown document
    schema_df: pd.DataFrame = model.schema

    for table_name in model.tables:
        table_df: pd.DataFrame = model.get_table(table_name)
        table_schema = schema_df[schema_df["TableName"] == table_name]
        md = _table_markdown(table_name, table_df, table_schema)
        out_file = docs_dir / f"{table_name}.md"
        out_file.write_text(md, encoding="utf-8")

    # Export relationships summary
    relationships_df: pd.DataFrame = model.relationships
    rel_md = _relationships_markdown(relationships_df)
    (docs_dir / "relationships.md").write_text(rel_md, encoding="utf-8")


if __name__ == "__main__":  # pragma: no cover
    generate_markdown_from_pbix()
