"""Compatibility facade for internal Curator discovery components."""

from __future__ import annotations

from .local_curator_components import discovery as _discovery
from .local_curator_components.facade import install_local_curator_exports


install_local_curator_exports(globals(), _discovery)

del _discovery
del install_local_curator_exports
