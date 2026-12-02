"""Business-compliance and cross-table data-quality checks.

These tools complement the column-level checks in ``checks.py``. Where the
latter validate a single field in isolation (missing values, allowed values,
ranges...), the tools here express **insurance business rules** that span
several fields or several tables:

- referential integrity between tables (orphan foreign keys),
- single-table business rules (e.g. terminated contract with active direct
  debit, reimbursement above the deductible without a manual review),
- chronological coherence between two dates,
- duplicate detection (e.g. duplicate claims),
- required related records (e.g. a reimbursed claim must have a validated
  supporting document),
- cross-table rules joining two tables (e.g. a claim approved on a terminated
  contract).

All tools read DataFrames previously loaded into ``MEMORY`` with ``load_data``
and return a JSON-serialisable summary: the number and rate of violating rows,
plus a few example identifiers to make the finding actionable.
"""

import pandas as pd

from ..memory import MEMORY


def _get_df(name: str) -> tuple[pd.DataFrame | None, dict | None]:
    """Fetch a DataFrame from memory, returning ``(df, error_dict)``."""
    if not MEMORY.exists(name):
        return None, {
            "error": f"DataFrame '{name}' not found in memory. "
                     f"Available DataFrames: {MEMORY.list_objects()}"
        }
    return MEMORY.get(name), None


def _pick_id_column(df: pd.DataFrame) -> str | None:
    """Return the most likely identifier column ('id' or first '*_id')."""
    if "id" in df.columns:
        return "id"
    for col in df.columns:
        if col.endswith("_id"):
            return col
    return None


def _examples(df: pd.DataFrame, mask: pd.Series, limit: int = 5) -> list[str]:
    """Return up to ``limit`` example identifiers for the flagged rows."""
    id_col = _pick_id_column(df)
    if id_col is None or not mask.any():
        return []
    return df.loc[mask, id_col].head(limit).astype(str).tolist()


def check_referential_integrity(
    name: str, field: str, ref_name: str, ref_field: str
) -> dict:
    """
    Check that every value of a foreign-key column exists in a reference table
    (detect orphan references). Missing/NA values are ignored.

    Use it to validate relational integrity, e.g. that every
    ``insurance_contracts.insured_id`` exists in ``insured_persons.insured_id``,
    or that every ``claims.contract_id`` exists in
    ``insurance_contracts.contract_id``.

    Parameters
    ----------
    name : str
        Name of the child DataFrame holding the foreign key.
    field : str
        Foreign-key column in ``name``.
    ref_name : str
        Name of the parent/reference DataFrame.
    ref_field : str
        Primary-key column in ``ref_name``.

    Returns
    -------
    dict
        Count and rate of orphan rows (foreign key not found in the reference
        table) and example identifiers.
    """
    df, err = _get_df(name)
    if err:
        return {"field": field, **err}
    ref_df, err = _get_df(ref_name)
    if err:
        return {"field": field, **err}
    if field not in df.columns:
        return {"field": field, "error": f"Unknown column '{field}'. Available columns: {list(df.columns)}"}
    if ref_field not in ref_df.columns:
        return {"field": ref_field, "error": f"Unknown column '{ref_field}'. Available columns: {list(ref_df.columns)}"}

    ref_values = set(ref_df[ref_field].dropna().astype(str))
    present = df[field].notna()
    orphan_mask = present & ~df[field].astype(str).isin(ref_values)

    orphan_count = int(orphan_mask.sum())
    denom = int(present.sum())
    return {
        "field": field,
        "reference": f"{ref_name}.{ref_field}",
        "orphan_count": orphan_count,
        "orphan_rate": float(orphan_count / denom) if denom else 0.0,
        "example_ids": _examples(df, orphan_mask),
    }


