"""Check that every package of the repository has the same version, and print the version.

The check covers each plugin package in `plugins/`, its Rust crate, the umbrella package in `extensions/`, and the
umbrella extras. Each plugin needs an extra with its own name that pins `ovid-ext-<plugin>==<version>`.
With `--tag`, the tag must also be `v<version>`.
"""

import argparse
import sys
import tomllib
from pathlib import Path
from typing import Any


def check_versions(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--tag', help='the release tag, for example v0.1.0')
    options = parser.parse_args(arguments)

    root: Path = options.root
    umbrella = _read_project(root / 'extensions' / 'pyproject.toml')
    version = umbrella['version']
    problems = [*_find_plugin_problems(root, version), *_find_extra_problems(root, umbrella, version)]
    if options.tag is not None and options.tag != f'v{version}':
        problems.append(f'The tag {options.tag} is not v{version}')
    if problems:
        print('\n'.join(problems), file=sys.stderr)
        return 1

    print(version)
    return 0


def _find_plugin_problems(root: Path, version: str) -> list[str]:
    workspace = tomllib.loads((root / 'Cargo.toml').read_text())['workspace']['package']['version']
    problems = [] if workspace == version else [f'The Cargo workspace has version {workspace}, not {version}']
    for folder in _find_plugin_folders(root):
        project = _read_project(folder / 'pyproject.toml')
        if project['name'] != f'ovid-ext-{folder.name}':
            problems.append(f'The package in plugins/{folder.name} is {project["name"]}, not ovid-ext-{folder.name}')
        if project['version'] != version:
            problems.append(f'{project["name"]} has version {project["version"]}, not {version}')
        crate = _read_crate_version(folder / 'Cargo.toml')
        if crate not in {None, version}:
            problems.append(f'The crate in plugins/{folder.name} has version {crate}, not {version}')

    return problems


def _find_extra_problems(root: Path, umbrella: dict[str, Any], version: str) -> list[str]:
    extras: dict[str, list[str]] = umbrella.get('optional-dependencies', {})
    plugins = {folder.name for folder in _find_plugin_folders(root)}
    problems = [f'ovid-extensions has no extra for the plugin {name}' for name in sorted(plugins - set(extras))]
    problems.extend(f'ovid-extensions has the extra {name} without a plugin' for name in sorted(set(extras) - plugins))
    for name in sorted(plugins & set(extras)):
        expected = [f'ovid-ext-{name}=={version}']
        if extras[name] != expected:
            problems.append(f'The extra {name} of ovid-extensions is {extras[name]}, not {expected}')

    return problems


def _find_plugin_folders(root: Path) -> list[Path]:
    return sorted(path.parent for path in (root / 'plugins').glob('*/pyproject.toml'))


def _read_project(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text())['project']


def _read_crate_version(path: Path) -> str | None:
    """Return the explicit version of a plugin crate, or `None` for no crate or the Cargo workspace version."""
    if not path.exists():
        return None

    version = tomllib.loads(path.read_text())['package']['version']
    return None if version == {'workspace': True} else version


if __name__ == '__main__':
    sys.exit(check_versions(sys.argv[1:]))
