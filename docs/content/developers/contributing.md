+++
title = "Contributing"
description = "Development shell, tests, Nix checks, style rules, and release process."
weight = 7
+++

Contributions use the GNU General Public License v3.0 or later (`GPL-3.0-or-later`).

> **AI-Generated Codebase:** This entire codebase (source code, Nix modules, tests, and documentation) is AI generated.

## Development Shell

Enter the Nix development shell to set up GTK3, `gtk-layer-shell`, Python 3.12, and `zola`:

```bash
cd ~/projects/fabric
nix develop
```

## Tests and Checks

Run the unit test suite:

```bash
nix develop -c python3 -m unittest discover -s src/tests -v
```

Run the full Nix build and sandboxed checks:

```bash
nix flake check
```

Test against a downstream system flake before pushing:

```bash
nix build .#fabric --override-input fabric path:/path/to/fabric --no-link
```

## Documentation and pydoc

Serve the documentation site locally:

```bash
nix run git+https://codeberg.org/flatrat24/fabric#documentation
```

To regenerate `pydoc` files manually while editing docstrings:

```bash
nix develop -c python3 docs/scripts/gen_pydoc.py
```

Write all documentation and Python docstrings in **Simplified Technical English**:

- Use short active-voice sentences.
- Use present tense and imperative verbs for steps.
- Keep one instruction per sentence.
- Pair concise phrases with code, commands, and diagrams.

## Code Guidelines

- Build new widgets on `WidgetModule` or `EdgeWidgetModule` and `IslandModuleWindow`.
- Reuse `src/ui/elements/` components instead of raw GTK boilerplate.
- Supply any new `@token@` variables in `src/style.css.in` from `mkRenderedCss` in `nix/fabric.nix`.
- Remove `__pycache__` directories before staging if needed (`find src -name "__pycache__" -exec rm -rf {} +`).
- Keep `src/__init__.py`, `pyproject.toml`, and `nix/fabric.nix` versions synchronized on releases.
- Tag releases as `vX.Y.Z` and update `CHANGELOG.md`.
