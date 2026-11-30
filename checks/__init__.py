"""Registry of deterministic checks, keyed by the rulebook `check` name."""
from __future__ import annotations

from typing import Callable

from core.models import PageContext

CheckOutcome = tuple[bool, str, str]
Check = Callable[[PageContext, dict], CheckOutcome]

from checks import ado, aeo, geo, sco, seo  # noqa: E402

CHECKS: dict[str, Check] = {**seo.CHECKS, **geo.CHECKS, **aeo.CHECKS, **ado.CHECKS, **sco.CHECKS}
