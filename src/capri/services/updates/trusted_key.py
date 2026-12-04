"""Public key used to verify signed update feeds.

This is a *public* key (safe to commit). Its private counterpart lives only in
the ``CAPRI_UPDATE_SIGNING_KEY`` GitHub Actions secret. Generate the pair with
``python scripts/update_signing.py generate`` (see docs/RELEASING.md).

While this is empty, CAPRI disables automatic updates instead of installing
unverified packages, and the release workflow refuses to publish.
"""

UPDATE_PUBLIC_KEY = ""
