"""
Property-based test P17: PlatformConfig defaults.

For any random config dict and any key from DEFAULTS,
PlatformConfig(data).get(key) returns either the value from the data dict
(if present at the correct nesting level) or the documented default from DEFAULTS.

Validates: Requirements 10.1–10.4
"""

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from shared.platform_config import PlatformConfig, DEFAULTS


# --- Strategies ---

# Strategy for JSON-safe primitive values (matching config value types)
json_primitives = st.one_of(
    st.integers(min_value=-10000, max_value=10000),
    st.floats(min_value=-1000, max_value=1000, allow_nan=False, allow_infinity=False),
    st.booleans(),
    st.text(min_size=0, max_size=50),
)

# Strategy for flat config dicts (random keys → random values)
flat_config = st.dictionaries(
    keys=st.text(min_size=1, max_size=20),
    values=json_primitives,
    max_size=10,
)

# Build a nested config dict that mirrors the platform_config.json structure.
# Keys in DEFAULTS use dot-notation (e.g. "conversion_engine.port").
# The actual data dict is nested: {"conversion_engine": {"port": 8001}}.
# This strategy randomly populates some of those nested paths with random values.
def _nested_config_strategy():
    """Generate a random config dict that may or may not contain DEFAULTS keys."""
    # Collect the unique top-level groups and their sub-keys
    groups: dict[str, list[str]] = {}
    single_keys: list[str] = []
    for key in DEFAULTS:
        parts = key.split(".")
        if len(parts) == 2:
            groups.setdefault(parts[0], []).append(parts[1])
        else:
            single_keys.append(key)

    # For each group, optionally include some sub-keys with random values
    group_strategies = {}
    for group, sub_keys in groups.items():
        sub_dict = {}
        for sk in sub_keys:
            sub_dict[sk] = st.one_of(st.just(None), json_primitives)
        group_strategies[group] = st.fixed_dictionaries(sub_dict)

    # For single-level keys (e.g. "schemas_dir"), optionally include them
    single_strategies = {}
    for sk in single_keys:
        single_strategies[sk] = st.one_of(st.just(None), json_primitives)

    @st.composite
    def build(draw):
        data = {}
        for group, sub_st in group_strategies.items():
            include_group = draw(st.booleans())
            if include_group:
                sub_vals = draw(sub_st)
                # Filter out None entries (simulates missing keys)
                filtered = {k: v for k, v in sub_vals.items() if v is not None}
                if filtered:
                    data[group] = filtered
        for sk, val_st in single_strategies.items():
            val = draw(val_st)
            if val is not None:
                data[sk] = val
        return data

    return build()


nested_config = _nested_config_strategy()


def _resolve_nested(data: dict, key_path: str):
    """Resolve a dot-separated key path in a nested dict.
    Returns (True, value) if found, (False, None) if not."""
    keys = key_path.split(".")
    val = data
    for k in keys:
        if not isinstance(val, dict) or k not in val:
            return False, None
        val = val[k]
    return True, val


# --- Property Tests ---


class TestPlatformConfigDefaults:
    """P17: PlatformConfig defaults property test."""

    @given(data=nested_config, key=st.sampled_from(sorted(DEFAULTS.keys())))
    @settings(max_examples=100)
    def test_get_returns_data_value_or_default(self, data, key):
        """
        **Validates: Requirements 10.1–10.4**

        For any random config dict and any key from DEFAULTS,
        PlatformConfig(data).get(key) should return:
        - the value from data if present at the correct nesting level, OR
        - the documented default from DEFAULTS otherwise.
        """
        config = PlatformConfig(data)
        result = config.get(key)

        found, nested_val = _resolve_nested(data, key)
        if found:
            assert result == nested_val, (
                f"Key '{key}': expected value from data ({nested_val!r}), got {result!r}"
            )
        else:
            assert result == DEFAULTS[key], (
                f"Key '{key}': expected default ({DEFAULTS[key]!r}), got {result!r}"
            )

    @given(data=nested_config)
    @settings(max_examples=100)
    def test_all_defaults_accessible_from_empty_subset(self, data):
        """
        **Validates: Requirements 10.4**

        Every key in DEFAULTS is always accessible via get() — never returns None
        unless the default itself is None.
        """
        config = PlatformConfig(data)
        for key, default_val in DEFAULTS.items():
            result = config.get(key)
            assert result is not None or default_val is None, (
                f"Key '{key}' returned None but default is {default_val!r}"
            )

    @given(data=flat_config)
    @settings(max_examples=100)
    def test_empty_config_always_returns_defaults(self, data):
        """
        **Validates: Requirements 10.4**

        When config data has no matching nested structure for any DEFAULTS key,
        get() returns the documented default for every key.
        """
        # flat_config uses random string keys that are very unlikely to match
        # the nested structure expected by PlatformConfig.get()
        config = PlatformConfig(data)
        for key, default_val in DEFAULTS.items():
            found, _ = _resolve_nested(data, key)
            if not found:
                result = config.get(key)
                assert result == default_val, (
                    f"Key '{key}': expected default {default_val!r}, got {result!r}"
                )
