"""Legacy S-Class Semantics facade (F-13 disposition: DOCUMENTED KEEP).

Retained strictly so protected `tests/guards/test_import_direction_guard.py` (Block 1
allowlist entry `'sclass.semantics'`) remains backward-compatible. Production and test
callers should import canonical semantics types from `sclass_semantics_v6_0_1` directly.
"""
from __future__ import annotations

import sclass  # noqa: F401
from sclass_semantics_v6_0_1 import *  # noqa: F401,F403
