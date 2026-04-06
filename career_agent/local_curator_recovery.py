"""Compatibility facade for internal Curator recovery components."""

from __future__ import annotations

from .local_curator_components import recovery as _recovery
from .local_curator_components.facade import install_local_curator_exports


install_local_curator_exports(globals(), _recovery)

del _recovery
del install_local_curator_exports
