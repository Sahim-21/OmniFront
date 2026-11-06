"""Shared test setup.

Existing tests don't need a licence: only test_licence.py turns the check on (licence_required=True).
Skipping it is honoured only when running from source, never in the packaged app.
"""

import os

os.environ.setdefault("OMNI_DEV_SKIP_LICENCE", "1")
