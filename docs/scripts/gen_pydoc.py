#!/usr/bin/env python3
"""Generate integrated Zola API pages and standalone `pydoc` HTML docs from `src/`."""

from __future__ import annotations

import argparse
import html
import importlib
import inspect
import pkgutil
import pydoc
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GROUP_ORDER: tuple[tuple[str, str, str], ...] = (
    ("core", "Core", "CLI, configuration, state machines, and shell completions."),
    ("services", "Services", "System, audio, display, notification, media, and compositor providers."),
    ("elements", "UI Elements", "Reusable GTK3 and Fabric element primitives, containers, sliders, popups, and styles."),
    ("shell", "Shell & Helpers", "Unified 4-edge window host, module base contract, Cairo shell, and shared sections."),
    ("widgets", "Widgets", "Built-in edge and center widget modules."),
)


@dataclass(frozen=True)
class ModuleEntry:
    """Discovered `src` module metadata."""

    name: str
    group: str
    short_name: str
    module: Any


def _classify_module(name: str) -> str:
    if name.startswith("src.services"):
        return "services"
    if name.startswith("src.ui.elements"):
        return "elements"
    if name in (
        "src.ui",
        "src.ui.shell",
        "src.ui.module_base",
        "src.ui.helpers",
        "src.ui.modules",
        "src.ui.transient",
        "src.ui.compact",
        "src.ui.edge",
        "src.ui.window_bar",
    ):
        return "shell"
    if name.startswith("src.ui."):
        return "widgets"
    return "core"


def discover_modules(root: Path) -> list[ModuleEntry]:
    """Import and return all non-test modules under `src`."""
    sys_path_added = False
    root_str = str(root.resolve())
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
        sys_path_added = True

    try:
        src_pkg = importlib.import_module("src")
        names = ["src"]
        for info in pkgutil.walk_packages(src_pkg.__path__, "src."):
            if info.name == "src.tests" or info.name.startswith("src.tests."):
                continue
            names.append(info.name)

        entries: list[ModuleEntry] = []
        for name in sorted(set(names)):
            mod = importlib.import_module(name)
            group = _classify_module(name)
            short = name.replace(".", "-")
            entries.append(ModuleEntry(name=name, group=group, short_name=short, module=mod))
        return entries
    finally:
        if sys_path_added:
            try:
                sys.path.remove(root_str)
            except ValueError:
                pass


class FabricHTMLDoc(pydoc.HTMLDoc):
    """Customized `pydoc.HTMLDoc` that links `src.*` modules cleanly and adds navigation CSS."""

    def __init__(self, known_modules: set[str]):
        super().__init__()
        self._known_modules = known_modules

    def modpkglink(self, modinfo: tuple[str, str, int, int]) -> str:
        name, path, ispackage, shadowed = modinfo
        full_name = f"{path}.{name}" if path else name
        if full_name in self._known_modules:
            return f'<a href="{html.escape(full_name)}.html">{html.escape(name)}</a>'
        return super().modpkglink(modinfo)

    def modulelink(self, obj: Any) -> str:
        name = getattr(obj, "__name__", "")
        if name in self._known_modules:
            return f'<a href="{html.escape(name)}.html">{html.escape(name)}</a>'
        return super().modulelink(obj)

    def classlink(self, obj: Any, modname: str) -> str:
        name = getattr(obj, "__name__", str(obj))
        mod = getattr(obj, "__module__", "")
        if mod in self._known_modules:
            if mod == modname:
                return f'<a href="#{html.escape(mod)}-{html.escape(name)}">{html.escape(name)}</a>'
            return f'<a href="{html.escape(mod)}.html#{html.escape(mod)}-{html.escape(name)}">{html.escape(mod)}.{html.escape(name)}</a>'
        return super().classlink(obj, modname)

    def page(self, title: str, contents: str) -> str:
        base = super().page(title, contents)
        style_and_nav = """
<style>
  :root { color-scheme: dark light; }
  body {
    font-family: ui-sans-serif, system-ui, -apple-system, sans-serif;
    max-width: 1120px;
    margin: 0 auto;
    padding: 1.5rem 1.25rem 3rem;
    background: #14161b;
    color: #e6e9ef;
    line-height: 1.5;
  }
  a { color: #7aa2f7; }
  table { border-radius: 8px; overflow: hidden; }
  .fabric-pydoc-bar {
    display: flex;
    gap: 1rem;
    align-items: center;
    padding: 0.75rem 1rem;
    margin-bottom: 1.25rem;
    border-radius: 8px;
    background: #1e222a;
    border: 1px solid #2e3440;
    font-size: 0.9rem;
  }
  .fabric-pydoc-bar a { text-decoration: none; font-weight: 600; }
  .fabric-pydoc-ai-tag {
    margin-left: auto;
    padding: 0.2rem 0.6rem;
    border-radius: 8px;
    border: 2px solid #bb8ecf;
    color: #bb8ecf;
    font-weight: 700;
    font-size: 0.8rem;
  }
  @media (prefers-color-scheme: light) {
    body { background: #faf4ed; color: #575279; }
    a { color: #408ff4; }
    .fabric-pydoc-bar { background: #fffaf3; border-color: #dfdad9; }
    .fabric-pydoc-ai-tag { border-color: #6352bf; color: #6352bf; }
  }
</style>
<div class="fabric-pydoc-bar">
  <a href="/">&larr; Docs Home</a>
  <a href="/developers/api/">API Index</a>
  <a href="/pydoc/index.html">pydoc Index</a>
  <span class="fabric-pydoc-ai-tag">100% AI-Generated Codebase</span>
</div>
"""
        return base.replace("<body", "<body", 1).replace("<body>", f"<body>{style_and_nav}", 1)


