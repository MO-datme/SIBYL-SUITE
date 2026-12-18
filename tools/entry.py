"""Entry point used by the PyInstaller build."""
from sibyl.core.crash import run_guarded
from sibyl.main import main

raise SystemExit(run_guarded(main))
