import re
import pandas as pd

from ..memory import MEMORY


def check_missing(name: str, field: str) -> dict:
    """
    Check for missing values in a specified column of a DataFrame.

    Parameters
    ----------
    name : str
        The name of the DataFrame in memory.
    field : str
        The name of the column to check for missing values.

    Returns
    -------
    dict
        A dictionary containing the field name, count of missing values, rate of missing values, and example IDs of rows with missing values (if an "id" column exists).
    """
    df: pd.DataFrame | None = MEMORY.get(name)
    if df is None:
        return {
            "field": field,
            "error": f"DataFrame '{name}' not found in memory. Available DataFrames: {list(MEMORY.list_objects())}"
        }

    if field not in df.columns:
        return {
            "field": field,
            "error": f"Unknown column '{field}'. Available columns: {list(df.columns)}"
        }

    missing_mask = df[field].isna()
    missing_count = int(missing_mask.sum())
    missing_rate = float(missing_mask.mean())

    example_ids = []
    if "id" in df.columns and missing_count > 0:
        example_ids = df.loc[missing_mask, "id"].head(5).astype(str).tolist()

    return {
        "field": field,
        "missing_count": missing_count,
        "missing_rate": missing_rate,
        "example_ids": example_ids,
    }


def check_allowed_values(
    name: str, 
    field: str, 
    allowed: list, 
    case_insensitive: bool = False, 
    treat_missing_as_issue: bool = False
) -> dict:
    """
    Check if values in a column are within a set of allowed values.

    Parameters
    ----------
    name : str
        The name of the DataFrame in memory.
    field : str
        The name of the column to check.
    allowed : list
        List of allowed values for the column.
    case_insensitive : bool, optional
        If True, perform case-insensitive comparison for string values (default is False).
    treat_missing_as_issue : bool, optional
        If True, missing values are counted as invalid (default is False).

    Returns
    -------
    dict
        A dictionary containing the field name, count of invalid values, rate of invalid values, 
        and example IDs of rows with invalid values (if an "id" column exists).
    """
    df: pd.DataFrame | None = MEMORY.get(name)
    if df is None:
        return {
            "field": field,
            "error": f"DataFrame '{name}' not found in memory. Available DataFrames: {list(MEMORY.list_objects())}"
        }

    if field not in df.columns:
        return {
            "field": field,
            "error": f"Unknown column '{field}'. Available columns: {list(df.columns)}"
        }

    # Create a mask for valid values
    if case_insensitive and df[field].dtype == object:
        # Convert to lowercase for comparison
        allowed_lower = [str(v).lower() if pd.notna(v) else v for v in allowed]
        valid_mask = df[field].apply(
            lambda x: str(x).lower() in allowed_lower if pd.notna(x) else not treat_missing_as_issue
        )
    else:
        valid_mask = df[field].apply(
            lambda x: x in allowed if pd.notna(x) else not treat_missing_as_issue
        )

    invalid_mask = ~valid_mask
    invalid_count = int(invalid_mask.sum())
    invalid_rate = float(invalid_mask.mean())

    example_ids = []
    if "id" in df.columns and invalid_count > 0:
        example_ids = df.loc[invalid_mask, "id"].head(5).astype(str).tolist()

    return {
        "field": field,
        "invalid_count": invalid_count,
        "invalid_rate": invalid_rate,
        "example_ids": example_ids,
        "allowed_values": allowed,
    }


