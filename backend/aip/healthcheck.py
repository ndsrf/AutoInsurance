"""Comprobación para Docker: `python -m aip.healthcheck <puerto>`."""

import sys
import urllib.request

urllib.request.urlopen(f"http://localhost:{int(sys.argv[1])}/health", timeout=4)
