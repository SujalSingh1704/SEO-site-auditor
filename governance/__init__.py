from governance.postflight import CHECK_NAMES as _POST
from governance.preflight import CHECK_NAMES as _PRE

GOV_CHECKS: set[str] = set(_PRE) | set(_POST)