def _escape_md_inline(text: str) -> str:
    return text.replace("{{", "{ {").replace("}}", "} }").replace("{%", "{ %").replace("%}", "% }")


def _format_sig(obj: Any) -> str:
    try:
        sig = str(inspect.signature(obj))
    except (ValueError, TypeError):
        sig = "(...)"
    sig = re.sub(r"<class '([^']+)'>", r"\1", sig)
    sig = re.sub(r": '([^'\"]+)'", r": \1", sig)
    sig = re.sub(r"-> '([^'\"]+)'", r"-> \1", sig)
    return _escape_md_inline(sig)


def _is_boilerplate_gobject_method(name: str, sig: str) -> bool:
    if name in ("do_get_property", "do_set_property"):
        return True
    if "GObject Property" in sig:
        return True
    return False


def _extract_src_dependencies(mod: Any, known_names: set[str]) -> list[str]:
    deps: set[str] = set()
    for _name, obj in vars(mod).items():
        obj_mod = getattr(obj, "__module__", None)
        if isinstance(obj_mod, str) and obj_mod in known_names and obj_mod != mod.__name__:
            deps.add(obj_mod)
        elif inspect.ismodule(obj):
            mname = getattr(obj, "__name__", "")
            if mname in known_names and mname != mod.__name__:
                deps.add(mname)
    return sorted(deps)


def _safe_doc_lines(obj: Any) -> str:
    raw = pydoc.getdoc(obj) or ""
    return _escape_md_inline(raw.strip())


def _module_url(entry: ModuleEntry) -> str:
    return f"/developers/api/{entry.group}/{entry.short_name}/"


