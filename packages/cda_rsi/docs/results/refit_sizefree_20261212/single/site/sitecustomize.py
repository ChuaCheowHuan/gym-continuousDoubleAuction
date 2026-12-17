import os

if os.environ.get("CDA_SIZETELL") == "random":
    import sizetell_patch  # noqa: F401
