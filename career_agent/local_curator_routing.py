"""Compatibility facade for internal Curator routing components."""

from __future__ import annotations

from .local_curator_components import routing as _routing
from .local_curator_components.facade import install_local_curator_exports


install_local_curator_exports(globals(), _routing)

del _routing
del install_local_curator_exports
