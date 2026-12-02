"""Outils de chargement et de navigation des données (repris du projet QDD)."""

import sqlite3

import pandas as pd

from ..memory import MEMORY


def load_data(path: str, name: str) -> str:
    """
    Load a CSV file into a pandas DataFrame and store it in memory.

    Parameters
    ----------
    path : str
        The file path to the CSV file.
    name : str
        The name to use for storing the DataFrame in memory.

    Returns
    -------
    str
        A confirmation message indicating the DataFrame was loaded and stored.
    """
    df = pd.read_csv(path)
    for c in df.columns:
        if df[c].dtype == "object":
            df[c] = df[c].astype(str).str.strip().replace({"": pd.NA, "nan": pd.NA, "None": pd.NA})
    MEMORY.set(name, df)
    return f"DataFrame loaded from '{path}' and stored in memory as '{name}' with shape {df.shape}."


def _clean_object_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Strip whitespace and normalise empty markers to NA on text columns."""
    for c in df.columns:
        if df[c].dtype == "object":
            df[c] = df[c].astype(str).str.strip().replace(
                {"": pd.NA, "nan": pd.NA, "None": pd.NA}
            )
    return df


def load_database(path: str) -> str:
    """
    Load every table of a SQLite database into memory as a DataFrame.

    Each table is stored in memory under its own table name, so the
    column-level and compliance checks can be run on it directly.

    Parameters
    ----------
    path : str
        The file path to the SQLite database file.

    Returns
    -------
    str
        A confirmation message listing the loaded tables and their shapes.
    """
    conn = sqlite3.connect(path)
    try:
        tables = pd.read_sql_query(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name", conn
        )["name"].tolist()
        loaded = []
        for table in tables:
            df = _clean_object_columns(pd.read_sql_query(f'SELECT * FROM "{table}"', conn))
            MEMORY.set(table, df)
            loaded.append(f"{table} {df.shape}")
    finally:
        conn.close()
    return f"Loaded {len(loaded)} tables from '{path}': " + ", ".join(loaded) + "."


def get_rows(
    name: str,
    condition: str | None = None,
    columns: list[str] | None = None,
    limit: int = 20,
) -> dict:
    """
    Read actual rows from a DataFrame stored in memory, to inspect cell values.

    Use this to read the content of a table, for example the definition of a
    business rule (`rule_name`, `severity`) before deciding which check to apply,
    or to look at a few example records.

    Parameters
    ----------
    name : str
        The name of the DataFrame in memory.
    condition : str, optional
        A pandas query string to filter rows (e.g. "rule_id == 'RULE_002'").
        If omitted, the first rows are returned.
    columns : list[str], optional
        Subset of columns to return. If omitted, all columns are returned.
    limit : int, optional
        Maximum number of rows to return (default 20).

    Returns
    -------
    dict
        A dictionary with the matched row count and a list of records
        (one dict per row).
    """
    df = MEMORY.get(name)

    if condition:
        try:
            df = df.query(condition, engine="python")
        except Exception as e:
            return {"name": name, "error": f"Failed to evaluate condition: {e}"}

    if columns:
        missing = [c for c in columns if c not in df.columns]
        if missing:
            return {
                "name": name,
                "error": f"Unknown columns {missing}. Available: {df.columns.tolist()}",
            }
        df = df[columns]

    total = int(len(df))
    records = df.head(int(limit)).astype(object).where(pd.notna(df.head(int(limit))), None).to_dict(orient="records")
    return {"name": name, "match_count": total, "rows": records}


def get_columns(name: str) -> list[str]:
    """
    Get a list of column names from a DataFrame stored in memory.

    Parameters
    ----------
    name : str
        The name of the DataFrame in memory.

    Returns
    -------
    list[str]
        A list of column names.
    """
    df = MEMORY.get(name)
    return df.columns.tolist()


def list_memory() -> list[str]:
    """
    List all objects currently stored in memory.

    Returns
    -------
    list[str]
        A list of all object names stored in memory.
    """
    return MEMORY.list_objects()
