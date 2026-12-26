"""Where a host such as Vercel starts: the real server, or the look-only preview while there is no database."""

import os
from importlib import import_module

from app.catalogue import archive

# Assigned here, in the open: the host reads this file for the name before it runs it.
app = import_module("app.main" if os.environ.get("DATABASE_URL") else "app.local.hosted").app
archive.serve()  # look for newer listings while running
