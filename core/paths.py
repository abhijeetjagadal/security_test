"""Central filesystem paths for the test suite (relative to the project root)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG_PATH = os.path.join(ROOT, "config.json")
ENDPOINTS_DIR = os.path.join(ROOT, "endpoints")   # new Python-native endpoint store
EXPECTED_DIR = os.path.join(ROOT, "expected")      # golden responses
REPORTS_DIR = os.path.join(ROOT, "reports")
