import os
import tempfile

os.environ.setdefault("SIBYL_HOME", tempfile.mkdtemp(prefix="sibyl-test-"))
os.environ.setdefault("SIBYL_OFFLINE", "1")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
