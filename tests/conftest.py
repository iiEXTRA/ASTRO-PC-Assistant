import os
import tempfile

# Keep tests away from the real %APPDATA%\ASTRO AI data.
os.environ["ASTRO_DATA_DIR"] = tempfile.mkdtemp(prefix="astro-test-")