def check_condition(name: str, condition: str, description: str | None = None) -> dict:
    """
    Flag rows of a single table that violate a business rule, expressed as a
    pandas query string describing the *violating* condition. Rows matching the
    condition are counted as non-compliant.

    Boolean columns are real booleans (compare with ``== True`` / ``== False``);
    string columns compare with quotes (``contract_status == 'Terminated'``).
    Combine clauses with ``and`` / ``or`` and reference any column of the table.

    Examples (insurance use cases)
    ------------------------------
    - Active contract with mandatory underwriting not completed:
      ``"contract_status == 'Active' and underwriting_required == True and underwriting_completed == False"``
    - Terminated contract with direct debit still active:
      ``"contract_status == 'Terminated' and direct_debit_active == True"``
    - Active contract without IBAN:
      ``"contract_status == 'Active' and iban_provided == False"``
    - Active contract without declared beneficiary:
      ``"contract_status == 'Active' and beneficiary_declared == False"``
    - Probable fraud ignored (no human review):
      ``"fraud_score > 0.8 and manual_review_done == False"``
    - Automated decision on a high-fraud claim without manual review:
      ``"automated_decision == True and fraud_score > 0.8 and manual_review_done == False"``
    - Aberrant reimbursement (more reimbursed than claimed):
      ``"amount_reimbursed > amount_claimed"``
    - Abnormal processing delay (> 90 days):
      ``"processing_delay_days > 90"``

    Parameters
    ----------
    name : str
        Name of the DataFrame in memory.
    condition : str
        Pandas query describing the violating rows.
    description : str, optional
        Human-readable label for the rule (echoed back in the result).

    Returns
    -------
    dict
        Count and rate of violating rows and example identifiers.
    """
    df, err = _get_df(name)
    if err:
        return {"condition": condition, **err}

    try:
        violating = df.query(condition, engine="python")
    except Exception as e:
        return {"condition": condition, "error": f"Failed to evaluate condition: {e}"}

    mask = df.index.isin(violating.index)
    mask = pd.Series(mask, index=df.index)
    count = int(mask.sum())
    return {
        "rule": description,
        "condition": condition,
        "violation_count": count,
        "violation_rate": float(count / len(df)) if len(df) else 0.0,
        "example_ids": _examples(df, mask),
    }


def check_chronology(
    name: str, earlier_field: str, later_field: str, allow_equal: bool = True
) -> dict:
    """
    Check chronological coherence between two date columns: ``earlier_field``
    must not be after ``later_field``. Flags rows where the order is violated.
    Rows where either date is missing are ignored.

    Examples
    --------
    - ``subscription_date`` must precede ``effective_date``.
    - ``effective_date`` must precede ``termination_date``.
    - ``claim_date`` must precede ``declaration_date``.

    Parameters
    ----------
    name : str
        Name of the DataFrame in memory.
    earlier_field : str
        Column expected to hold the earlier date.
    later_field : str
        Column expected to hold the later date.
    allow_equal : bool, optional
        If True (default), equal dates are valid; if False, they are flagged.

    Returns
    -------
    dict
        Count and rate of rows where ``earlier_field`` is after
        ``later_field`` and example identifiers.
    """
    df, err = _get_df(name)
    if err:
        return {"fields": [earlier_field, later_field], **err}
    for f in (earlier_field, later_field):
        if f not in df.columns:
            return {"field": f, "error": f"Unknown column '{f}'. Available columns: {list(df.columns)}"}

    earlier = pd.to_datetime(df[earlier_field], errors="coerce")
    later = pd.to_datetime(df[later_field], errors="coerce")
    both = earlier.notna() & later.notna()
    if allow_equal:
        mask = both & (earlier > later)
    else:
        mask = both & (earlier >= later)

    count = int(mask.sum())
    denom = int(both.sum())
    return {
        "earlier_field": earlier_field,
        "later_field": later_field,
        "violation_count": count,
        "violation_rate": float(count / denom) if denom else 0.0,
        "example_ids": _examples(df, mask),
    }


