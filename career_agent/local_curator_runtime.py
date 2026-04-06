"""Compatibility facade for internal Curator runtime components."""

from __future__ import annotations

from .local_curator_components import runtime as _runtime
from .local_curator_components.facade import install_local_curator_exports


install_local_curator_exports(globals(), _runtime)

del _runtime
del install_local_curator_exports
