"""Compatibility facade for internal Curator trace components."""

from __future__ import annotations

from .local_curator_components import traces as _traces
from .local_curator_components.facade import install_local_curator_exports


install_local_curator_exports(globals(), _traces)

del _traces
del install_local_curator_exports