def check_duplicates(name: str, fields: list[str]) -> dict:
    """
    Detect duplicate records: rows sharing the same combination of values across
    ``fields``. Useful to surface duplicate claims (e.g. same contract, type,
    date and amount) or duplicated identities.

    Parameters
    ----------
    name : str
        Name of the DataFrame in memory.
    fields : list[str]
        Columns whose value combination defines a duplicate.

    Returns
    -------
    dict
        Number of duplicate rows (rows beyond the first of each group), the
        number of distinct duplicated groups, and example identifiers.
    """
    df, err = _get_df(name)
    if err:
        return {"fields": fields, **err}
    missing = [f for f in fields if f not in df.columns]
    if missing:
        return {"fields": fields, "error": f"Unknown columns {missing}. Available columns: {list(df.columns)}"}

    dup_mask = df.duplicated(subset=fields, keep="first")
    group_mask = df.duplicated(subset=fields, keep=False)
    duplicate_rows = int(dup_mask.sum())
    duplicate_groups = int(df[group_mask].groupby(fields).ngroups) if duplicate_rows else 0
    return {
        "fields": fields,
        "duplicate_rows": duplicate_rows,
        "duplicate_groups": duplicate_groups,
        "duplicate_rate": float(duplicate_rows / len(df)) if len(df) else 0.0,
        "example_ids": _examples(df, group_mask),
    }


def check_related_existence(
    name: str,
    key_field: str,
    related_name: str,
    related_key_field: str,
    subset_condition: str | None = None,
    related_condition: str | None = None,
    related_entity_field: str | None = None,
    related_entity_value: str | None = None,
) -> dict:
    """
    Check that each entity has at least one qualifying related record. Flags
    entities (optionally filtered by ``subset_condition``) for which no record
    in ``related_name`` matches on the key (and satisfies ``related_condition``).

    Handles the polymorphic ``supporting_documents`` table via
    ``related_entity_field`` / ``related_entity_value`` (e.g. keep only rows
    where ``related_entity == 'Claim'`` before matching on ``related_id``).

    Examples (insurance use cases)
    ------------------------------
    - Reimbursed claim without any received & validated supporting document::

        check_related_existence(
            "claims", "claim_id", "supporting_documents", "related_id",
            subset_condition="amount_reimbursed > 0",
            related_condition="received_flag == True and validated_flag == True",
            related_entity_field="related_entity", related_entity_value="Claim")

    - Premium contract without any supporting document::

        check_related_existence(
            "insurance_contracts", "contract_id", "supporting_documents", "related_id",
            subset_condition="coverage_level == 'Premium'",
            related_entity_field="related_entity", related_entity_value="Contract")

    Parameters
    ----------
    name : str
        Name of the parent DataFrame (the entities to check).
    key_field : str
        Identifier column in ``name``.
    related_name : str
        Name of the related DataFrame (e.g. ``supporting_documents``).
    related_key_field : str
        Column in ``related_name`` that references ``key_field``.
    subset_condition : str, optional
        Pandas query restricting which parent rows must have a related record.
    related_condition : str, optional
        Pandas query a related record must satisfy to count as qualifying.
    related_entity_field : str, optional
        Column in ``related_name`` discriminating the entity type (polymorphic).
    related_entity_value : str, optional
        Value of ``related_entity_field`` to keep (e.g. ``'Claim'``).

    Returns
    -------
    dict
        Count and rate of parent rows lacking a qualifying related record and
        example identifiers.
    """
    df, err = _get_df(name)
    if err:
        return {"key_field": key_field, **err}
    rel, err = _get_df(related_name)
    if err:
        return {"key_field": key_field, **err}
    if key_field not in df.columns:
        return {"field": key_field, "error": f"Unknown column '{key_field}'. Available columns: {list(df.columns)}"}
    if related_key_field not in rel.columns:
        return {"field": related_key_field, "error": f"Unknown column '{related_key_field}'. Available columns: {list(rel.columns)}"}

    # Restrict the parent rows to the ones the rule applies to.
    if subset_condition:
        try:
            subset = df.query(subset_condition, engine="python")
        except Exception as e:
            return {"subset_condition": subset_condition, "error": f"Failed to evaluate subset_condition: {e}"}
    else:
        subset = df

    # Filter related records: entity type, then qualifying condition.
    qualifying = rel
    if related_entity_field and related_entity_value is not None:
        if related_entity_field not in rel.columns:
            return {"field": related_entity_field, "error": f"Unknown column '{related_entity_field}'. Available columns: {list(rel.columns)}"}
        qualifying = qualifying[qualifying[related_entity_field].astype(str) == str(related_entity_value)]
    if related_condition:
        try:
            qualifying = qualifying.query(related_condition, engine="python")
        except Exception as e:
            return {"related_condition": related_condition, "error": f"Failed to evaluate related_condition: {e}"}

    qualifying_keys = set(qualifying[related_key_field].dropna().astype(str))
    missing_mask = ~subset[key_field].astype(str).isin(qualifying_keys)

    count = int(missing_mask.sum())
    return {
        "name": name,
        "related": related_name,
        "subset_condition": subset_condition,
        "related_condition": related_condition,
        "checked_rows": int(len(subset)),
        "missing_related_count": count,
        "missing_related_rate": float(count / len(subset)) if len(subset) else 0.0,
        "example_ids": subset.loc[missing_mask, key_field].head(5).astype(str).tolist(),
    }