def check_regex(name: str, field: str, expr: str) -> dict:
    """
    Check if values in a column match a regular expression pattern.

    Parameters
    ----------
    name : str
        The name of the DataFrame in memory.
    field : str
        The name of the column to check.
    expr : str
        The regular expression pattern to match against.

    Returns
    -------
    dict
        A dictionary containing the field name, count of non-matching values, rate of non-matching values,
        and example IDs of rows with non-matching values (if an "id" column exists).
    """
    df: pd.DataFrame | None = MEMORY.get(name)
    if df is None:
        return {
            "field": field,
            "error": f"DataFrame '{name}' not found in memory. Available DataFrames: {list(MEMORY.list_objects())}"
        }

    if field not in df.columns:
        return {
            "field": field,
            "error": f"Unknown column '{field}'. Available columns: {list(df.columns)}"
        }

    try:
        pattern = re.compile(expr)
    except re.error as e:
        return {
            "field": field,
            "error": f"Invalid regular expression: {str(e)}"
        }

    # Check if values match the regex (skip missing values)
    non_matching_mask = df[field].notna() & ~df[field].astype(str).str.match(pattern, na=False)
    non_matching_count = int(non_matching_mask.sum())
    non_matching_rate = float(non_matching_mask.sum() / df[field].notna().sum()) if df[field].notna().sum() > 0 else 0.0

    example_ids = []
    if "id" in df.columns and non_matching_count > 0:
        example_ids = df.loc[non_matching_mask, "id"].head(5).astype(str).tolist()

    return {
        "field": field,
        "non_matching_count": non_matching_count,
        "non_matching_rate": non_matching_rate,
        "example_ids": example_ids,
        "regex": expr,
    }


def check_date(
    name: str, 
    field: str, 
    min_date: str | None = None, 
    max_date: str | None = None
) -> dict:
    """
    Check if dates in a column are within a specified range.

    Parameters
    ----------
    name : str
        The name of the DataFrame in memory.
    field : str
        The name of the column to check.
    min_date : str, optional
        The minimum allowed date in ISO format (YYYY-MM-DD).
    max_date : str, optional
        The maximum allowed date in ISO format (YYYY-MM-DD).

    Returns
    -------
    dict
        A dictionary containing the field name, count of out-of-range dates, rate of out-of-range dates,
        and example IDs of rows with out-of-range dates (if an "id" column exists).
    """
    df: pd.DataFrame | None = MEMORY.get(name)
    if df is None:
        return {
            "field": field,
            "error": f"DataFrame '{name}' not found in memory. Available DataFrames: {list(MEMORY.list_objects())}"
        }

    if field not in df.columns:
        return {
            "field": field,
            "error": f"Unknown column '{field}'. Available columns: {list(df.columns)}"
        }

    # Convert to datetime if not already
    try:
        date_series = pd.to_datetime(df[field], errors='coerce')
    except Exception as e:
        return {
            "field": field,
            "error": f"Failed to parse dates: {str(e)}"
        }

    # Create mask for out-of-range dates
    out_of_range_mask = pd.Series([False] * len(df), index=df.index)
    
    if min_date is not None:
        try:
            min_dt = pd.to_datetime(min_date)
            out_of_range_mask |= (date_series.notna() & (date_series < min_dt))
        except Exception as e:
            return {
                "field": field,
                "error": f"Invalid min_date format: {str(e)}"
            }
    
    if max_date is not None:
        try:
            max_dt = pd.to_datetime(max_date)
            out_of_range_mask |= (date_series.notna() & (date_series > max_dt))
        except Exception as e:
            return {
                "field": field,
                "error": f"Invalid max_date format: {str(e)}"
            }

    out_of_range_count = int(out_of_range_mask.sum())
    out_of_range_rate = float(out_of_range_mask.sum() / date_series.notna().sum()) if date_series.notna().sum() > 0 else 0.0

    example_ids = []
    if "id" in df.columns and out_of_range_count > 0:
        example_ids = df.loc[out_of_range_mask, "id"].head(5).astype(str).tolist()

    return {
        "field": field,
        "out_of_range_count": out_of_range_count,
        "out_of_range_rate": out_of_range_rate,
        "example_ids": example_ids,
        "min_date": min_date,
        "max_date": max_date,
    }


