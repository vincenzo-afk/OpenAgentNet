"""InterAgent Protocol MCP server."""

import os

__version__ = "0.2.0"

# Settings made before the project was renamed keep working.
for _name in [n for n in os.environ if n.startswith("OAN_")]:
    os.environ.setdefault("IAP_" + _name[4:], os.environ[_name])
