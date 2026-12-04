"""Auto-discovered CLI command modules.

Drop a module into this package that defines:

- ``COMMANDS``: a tuple of argparse subcommand names it owns;
- ``register(subparsers)``: add those subparsers and their arguments;
- ``run(args, parser)``: execute and return a JSON-serialisable result.

``observatory.cli`` discovers these modules automatically, so adding a command
means adding a file, not editing a shared dispatch chain. Keep every command
read-only or explicitly gated; this package must never activate a source.
"""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path
from types import ModuleType


def iter_command_modules() -> list[ModuleType]:
    """Import and return every command module in this package, name-sorted."""
    package_dir = Path(__file__).resolve().parent
    modules: list[ModuleType] = []
    for info in sorted(pkgutil.iter_modules([str(package_dir)]), key=lambda item: item.name):
        if info.name == "__init__" or info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        if all(hasattr(module, attr) for attr in ("COMMANDS", "register", "run")):
            modules.append(module)
    return modules


def command_map() -> dict[str, ModuleType]:
    """Map each declared command name to the module that owns it."""
    mapping: dict[str, ModuleType] = {}
    for module in iter_command_modules():
        for name in module.COMMANDS:
            if name in mapping:
                raise RuntimeError(f"duplicate command registration: {name}")
            mapping[name] = module
    return mapping
