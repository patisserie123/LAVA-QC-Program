"""
tests/test_architecture.py
──────────────────────────
Enforces the one-directional dependency matrix across layers.
"""

import ast
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

FORBIDDEN_IMPORTS = {
    "config": {"models", "catalog", "qc_engine", "parser", "ocr_service", "runner", "database", "storage", "reporter", "audit_service", "server"},
    "models": {"config", "catalog", "qc_engine", "parser", "ocr_service", "runner", "database", "storage", "reporter", "audit_service", "server"},
    "catalog": {"server", "audit_service", "runner", "ocr_service", "database", "storage", "qc_engine"},
    "qc_engine": {"server", "audit_service", "runner", "ocr_service", "database", "storage", "parser", "reporter"},
    "parser": {"server", "audit_service", "runner", "ocr_service", "database", "storage", "qc_engine"},
    "ocr_service": {"server", "audit_service", "runner", "database", "storage", "qc_engine", "parser"},
    "runner": {"server", "audit_service", "database", "storage", "qc_engine", "parser"},
    "database": {"server", "audit_service", "runner", "ocr_service", "qc_engine", "parser", "catalog"},
    "reporter.template": {"server", "audit_service", "runner", "ocr_service", "database", "storage", "qc_engine"},
    "audit_service": {"server"},
}


def _extract_internal_imports(file_path: Path) -> set[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    return imported


def test_dependency_boundaries():
    violations: list[str] = []
    for mod_name, forbidden in FORBIDDEN_IMPORTS.items():
        rel_path = mod_name.replace(".", "/") + ".py"
        file_path = ROOT_DIR / rel_path
        if not file_path.exists():
            continue
        actual_imports = _extract_internal_imports(file_path)
        bad = actual_imports & forbidden
        if bad:
            violations.append(f"{rel_path} imports forbidden module(s): {sorted(bad)}")
    assert not violations, "Architecture boundary violations:\n" + "\n".join(violations)
