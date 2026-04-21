"""
Scoped symbol resolution for JCL symbolic variables.

Tracks variable definitions from SET statements and PROC parameter
defaults, supporting nested scoped resolution during PROC inlining.

Scoping model
-------------
- **Global scope**: SET statements at job level.
- **PROC scope**: pushed when entering a PROC invocation, popped on exit.
- **Override precedence**: EXEC overrides > PROC defaults > global SET.

Substitution rules
------------------
- ``&NAME``   → resolved value (no trailing period).
- ``&NAME.``  → resolved value (one period consumed as terminator).
- ``&NAME..X`` → ``[value].X`` (first period consumed, second preserved).
- ``&&NAME``  → passed through unchanged (temporary dataset reference).
- Recognised system symbols (``&YYMMDD``, ``&SYSUID``, …) pass through
  unchanged.

Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from .ast import ParseWarning, TodoMarker

logger = logging.getLogger(__name__)

# Default set of recognised JES system symbols that pass through unchanged.
DEFAULT_SYSTEM_SYMBOLS: Set[str] = frozenset({
    "YYMMDD", "LYYMMDD", "SYSUID", "JOBNAME", "SYSPLEX",
    "YYDDD", "LYYDDD", "JESSION", "SYSNAME", "SYSCLONE",
    "SYSMEMBER",
})

# Regex that matches a symbolic variable reference in JCL text.
# Group 1: optional leading '&' (making it &&  → temp DSN ref)
# Group 2: the variable name ([A-Z@#$][A-Z0-9@#$]{0,7})
# Group 3: optional trailing period (delimiter)
_SYMBOLIC_RE = re.compile(
    r"&(&?)"                          # literal '&' + optional second '&'
    r"([A-Z@#$][A-Z0-9@#$]{0,7})"    # variable name
    r"(\.?)",                          # optional period delimiter
    re.IGNORECASE,
)


class UnresolvedSymbolError(Exception):
    """Raised when *unresolved_symbol_policy* is ``'error'``."""

    def __init__(self, name: str, *, source_line: int = 0) -> None:
        self.name = name
        self.source_line = source_line
        super().__init__(f"Unresolved symbolic variable &{name} at line {source_line}")


# ---------------------------------------------------------------------------
# SymbolScope — a single level in the scope chain
# ---------------------------------------------------------------------------


@dataclass
class SymbolScope:
    """A single scope level in the symbol table.

    Each scope holds its own bindings and a reference to its parent.
    Resolution walks up the chain until a binding is found.
    """

    parent: Optional[SymbolScope] = None
    bindings: Dict[str, str] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def get(self, name: str) -> Optional[str]:
        """Look up *name* in this scope only (case-insensitive)."""
        return self.bindings.get(name.upper())

    def set(self, name: str, value: str) -> None:
        """Define or overwrite *name* in this scope (case-insensitive)."""
        self.bindings[name.upper()] = value


# ---------------------------------------------------------------------------
# SymbolTable — scoped resolution engine
# ---------------------------------------------------------------------------


class SymbolTable:
    """Scoped symbol resolution for JCL symbolic variables.

    Parameters
    ----------
    system_symbols:
        Set of symbol names (without ``&``) that are recognised as JES
        system symbols and passed through unchanged.  Defaults to
        :data:`DEFAULT_SYSTEM_SYMBOLS`.
    unresolved_symbol_policy:
        What to do when a variable cannot be resolved:

        * ``'error'``        – raise :class:`UnresolvedSymbolError`.
        * ``'warn_preserve'`` – keep the ``&NAME`` literal and emit a
          :class:`ParseWarning`.
        * ``'warn_todo'``    – emit a :class:`TodoMarker`.
    """

    def __init__(
        self,
        *,
        system_symbols: Optional[Set[str]] = None,
        unresolved_symbol_policy: str = "warn_preserve",
    ) -> None:
        if unresolved_symbol_policy not in ("error", "warn_preserve", "warn_todo"):
            raise ValueError(
                f"Invalid unresolved_symbol_policy: {unresolved_symbol_policy!r}. "
                "Must be 'error', 'warn_preserve', or 'warn_todo'."
            )
        self._policy = unresolved_symbol_policy

        # Normalise system symbols to upper-case for case-insensitive matching.
        if system_symbols is not None:
            self._system_symbols: Set[str] = {s.upper() for s in system_symbols}
        else:
            self._system_symbols = {s.upper() for s in DEFAULT_SYSTEM_SYMBOLS}

        # The scope chain.  There is always at least one (global) scope.
        self._current = SymbolScope()

        # Diagnostics accumulated during substitution.
        self.warnings: List[ParseWarning] = []
        self.todo_markers: List[TodoMarker] = []

    # ------------------------------------------------------------------
    # Scope management
    # ------------------------------------------------------------------

    def push_scope(self, defaults: Optional[Dict[str, str]] = None) -> None:
        """Push a new scope (e.g. when entering a PROC invocation).

        *defaults* are the PROC's default parameter values.  EXEC
        overrides should be applied afterwards via :meth:`define`.
        """
        child = SymbolScope(parent=self._current)
        if defaults:
            for name, value in defaults.items():
                child.set(name, value)
        self._current = child

    def pop_scope(self) -> None:
        """Pop the current scope, returning to the parent.

        Raises :class:`RuntimeError` if attempting to pop the global scope.
        """
        if self._current.parent is None:
            raise RuntimeError("Cannot pop the global (root) scope")
        self._current = self._current.parent

    # ------------------------------------------------------------------
    # Define / resolve
    # ------------------------------------------------------------------

    def define(self, name: str, value: str) -> None:
        """Define (or overwrite) a variable in the current scope."""
        self._current.set(name, value)

    def resolve(self, name: str) -> Optional[str]:
        """Resolve *name* by walking the scope chain (innermost first).

        Returns ``None`` if the variable is not defined in any scope.
        """
        upper_name = name.upper()
        scope: Optional[SymbolScope] = self._current
        while scope is not None:
            val = scope.get(upper_name)
            if val is not None:
                return val
            scope = scope.parent
        return None


    # ------------------------------------------------------------------
    # Substitution
    # ------------------------------------------------------------------

    def substitute(
        self,
        text: str,
        *,
        source_line: int = 0,
        source_member: Optional[str] = None,
    ) -> str:
        """Replace all ``&NAME`` references in *text* with resolved values.

        Handles:
        - ``&&NAME`` → passed through unchanged (temporary DSN ref).
        - Recognised system symbols → passed through unchanged.
        - ``&NAME.``  → value with one period consumed as terminator.
        - ``&NAME..X`` → ``[value].X`` (first period consumed).
        - Unresolved variables → handled per *unresolved_symbol_policy*.

        Parameters
        ----------
        text:
            The text containing symbolic variable references.
        source_line:
            Original source line number for diagnostics.
        source_member:
            INCLUDE member name for diagnostics (if applicable).

        Returns
        -------
        str
            The text with all resolvable variables substituted.
        """

        def _replace(match: re.Match) -> str:
            double_amp = match.group(1)   # '' or '&'
            var_name = match.group(2)
            period = match.group(3)       # '' or '.'
            upper_name = var_name.upper()

            # ── Temporary dataset reference (&&NAME) ──────────────
            if double_amp == "&":
                # Reconstruct the original text unchanged.
                return f"&&{var_name}{period}"

            # ── System symbol passthrough ─────────────────────────
            if upper_name in self._system_symbols:
                return f"&{var_name}{period}"

            # ── Normal symbolic variable ──────────────────────────
            value = self.resolve(var_name)

            if value is not None:
                # Period delimiter consumption: one period is consumed
                # as the variable terminator and does NOT appear in output.
                # A second period (if present) is preserved — but that
                # second period is *not* part of this match; it will be
                # the next character in the string.  The regex already
                # captures at most one period, so we simply drop it.
                return value

            # ── Unresolved variable ───────────────────────────────
            return self._handle_unresolved(
                var_name, period, source_line, source_member,
            )

        return _SYMBOLIC_RE.sub(_replace, text)

    # ------------------------------------------------------------------
    # Unresolved-variable policy handlers
    # ------------------------------------------------------------------

    def _handle_unresolved(
        self,
        name: str,
        period: str,
        source_line: int,
        source_member: Optional[str],
    ) -> str:
        """Apply the configured policy for an unresolved variable."""

        if self._policy == "error":
            raise UnresolvedSymbolError(name, source_line=source_line)

        if self._policy == "warn_todo":
            self.todo_markers.append(
                TodoMarker(
                    kind="unresolved_symbol",
                    reason=f"Symbolic variable &{name} could not be resolved",
                    original_text=f"&{name}{period}",
                    source_line=source_line,
                    source_member=source_member,
                )
            )
            # Still preserve the literal so downstream can see it.
            return f"&{name}{period}"

        # Default: warn_preserve
        self.warnings.append(
            ParseWarning(
                code="W001",
                message=f"Unresolved symbolic variable &{name}",
                line=source_line,
            )
        )
        return f"&{name}{period}"

    # ------------------------------------------------------------------
    # Convenience helpers
    # ------------------------------------------------------------------

    @property
    def depth(self) -> int:
        """Return the current scope depth (0 = global)."""
        d = 0
        scope: Optional[SymbolScope] = self._current
        while scope is not None and scope.parent is not None:
            d += 1
            scope = scope.parent
        return d

    def snapshot(self) -> Dict[str, str]:
        """Return a flat dict of all visible bindings (innermost wins)."""
        layers: List[Dict[str, str]] = []
        scope: Optional[SymbolScope] = self._current
        while scope is not None:
            layers.append(scope.bindings)
            scope = scope.parent
        # Merge from outermost to innermost so inner wins.
        merged: Dict[str, str] = {}
        for layer in reversed(layers):
            merged.update(layer)
        return merged
