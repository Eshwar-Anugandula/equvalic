#!/usr/bin/env python3
"""
COBOL to Java Conversion Engine V2.2
Main entry point for code generation

Usage:
    python main.py --artifacts-dir <path> --output-dir <path>
"""

import argparse
import logging
import sys
from pathlib import Path

from core.artifacts_preparer import extract_artifacts_from_zip, normalize_artifacts_root
from core.runner import run_conversion


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(
        description='COBOL to Java Conversion Engine V2.2'
    )
    parser.add_argument(
        '--artifacts-dir',
        help='Directory containing analysis artifacts'
    )
    parser.add_argument(
        '--artifacts-zip',
        help='Zip archive of the analysis artifacts'
    )
    parser.add_argument(
        '--output-dir',
        required=True,
        help='Output directory for generated Java project'
    )
    parser.add_argument(
        '--config',
        help='Path to generation config file (optional)'
    )
    parser.add_argument(
        '--dry-run-scaffold',
        action='store_true',
        help='Only write java_scaffold_preview.json (planned FQNs + collisions); no Java sources',
    )

    args = parser.parse_args()
    
    # Validate paths
    if args.artifacts_zip:
        zip_path = Path(args.artifacts_zip)
        if not zip_path.exists():
            print(f"❌ Error: Zip archive not found: {zip_path}")
            sys.exit(1)
        try:
            artifacts_dir = extract_artifacts_from_zip(zip_path)
        except ValueError as exc:
            print(f"❌ Error: {exc}")
            sys.exit(1)
    elif args.artifacts_dir:
        artifacts_dir = Path(args.artifacts_dir)
        if not artifacts_dir.exists():
            print(f"❌ Error: Artifacts directory not found: {artifacts_dir}")
            sys.exit(1)
        artifacts_dir = normalize_artifacts_root(artifacts_dir)
    else:
        parser.error("Provide either --artifacts-dir or --artifacts-zip")
    
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        summary = run_conversion(
            artifacts_dir=str(artifacts_dir),
            output_dir=str(output_dir),
            config_path=args.config,
            dry_run_scaffold=args.dry_run_scaffold,
        )
        logger = logging.getLogger(__name__)
        logger.info("Conversion produced %d files", summary['files_written'])

        if args.dry_run_scaffold:
            print("\n✅ Scaffold dry-run complete (java_scaffold_preview.json).")
        else:
            print("\n✅ Success! Java project generated.")
        print(f"📁 Output: {output_dir}")
        
    except Exception as e:
        print(f"\n❌ Error during generation: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
