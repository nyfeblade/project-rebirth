import sys
from pathlib import Path

from .continuum_watch import observe

if __name__ == "__main__":
    observe(Path(sys.argv[1]).resolve(), raw=True)
