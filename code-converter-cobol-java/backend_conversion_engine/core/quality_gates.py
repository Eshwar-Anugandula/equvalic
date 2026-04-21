"""Strict quality gate failures after generation (see generation.quality_gates in YAML)."""


class QualityGateFailure(RuntimeError):
    """Raised when ``generation.quality_gates.strict`` verification fails."""

    pass
