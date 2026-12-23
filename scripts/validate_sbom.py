"""Check the minimum CycloneDX inventory required by both container workflows."""

import argparse
import json
from pathlib import Path


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def validate(document):
    if not isinstance(document, dict) or document.get("bomFormat") != "CycloneDX":
        raise ValueError("Expected a CycloneDX object")
    if not nonblank(document.get("specVersion")):
        raise ValueError("Missing or invalid specVersion")
    components = document.get("components")
    if not isinstance(components, list) or not components:
        raise ValueError("Expected a non-empty components list")
    for index, component in enumerate(components):
        if not isinstance(component, dict) or not nonblank(component.get("name")):
            raise ValueError(f"Invalid component or missing name at components[{index}]")
    return len(components)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        count = validate(json.loads(args.path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"SBOM validation failed: {exc}\n")
    print(f"CycloneDX inventory checks passed for {count} components")


if __name__ == "__main__":
    main()
