#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Command-line interface for Computer Help."""

import argparse
import sys

from computer_help.ui_capture import capture


def main():
    """Main entry point for the CLI."""
    parser = argparse.ArgumentParser(
        description="Ultimate UI Capture: UIA + OmniParser + Fallback Methods"
    )
    parser.add_argument(
        "title",
        help="Window title keyword (case-insensitive partial match)"
    )
    parser.add_argument(
        "-o", "--output",
        help="Output JSON file path (default: <title>_ultimate.json)"
    )
    
    args = parser.parse_args()
    
    try:
        capture(args.title, args.output)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
