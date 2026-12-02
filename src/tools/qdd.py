"""Outils internes : navigation dans la base et contrôles qualité / conformité (QDD)."""

from ..qdd.checks import (
    check_allowed_values, check_date, check_length, check_missing,
    check_number_range, check_regex,
)
from ..qdd.compliance import (
    check_chronology, check_condition, check_duplicates, check_join_condition,
    check_referential_integrity, check_related_existence,
)
from ..qdd.data import get_columns, get_rows, list_memory, load_data
from ..registry import register

register(
    # Navigation
    list_memory, get_columns, get_rows, load_data,
    # Qualité (une colonne)
    check_missing, check_allowed_values, check_regex, check_date, check_length, check_number_range,
    # Conformité (plusieurs colonnes / tables)
    check_referential_integrity, check_condition, check_chronology, check_duplicates,
    check_related_existence, check_join_condition,
)
