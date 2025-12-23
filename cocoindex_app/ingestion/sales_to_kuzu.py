from __future__ import annotations

import os
from typing import Any, Iterable

import httpx
import pandas as pd
from pbixray import PBIXRay

from cocoindex_app.config import PBIX_PATH, KUZU_API_URL


def _run_cypher(query: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute a Cypher query against the Kuzu HTTP API and return the JSON body.

    If Kuzu returns an error (HTTP 4xx/5xx), log the response body to help diagnose
    Cypher syntax or schema issues before re-raising the exception.
    """

    payload = {"query": query, "params": params or {}}

    try:
        resp = httpx.post(f"{KUZU_API_URL}/cypher", json=payload, timeout=30.0)
        text = resp.text
        resp.raise_for_status()
        # Prefer JSON if available; fall back to raw text.
        try:
            return resp.json()
        except Exception:
            return {"raw": text}
    except httpx.HTTPStatusError as exc:  # pragma: no cover - defensive
        body = exc.response.text if exc.response is not None else ""
        print(f"Kuzu /cypher error for query: {query}\nStatus: {exc}\nBody: {body}")
        raise


def _ensure_schema() -> None:
    """Create the Brand/Product/Sale/DateKey schema in Kuzu if it does not exist.

    This matches the schema described in agent_app.prompt so the agent can run
    Cypher such as:

        MATCH (b:Brand {name: $brand})<-[:OF_BRAND]-(p:Product)
        MATCH (p)<-[:OF_PRODUCT]-(s:Sale)-[:ON_DATE]->(d:DateKey)
        WHERE d.year = $year AND d.month = $month
        RETURN sum(s.amount) AS total_sales
    """

    ddl_statements = [
        "CREATE NODE TABLE Brand(name STRING, PRIMARY KEY(name))",
        "CREATE NODE TABLE Product(id STRING, name STRING, brand STRING, PRIMARY KEY(id))",
        "CREATE NODE TABLE DateKey(id STRING, year INT64, month INT64, day INT64, PRIMARY KEY(id))",
        "CREATE NODE TABLE Sale(id STRING, amount DOUBLE, quantity INT64, orderDate TIMESTAMP, PRIMARY KEY(id))",
        "CREATE REL TABLE OF_BRAND(FROM Product TO Brand)",
        "CREATE REL TABLE OF_PRODUCT(FROM Sale TO Product)",
        "CREATE REL TABLE ON_DATE(FROM Sale TO DateKey)",
    ]

    for stmt in ddl_statements:
        try:
            _run_cypher(stmt)
        except Exception as exc:  # pragma: no cover - defensive
            # Most likely "table already exists" on subsequent runs; safe to ignore.
            print(f"Kuzu DDL skipped: {stmt} -> {exc}")


def _batched(df: pd.DataFrame, batch_size: int) -> Iterable[pd.DataFrame]:
    for start in range(0, len(df), batch_size):
        yield df.iloc[start : start + batch_size]


def load_sales_to_kuzu(pbix_path: str | os.PathLike | None = None, batch_size: int = 500) -> None:
    """Ingest PBIX fact/dimension data into Kuzu as a numeric sales graph.

    Builds the following Kuzu schema (see _ensure_schema):
    - Nodes:  Brand(name), Product(id, name, brand), DateKey(id, year, month, day),
      Sale(id, amount, quantity, orderDate)
    - Relationships:
      (p:Product)-[:OF_BRAND]->(b:Brand)
      (s:Sale)-[:OF_PRODUCT]->(p:Product)
      (s:Sale)-[:ON_DATE]->(d:DateKey)

    Data is sourced from the PBIX tables:
      - Amazon_fact (OrderID, ProductID, Quantity, TotalAmount, ...)
      - Product_dim (ProductID, ProductName, Brand)
      - Order_dim (OrderID, OrderDate)
    """

    pbix_file = os.fspath(pbix_path or PBIX_PATH)
    model = PBIXRay(pbix_file)

    amazon_fact = model.get_table("Amazon_fact")
    product_dim = model.get_table("Product_dim")
    order_dim = model.get_table("Order_dim")

    # Join fact with product and order dimensions to get Brand and OrderDate
    df = amazon_fact.merge(
        product_dim[["ProductID", "ProductName", "Brand"]],
        on="ProductID",
        how="left",
    )
    df = df.merge(
        order_dim[["OrderID", "OrderDate"]],
        on="OrderID",
        how="left",
    )

    # Drop rows where we cannot compute a proper sale
    df = df.dropna(subset=["TotalAmount", "Quantity", "Brand", "OrderDate"])

    # Derive date parts and stable IDs
    df["OrderDate"] = pd.to_datetime(df["OrderDate"], errors="coerce")
    df = df.dropna(subset=["OrderDate"])

    df["Year"] = df["OrderDate"].dt.year.astype("int64")
    df["Month"] = df["OrderDate"].dt.month.astype("int64")
    df["Day"] = df["OrderDate"].dt.day.astype("int64")

    df["DateKeyId"] = (
        df["Year"].astype(str).str.zfill(4)
        + "-"
        + df["Month"].astype(str).str.zfill(2)
        + "-"
        + df["Day"].astype(str).str.zfill(2)
    )

    df["SaleId"] = df["OrderID"].astype(str)
    df["Amount"] = df["TotalAmount"].astype(float)
    df["QuantityInt"] = df["Quantity"].astype("int64")

    _ensure_schema()

    cypher = """
    UNWIND $rows AS row
    MERGE (b:Brand {name: row.brand})
    MERGE (p:Product {id: row.product_id})
      ON CREATE SET p.name = row.product_name, p.brand = row.brand
    MERGE (d:DateKey {id: row.date_id})
      ON CREATE SET d.year = row.year, d.month = row.month, d.day = row.day
    MERGE (s:Sale {id: row.sale_id})
      ON CREATE SET s.amount = row.amount, s.quantity = row.quantity
    MERGE (p)-[:OF_BRAND]->(b)
    MERGE (s)-[:OF_PRODUCT]->(p)
    MERGE (s)-[:ON_DATE]->(d)
    """

    for batch in _batched(df, batch_size):
        rows: list[dict[str, Any]] = []
        for _, r in batch.iterrows():
            rows.append(
                {
                    "brand": str(r["Brand"]),
                    "product_id": str(r["ProductID"]),
                    "product_name": str(r.get("ProductName", "")),
                    "sale_id": str(r["SaleId"]),
                    "amount": float(r["Amount"]),
                    "quantity": int(r["QuantityInt"]),
                    "year": int(r["Year"]),
                    "month": int(r["Month"]),
                    "day": int(r["Day"]),
                    "date_id": str(r["DateKeyId"]),
                    "order_date": r["OrderDate"].isoformat(),
                }
            )

        if not rows:
            continue

        _run_cypher(cypher, {"rows": rows})


if __name__ == "__main__":  # pragma: no cover
    load_sales_to_kuzu()
