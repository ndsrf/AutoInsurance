"""Registra en el lock la huella de las versiones nuevas. Se niega si falta subir alguna."""

import json
import sys

from . import LOCK, read_lock, unversioned_changes, updated_lock

lock = read_lock()
if problems := unversioned_changes(lock):
    sys.exit("\n".join(problems))
LOCK.write_text(json.dumps(updated_lock(lock), indent=2) + "\n")
