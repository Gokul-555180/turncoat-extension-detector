"""Isolated browser runs. The only package allowed to run an extension.

`runner.py` starts `wall.py` in a private Linux network that has no way out.
Everything else that takes part in a run lives behind that wall.

Check whether this computer can do it with: python -m backend.sandbox
"""