def _render_module_markdown(
    entry: ModuleEntry,
    *,
    weight: int,
    by_name: dict[str, ModuleEntry],
    imports_map: dict[str, list[str]],
    used_by_map: dict[str, list[str]],
) -> str:
    mod = entry.module
    synopsis, rest = pydoc.splitdoc(pydoc.getdoc(mod) or "")
    synopsis = _escape_md_inline(synopsis.strip()) or f"Module `{entry.name}`."
    rest = _escape_md_inline(rest.strip())

    lines: list[str] = [
        "+++",
        f'title = "{entry.name}"',
        f'description = "{synopsis.replace(chr(34), chr(39))}"',
        f"weight = {weight}",
        "+++",
        "",
        synopsis,
        "",
    ]
    if rest:
        lines.extend([rest, ""])

    lines.extend(
        [
            f'- **Source file**: `{"/".join(entry.name.split(".")) + ("/__init__.py" if hasattr(mod, "__path__") else ".py")}`',
            f'- **Full pydoc page**: [Open `{entry.name}` in pydoc](/pydoc/{entry.name}.html)',
            "",
        ]
    )

    deps = imports_map.get(entry.name, [])
    rev_deps = used_by_map.get(entry.name, [])
    if deps or rev_deps:
        lines.append("## Module Links")
        lines.append("")
        if deps:
            dep_links = ", ".join(f"[`{d}`]({_module_url(by_name[d])})" for d in deps if d in by_name)
            lines.append(f"- **Uses**: {dep_links}")
        if rev_deps:
            rev_links = ", ".join(f"[`{r}`]({_module_url(by_name[r])})" for r in rev_deps if r in by_name)
            lines.append(f"- **Used by**: {rev_links}")
        lines.append("")

    classes = [
        (cname, cls_obj)
        for cname, cls_obj in inspect.getmembers(mod, inspect.isclass)
        if getattr(cls_obj, "__module__", "") == entry.name and not cname.startswith("_")
    ]
    if classes:
        lines.append("## Classes")
        lines.append("")
        for cname, cls_obj in classes:
            bases = [
                b for b in cls_obj.__bases__ if b is not object
            ]
            base_str = ""
            if bases:
                base_parts = []
                for b in bases:
                    bmod = getattr(b, "__module__", "")
                    bname = getattr(b, "__name__", str(b))
                    if bmod in by_name:
                        base_parts.append(f"[`{bname}`]({_module_url(by_name[bmod])})")
                    else:
                        base_parts.append(f"`{bname}`")
                base_str = f" ({', '.join(base_parts)})"
            lines.append(f"### `{cname}`{base_str}")
            lines.append("")
            cdoc = _safe_doc_lines(cls_obj)
            if cdoc:
                lines.append(cdoc)
                lines.append("")
            init_sig = _format_sig(cls_obj)
            lines.append("```python")
            lines.append(f"{cname}{init_sig}")
            lines.append("```")
            lines.append("")

            props: list[str] = []
            methods: list[tuple[str, Any, str]] = []
            for mname, mval in cls_obj.__dict__.items():
                if isinstance(mval, property) and not mname.startswith("_"):
                    pdoc = _safe_doc_lines(mval.fget) if mval.fget else ""
                    props.append(f"- `{mname}`" + (f": {pdoc.splitlines()[0]}" if pdoc else ""))
                elif callable(mval) and not mname.startswith("_"):
                    target = mval.__func__ if isinstance(mval, (classmethod, staticmethod)) else mval
                    msig = _format_sig(target)
                    if _is_boilerplate_gobject_method(mname, msig):
                        continue
                    methods.append((mname, target, msig))

            if props:
                lines.append("**Properties**")
                lines.append("")
                lines.extend(props)
                lines.append("")

            if methods:
                lines.append("**Methods**")
                lines.append("")
                for mname, target, msig in methods:
                    mdoc = _safe_doc_lines(target)
                    summary = mdoc.splitlines()[0] if mdoc else ""
                    if summary:
                        lines.append(f"- `{mname}{msig}`: {summary}")
                    else:
                        lines.append(f"- `{mname}{msig}`")
                lines.append("")

    funcs = [
        (fname, fn_obj)
        for fname, fn_obj in inspect.getmembers(mod, inspect.isfunction)
        if getattr(fn_obj, "__module__", "") == entry.name and not fname.startswith("_")
    ]
    if funcs:
        lines.append("## Functions")
        lines.append("")
        for fname, fn_obj in funcs:
            fsig = _format_sig(fn_obj)
            lines.append(f"### `{fname}`")
            lines.append("")
            lines.append("```python")
            lines.append(f"def {fname}{fsig}")
            lines.append("```")
            lines.append("")
            fdoc = _safe_doc_lines(fn_obj)
            if fdoc:
                lines.append(fdoc)
                lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def generate_docs(root: Path, docs_dir: Path) -> None:
    """Generate `static/pydoc/*.html` and `content/developers/api/**` from `src/`."""
    entries = discover_modules(root)
    known_names = {e.name for e in entries}
    by_name = {e.name: e for e in entries}

    imports_map: dict[str, list[str]] = {}
    used_by_map: dict[str, list[str]] = {e.name: [] for e in entries}
    for e in entries:
        deps = _extract_src_dependencies(e.module, known_names)
        imports_map[e.name] = deps
        for d in deps:
            used_by_map[d].append(e.name)
    for k in used_by_map:
        used_by_map[k].sort()

    pydoc_out = docs_dir / "static" / "pydoc"
    if pydoc_out.exists():
        shutil.rmtree(pydoc_out)
    pydoc_out.mkdir(parents=True, exist_ok=True)

    html_doc = FabricHTMLDoc(known_names)
    for e in entries:
        content = html_doc.document(e.module, e.name)
        page = html_doc.page(f"Python: module {e.name}", content)
        (pydoc_out / f"{e.name}.html").write_text(page, encoding="utf-8")

    # Standalone pydoc index page
    index_sections: list[str] = []
    for gkey, gtitle, gdesc in GROUP_ORDER:
        g_entries = [e for e in entries if e.group == gkey]
        rows = []
        for e in g_entries:
            syn = html.escape(pydoc.splitdoc(pydoc.getdoc(e.module) or "")[0].strip())
            rows.append(
                f'<tr><td><a href="{html.escape(e.name)}.html"><code>{html.escape(e.name)}</code></a></td>'
                f"<td>{syn}</td></tr>"
            )
        index_sections.append(
            f"<h2>{html.escape(gtitle)}</h2><p>{html.escape(gdesc)}</p>"
            f'<table cellpadding="6" cellspacing="0" border="0" width="100%">{"".join(rows)}</table>'
        )
    index_page = html_doc.page("Fabric Python Modules (pydoc)", "\n".join(index_sections))
    (pydoc_out / "index.html").write_text(index_page, encoding="utf-8")

    # Zola Markdown API reference under docs/content/developers/api/
    api_root = docs_dir / "content" / "developers" / "api"
    if api_root.exists():
        shutil.rmtree(api_root)
    api_root.mkdir(parents=True, exist_ok=True)

    root_lines = [
        "+++",
        'title = "API Reference (pydoc)"',
        'description = "Auto-generated reference from Python source files using pydoc."',
        "weight = 6",
        'sort_by = "weight"',
        "+++",
        "",
        "This section reflects the current Python source code under `src/`. Each page reads docstrings, class hierarchies, and signatures through `pydoc`.",
        "",
        "> **AI-Generated Codebase:** This entire codebase (source code, Nix modules, tests, and documentation) is AI generated.",
        "",
        "- [Open standalone `pydoc` HTML index](/pydoc/index.html)",
        "",
    ]
    for gkey, gtitle, gdesc in GROUP_ORDER:
        g_entries = [e for e in entries if e.group == gkey]
        root_lines.append(f"## [{gtitle}](/developers/api/{gkey}/)")
        root_lines.append("")
        root_lines.append(gdesc)
        root_lines.append("")
        root_lines.append("| Module | Summary | pydoc |")
        root_lines.append("| --- | --- | --- |")
        for e in g_entries:
            syn = _escape_md_inline(pydoc.splitdoc(pydoc.getdoc(e.module) or "")[0].strip()).replace("|", "\\|")
            root_lines.append(
                f"| [`{e.name}`]({_module_url(e)}) | {syn} | [HTML](/pydoc/{e.name}.html) |"
            )
        root_lines.append("")

        g_dir = api_root / gkey
        g_dir.mkdir(parents=True, exist_ok=True)
        g_weight = [i + 1 for i, item in enumerate(GROUP_ORDER) if item[0] == gkey][0]
        g_index = [
            "+++",
            f'title = "{gtitle}"',
            f'description = "{gdesc}"',
            f"weight = {g_weight}",
            'sort_by = "weight"',
            "+++",
            "",
            gdesc,
            "",
        ]
        for idx, e in enumerate(g_entries, start=1):
            syn = _escape_md_inline(pydoc.splitdoc(pydoc.getdoc(e.module) or "")[0].strip())
            g_index.append(f"- [`{e.name}`]({_module_url(e)}): {syn}")
            mod_md = _render_module_markdown(
                e,
                weight=idx,
                by_name=by_name,
                imports_map=imports_map,
                used_by_map=used_by_map,
            )
            (g_dir / f"{e.short_name}.md").write_text(mod_md, encoding="utf-8")
        (g_dir / "_index.md").write_text("\n".join(g_index) + "\n", encoding="utf-8")

    (api_root / "_index.md").write_text("\n".join(root_lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate pydoc API docs for Fabric")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parents[2]),
        help="Repository root containing src/",
    )
    parser.add_argument(
        "--docs-dir",
        default=str(Path(__file__).resolve().parents[1]),
        help="Documentation Zola root directory",
    )
    args = parser.parse_args(argv)
    generate_docs(Path(args.root), Path(args.docs_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