def check_join_condition(
    left_name: str,
    left_key: str,
    right_name: str,
    right_key: str,
    condition: str,
    description: str | None = None,
) -> dict:
    """
    Flag cross-table business-rule violations: join two tables on a key, then
    count rows matching ``condition`` (which describes the violation). Columns
    present in both tables keep the left name; the right-side duplicate is
    suffixed with ``_right``.

    Examples (insurance use cases)
    ------------------------------
    - Claim approved/reimbursed on a terminated contract (join claims↔contracts)::

        check_join_condition(
            "claims", "contract_id", "insurance_contracts", "contract_id",
            condition="claim_status == 'Approved' and contract_status == 'Terminated'")

    - High-risk insured on a contract without premium coverage
      (join contracts↔insured)::

        check_join_condition(
            "insurance_contracts", "insured_id", "insured_persons", "insured_id",
            condition="high_risk_profile == True and coverage_level == 'Basic'")

    - Compliance alert pointing at a non-existent / mismatched rule
      (join alerts↔rules) — prefer check_referential_integrity for pure orphans.

    Parameters
    ----------
    left_name : str
        Name of the left DataFrame (the rows being flagged).
    left_key : str
        Join key in the left DataFrame.
    right_name : str
        Name of the right DataFrame.
    right_key : str
        Join key in the right DataFrame.
    condition : str
        Pandas query over the joined frame describing the violating rows.
    description : str, optional
        Human-readable label for the rule (echoed back).

    Returns
    -------
    dict
        Count and rate (over matched rows) of violating rows and example
        identifiers.
    """
    left, err = _get_df(left_name)
    if err:
        return {"condition": condition, **err}
    right, err = _get_df(right_name)
    if err:
        return {"condition": condition, **err}
    if left_key not in left.columns:
        return {"field": left_key, "error": f"Unknown column '{left_key}'. Available columns: {list(left.columns)}"}
    if right_key not in right.columns:
        return {"field": right_key, "error": f"Unknown column '{right_key}'. Available columns: {list(right.columns)}"}

    merged = left.merge(
        right,
        how="inner",
        left_on=left_key,
        right_on=right_key,
        suffixes=("", "_right"),
    )

    try:
        violating = merged.query(condition, engine="python")
    except Exception as e:
        return {"condition": condition, "error": f"Failed to evaluate condition on joined frame: {e}. Joined columns: {list(merged.columns)}"}

    id_col = _pick_id_column(left) or left_key
    examples = violating[id_col].head(5).astype(str).tolist() if id_col in violating.columns else []
    return {
        "rule": description,
        "left": left_name,
        "right": right_name,
        "condition": condition,
        "matched_rows": int(len(merged)),
        "violation_count": int(len(violating)),
        "violation_rate": float(len(violating) / len(merged)) if len(merged) else 0.0,
        "example_ids": examples,
    }
