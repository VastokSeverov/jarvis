"""Old name, kept so earlier instructions still work. Use google_login.py."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name("google_login.py")), run_name="__main__")
