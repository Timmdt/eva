from pathlib import Path
import sys


# The dashboard and worker are standalone packages inside this checkout.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
