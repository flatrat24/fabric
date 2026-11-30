# Contributing & Development Guide

Contributions to Fabric Island (`GPL-3.0-or-later`) are welcome.

## Development Environment

Enter the Nix development shell (which configures `GI_TYPELIB_PATH`, `LD_LIBRARY_PATH`, GTK3, `gtk-layer-shell`, and all Python dependencies):

```bash
cd ~/projects/fabric
nix develop
```

## Running Tests & Checks

Run the complete test suite:

```bash
nix develop -c python3 -m unittest discover -s src/tests -t . -v
```

Validate the Nix flake package, module evaluations, and sandboxed check build:

```bash
nix flake check
```

To test changes against a downstream flake configuration (e.g. NixOS or Home Manager) before pushing:

```bash
nix build .#myFabric --override-input fabric path:/path/to/fabric --no-link
```

## Code & UI Guidelines

- Keep UI classes modular on top of [`WidgetModule`](../src/ui/module_base.py) and [`IslandModuleWindow`](../src/ui/shell.py); reuse shared card builders, `SmoothAxisClip`, and stylesheet tokens from [`src/style.css.in`](../src/style.css.in).
- Ensure any newly referenced `@token@` variables in `src/style.css.in` are supplied by `mkRenderedCss` in [`nix/fabric.nix`](../nix/fabric.nix).
- Clean any local `__pycache__` artifacts before staging (`find src -name "__pycache__" -exec rm -rf {} +`) so pure Nix flake builds stay clean.
- Preserve existing keyboard navigation, `set_accessible_name` labels, and animation interaction guards (`is_animating` / `is_hovered`).

## Versioning & Releases

Fabric Island follows **Semantic Versioning** (`MAJOR.MINOR.PATCH`) starting at **`1.0.0`**:
- Keep [`src/__init__.py`](../src/__init__.py) (`__version__`), [`pyproject.toml`](../pyproject.toml), and [`nix/fabric.nix`](../nix/fabric.nix) synchronized on every release tag (`vX.Y.Z`).
- Add an entry to [`CHANGELOG.md`](../CHANGELOG.md) and update the version in the `README.md` title in the same commit.
- Bug fixes bump `PATCH`, backwards-compatible features bump `MINOR`, and breaking config or CLI changes bump `MAJOR`.
- Tag each release with an annotated tag: `git tag -a vX.Y.Z -m "Fabric Island X.Y.Z"`.

## License

All contributions are licensed under the **GNU General Public License v3.0 or later** ([`LICENSE`](../LICENSE)).
