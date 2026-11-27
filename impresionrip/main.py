#!/usr/bin/env python3
"""ImpresionRip - Fabric Printing Image Processor

A Python application for processing images for DTF/UV-DTF fabric printing.
Features: Color transparency, halftone screening, white ink underbase,
ICC color management, ink limiting, nesting, and more.
"""

import sys
import os

def main():
    """Main entry point."""
    try:
        from impresionrip.ui.main_window import main as run_app
        run_app()
    except ImportError as e:
        print(f"Error importing modules: {e}")
        print("Please install dependencies: pip install -r requirements.txt")
        sys.exit(1)
    except Exception as e:
        print(f"Application error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()