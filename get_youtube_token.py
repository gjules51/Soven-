#!/usr/bin/env python3
"""Sign a YouTube channel in on this Mac; the refresh token goes to the macOS Keychain.

Kept for old instructions; it's the same as:
    python -m soven.local connect youtube --channel CHANNEL --access publishing|stats
"""

import sys

from soven.local.__main__ import main

if __name__ == "__main__":
    args = sys.argv[1:] or ["--channel", "lost-sheep"]
    sys.exit(main(["connect", "youtube", *args]))
