"""Keep the user's real workspace out of the test run."""
import os
import tempfile

os.environ["UIFORGE_MCP_DIR"] = tempfile.mkdtemp(prefix="uiforge-tests-")
