"""The installed drawing CLI cannot select server/profile or configuration overrides."""

from pathlib import Path

import pytest

from scripts import stable_entry


@pytest.mark.parametrize("arguments", [[], ["serve"], ["--config", "other.json"], ["framework-serve"]])
def test_installed_cli_rejects_non_drawing_entrypoints(tmp_path, arguments):
    with pytest.raises(ValueError, match="supported drawing CLI"):
        stable_entry.run(["--cli", *arguments], script=Path(tmp_path) / "StartMcp.py")