def check_length(
    name: str, 
    field: str, 
    min_length: int | None = None, 
    max_length: int | None = None
) -> dict:
    """
    Check if the length of values in a column is within a specified range.

    Parameters
    ----------
    name : str
        The name of the DataFrame in memory.
    field : str
        The name of the column to check.
    min_length : int, optional
        The minimum allowed length for values.
    max_length : int, optional
        The maximum allowed length for values.

    Returns
    -------
    dict
        A dictionary containing the field name, count of invalid length values, rate of invalid length values,
        and example IDs of rows with invalid length values (if an "id" column exists).
    """
    df: pd.DataFrame | None = MEMORY.get(name)
    if df is None:
        return {
            "field": field,
            "error": f"DataFrame '{name}' not found in memory. Available DataFrames: {list(MEMORY.list_objects())}"
        }

    if field not in df.columns:
        return {
            "field": field,
            "error": f"Unknown column '{field}'. Available columns: {list(df.columns)}"
        }

    # Calculate lengths (skip missing values)
    lengths = df[field].astype(str).str.len()
    
    # Create mask for invalid lengths
    invalid_length_mask = pd.Series([False] * len(df), index=df.index)
    
    if min_length is not None:
        invalid_length_mask |= (df[field].notna() & (lengths < min_length))
    
    if max_length is not None:
        invalid_length_mask |= (df[field].notna() & (lengths > max_length))

    invalid_length_count = int(invalid_length_mask.sum())
    invalid_length_rate = float(invalid_length_mask.sum() / df[field].notna().sum()) if df[field].notna().sum() > 0 else 0.0

    example_ids = []
    if "id" in df.columns and invalid_length_count > 0:
        example_ids = df.loc[invalid_length_mask, "id"].head(5).astype(str).tolist()

    return {
        "field": field,
        "invalid_length_count": invalid_length_count,
        "invalid_length_rate": invalid_length_rate,
        "example_ids": example_ids,
        "min_length": min_length,
        "max_length": max_length,
    }


def check_number_range(
    name: str, 
    field: str, 
    min_value: float | None = None, 
    max_value: float | None = None
) -> dict:
    """
    Check if numeric values in a column are within a specified range.

    Parameters
    ----------
    name : str
        The name of the DataFrame in memory.
    field : str
        The name of the column to check.
    min_value : float, optional
        The minimum allowed value for the column.
    max_value : float, optional
        The maximum allowed value for the column.

    Returns
    -------
    dict
        A dictionary containing the field name, count of out-of-range values, rate of out-of-range values,
        and example IDs of rows with out-of-range values (if an "id" column exists).
    """
    df: pd.DataFrame | None = MEMORY.get(name)
    if df is None:
        return {
            "field": field,
            "error": f"DataFrame '{name}' not found in memory. Available DataFrames: {list(MEMORY.list_objects())}"
        }

    if field not in df.columns:
        return {
            "field": field,
            "error": f"Unknown column '{field}'. Available columns: {list(df.columns)}"
        }

    # Convert to numeric if not already
    try:
        numeric_series = pd.to_numeric(df[field], errors='coerce')
    except Exception as e:
        return {
            "field": field,
            "error": f"Failed to convert to numeric: {str(e)}"
        }

    # Create mask for out-of-range values
    out_of_range_mask = pd.Series([False] * len(df), index=df.index)
    
    if min_value is not None:
        out_of_range_mask |= (numeric_series.notna() & (numeric_series < min_value))
    
    if max_value is not None:
        out_of_range_mask |= (numeric_series.notna() & (numeric_series > max_value))

    out_of_range_count = int(out_of_range_mask.sum())
    out_of_range_rate = float(out_of_range_mask.sum() / numeric_series.notna().sum()) if numeric_series.notna().sum() > 0 else 0.0

    example_ids = []
    if "id" in df.columns and out_of_range_count > 0:
        example_ids = df.loc[out_of_range_mask, "id"].head(5).astype(str).tolist()

    return {
        "field": field,
        "out_of_range_count": out_of_range_count,
        "out_of_range_rate": out_of_range_rate,
        "example_ids": example_ids,
        "min_value": min_value,
        "max_value": max_value,
    }