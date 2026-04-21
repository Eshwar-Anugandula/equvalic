# Integration tests require importlib import mode to avoid
# shared/ namespace conflicts between workspace root and backend engine.
# Run with: pytest --import-mode=importlib
# Or set in pyproject.toml: [tool.pytest.ini_options] import_mode = "importlib"
