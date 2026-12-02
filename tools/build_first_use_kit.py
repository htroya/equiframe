"""Build an immutable first-use kit from current source and the exact built wheel.

No dependencies are resolved and no wheel is rebuilt here. Dependency versions
and hashes come only from uv.lock. This folder can be zipped and delivered
privately; it contains no virtualenv, user data or acceptance claim.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
import shutil
import stat
import sys

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path
from typing import Any

from packaging.markers import Marker, default_environment

ROOT = Path(__file__).resolve().parents[1]
ROOTS = ("pandas", "duckdb", "pyarrow", "pydantic", "typer", "tzdata", "pytest")
DOCUMENTS = (
    "README.md",
    "INTERPRETATION.md",
    "OBSERVATION.md",
    "requirements.lock",
    "verify_kit.py",
)
RECIPES = (
    "refactor_comparison.py",
    "migrate_duckdb_recipe.py",
    "assertion_ci.py",
    "test_assertion_recipe.py",
)
EXACT_RESOURCE_FILES = frozenset(
    {
        (
            "schemas/grouped-comparison-options-1.0.schema.json",
            "equiframe/schemas/grouped-comparison-options-1.0.schema.json",
        ),
        (
            "schemas/grouped-comparison-result-1.0.schema.json",
            "equiframe/schemas/grouped-comparison-result-1.0.schema.json",
        ),
        (
            "schemas/grouped-difference-1.0.schema.json",
            "equiframe/schemas/grouped-difference-1.0.schema.json",
        ),
        ("examples/grouped_compare.py", "equiframe/examples/grouped_compare.py"),
        (
            "examples/eda_generic.py",
            "equiframe/examples/integrations/eda_generic.py",
        ),
        (
            "examples/integrations/accept_in_ci.py",
            "equiframe/examples/integrations/accept_in_ci.py",
        ),
        (
            "examples/integrations/outcome_gates.py",
            "equiframe/examples/integrations/outcome_gates.py",
        ),
        (
            "examples/integrations/verify_accept.py",
            "equiframe/examples/integrations/verify_accept.py",
        ),
        (
            "examples/integrations/sqlite_snapshot.py",
            "equiframe/examples/integrations/sqlite_snapshot.py",
        ),
        (
            "examples/integrations/sqlite_snapshot_demo.py",
            "equiframe/examples/integrations/sqlite_snapshot_demo.py",
        ),
        (
            "examples/integrations/universal_first_use.py",
            "equiframe/examples/integrations/universal_first_use.py",
        ),
        (
            "examples/journeys/README.md",
            "equiframe/examples/journeys/README.md",
        ),
        (
            "examples/journeys/__init__.py",
            "equiframe/examples/journeys/__init__.py",
        ),
        (
            "examples/journeys/a_pandas_refactor.py",
            "equiframe/examples/journeys/a_pandas_refactor.py",
        ),
        (
            "examples/journeys/b_native_migration.py",
            "equiframe/examples/journeys/b_native_migration.py",
        ),
        (
            "examples/journeys/c_retail_etl.py",
            "equiframe/examples/journeys/c_retail_etl.py",
        ),
        (
            "examples/journeys/common.py",
            "equiframe/examples/journeys/common.py",
        ),
        (
            "examples/journeys/d_financial_reconciliation.py",
            "equiframe/examples/journeys/d_financial_reconciliation.py",
        ),
        (
            "examples/journeys/e_telemetry.py",
            "equiframe/examples/journeys/e_telemetry.py",
        ),
        (
            "examples/journeys/f_data_science_preparation.py",
            "equiframe/examples/journeys/f_data_science_preparation.py",
        ),
        (
            "examples/journeys/g_external_snapshots.py",
            "equiframe/examples/journeys/g_external_snapshots.py",
        ),
        (
            "examples/journeys/h_portable_ci.py",
            "equiframe/examples/journeys/h_portable_ci.py",
        ),
        (
            "examples/journeys/requirements.lock",
            "equiframe/examples/journeys/requirements.lock",
        ),
        (
            "examples/journeys/verify_journeys.py",
            "equiframe/examples/journeys/verify_journeys.py",
        ),
        (
            "examples/load_convert_compare.py",
            "equiframe/examples/load_convert_compare.py",
        ),
        (
            "schemas/r-execution-binding-1.0.schema.json",
            "equiframe/schemas/r-execution-binding-1.0.schema.json",
        ),
        (
            "schemas/r-review-binding-1.0.schema.json",
            "equiframe/schemas/r-review-binding-1.0.schema.json",
        ),
        (
            "schemas/r-review-options-1.0.schema.json",
            "equiframe/schemas/r-review-options-1.0.schema.json",
        ),
        (
            "schemas/r-review-result-1.0.schema.json",
            "equiframe/schemas/r-review-result-1.0.schema.json",
        ),
        (
            "schemas/reviewed-decision-1.0.schema.json",
            "equiframe/schemas/reviewed-decision-1.0.schema.json",
        ),
    }
)


def file_record(path: Path) -> dict[str, Any]:
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("source must contain only regular files: " + str(path))
    data = path.read_bytes()
    return {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}


def canonical_hash(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def locked_requirements(lock: Path, *, python_minor: str = "3.12") -> str:
    """Export a single Python minor's platform-union recipe dependency closure.

    Python branches are evaluated explicitly. Platform-ambiguous versions still
    fail rather than selecting a convenient resolution or discarding a branch.
    The result pins hashes from the lock; no network resolution occurs here.
    """
    if python_minor not in {"3.10", "3.11", "3.12", "3.13"}:
        raise ValueError("unsupported first-use Python minor")
    environments: list[dict[str, str]] = [
        dict(
            {key: str(value) for key, value in default_environment().items()},
            python_version=python_minor,
            python_full_version=python_minor + ".0",
            os_name=os_name,
            sys_platform=platform,
            platform_system=system,
            platform_machine=machine,
        )
        for os_name, platform, system, machine in (
            ("posix", "linux", "Linux", "x86_64"),
            ("posix", "linux", "Linux", "aarch64"),
            ("nt", "win32", "Windows", "AMD64"),
            ("posix", "darwin", "Darwin", "x86_64"),
            ("posix", "darwin", "Darwin", "arm64"),
        )
    ]

    def active(markers: list[str]) -> bool:
        return not markers or any(
            Marker(marker).evaluate(environment)
            for marker in markers
            for environment in environments
        )

    document = tomllib.loads(lock.read_text("utf-8"))
    packages: dict[str, Any] = {}
    for package in document["package"]:
        if not active(package.get("resolution-markers", [])):
            continue
        name = package["name"]
        if name in packages:
            raise ValueError("multiple locked resolutions need explicit first-use support")
        packages[name] = package
    selected = set()
    pending = list(ROOTS)
    while pending:
        name = pending.pop()
        if name in selected:
            continue
        if name not in packages:
            raise ValueError("missing locked recipe dependency: " + name)
        selected.add(name)
        for dependency in packages[name].get("dependencies", []):
            if not active([dependency["marker"]] if "marker" in dependency else []):
                continue
            target = packages.get(dependency["name"])
            if target is None or (
                "version" in dependency and dependency["version"] != target["version"]
            ):
                raise ValueError("locked dependency branch does not match the selected Python")
            pending.append(dependency["name"])
    lines = [
        "# Generated by tools/build_first_use_kit.py from uv.lock; do not edit by hand.",
        f"# Python {python_minor}; cross-platform union closure; install with --require-hashes.",
        "# Roots: " + ", ".join(ROOTS),
        "# Regenerate intentionally with --write-requirements; never resolves new versions.",
        "",
    ]
    for name in sorted(selected):
        package = packages[name]
        if set(package.get("source", {})) != {"registry"}:
            raise ValueError("first-use dependencies must be registry artifacts")
        artifacts = list(package.get("wheels", []))
        if "sdist" in package:
            artifacts.append(package["sdist"])
        hashes = sorted({artifact["hash"] for artifact in artifacts})
        if not hashes or any(re.fullmatch(r"sha256:[0-9a-f]{64}", h) is None for h in hashes):
            raise ValueError("dependency has no valid locked SHA-256 artifacts")
        lines.append(name + "==" + package["version"] + " \\")
        lines.extend(
            "    --hash=" + digest + (" \\" if index < len(hashes) - 1 else "")
            for index, digest in enumerate(hashes)
        )
    return "\n".join(lines) + "\n"


def regular_resource_ancestors(path: Path, package: Path) -> None:
    for parent in path.parents:
        if parent == package:
            break
        if parent.is_symlink():
            raise ValueError("packaged resource ancestors cannot contain symlinks")


def verify_wheel_source(wheel: Path, package: Path, version: str) -> dict[str, dict[str, Any]]:
    """Reject stale runtime payloads even when their version string still matches."""
    runtime = package / "src" / "equiframe"
    source = {}
    for path in sorted(runtime.rglob("*")):
        relative = path.relative_to(package / "src").as_posix()
        if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
            continue
        if path.is_symlink():
            raise ValueError("runtime source cannot contain symlinks")
        if path.is_file():
            source[relative] = file_record(path)
    config = tomllib.loads((package / "pyproject.toml").read_text("utf-8"))
    mapping = (
        config.get("tool", {})
        .get("hatch", {})
        .get("build", {})
        .get("targets", {})
        .get("wheel", {})
        .get("force-include", {})
    )
    for original, destination in mapping.items():
        if (original, destination) in {
            ("docs", "equiframe/docs"),
            ("tools/cyclonedx", "equiframe/_vendor/cyclonedx"),
        }:
            directory = package / original
            regular_resource_ancestors(directory, package)
            if directory.is_symlink() or not directory.is_dir():
                raise ValueError("packaged handbook source is absent or linked")
            paths = sorted(directory.rglob("*"))
            if any(path.is_symlink() for path in paths):
                raise ValueError("packaged handbook cannot contain symlinks")
            included = [
                (path, destination + "/" + path.relative_to(directory).as_posix())
                for path in paths
                if path.is_file()
            ]
            if not included:
                raise ValueError("packaged handbook is empty")
        elif (original, destination) in EXACT_RESOURCE_FILES:
            included = [(package / original, destination)]
        else:
            raise ValueError("unsupported wheel force-include mapping")
        for path, key in included:
            if path.is_symlink():
                raise ValueError("packaged handbook/examples cannot contain symlinks")
            regular_resource_ancestors(path, package)
            if key in source:
                raise ValueError("packaged handbook/examples shadow runtime payload")
            source[key] = file_record(path)
    if not source:
        raise ValueError("runtime source payload is empty")
    file_record(wheel)
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("wheel contains duplicate entries")
        payload = {
            name for name in names if name.startswith("equiframe/") and not name.endswith("/")
        }
        if payload != set(source):
            raise ValueError("wheel runtime inventory differs from current source; rebuild first")
        for name, record in source.items():
            data = archive.read(name)
            if (
                len(data) != record["size_bytes"]
                or hashlib.sha256(data).hexdigest() != record["sha256"]
            ):
                raise ValueError("wheel runtime bytes differ from current source; rebuild first")
        metadata_paths = [name for name in names if name.endswith(".dist-info/METADATA")]
        if len(metadata_paths) != 1:
            raise ValueError("wheel must identify exactly one distribution")
        metadata = BytesParser().parsebytes(archive.read(metadata_paths[0]))
        if metadata["Name"] != "equiframe" or metadata["Version"] != version:
            raise ValueError("built wheel metadata does not match this candidate")
    return source


def requirement_name(python_minor: str) -> str:
    return (
        "requirements.lock"
        if python_minor == "3.12"
        else ("requirements-py" + python_minor.replace(".", "") + ".lock")
    )


def build_kit(output: Path, *, package: Path = ROOT, python_minor: str = "3.12") -> dict[str, Any]:
    package = package.resolve()
    requirements = locked_requirements(package / "uv.lock", python_minor=python_minor)
    expected = package / "examples" / "first_use" / requirement_name(python_minor)
    if expected.read_text("utf-8") != requirements:
        raise ValueError("requirements.lock is stale; regenerate from the unchanged uv.lock")
    version = runpy.run_path(str(Path(__file__).with_name("release_version.py")))[
        "project_version"
    ](package)
    wheels = tuple((package / "dist").glob(f"equiframe-{version}-*.whl"))
    if len(wheels) != 1:
        raise ValueError("build exactly one candidate wheel in dist/ first")
    wheel = wheels[0]
    runtime = verify_wheel_source(wheel, package, version)
    payload = {name: package / "examples" / "first_use" / name for name in DOCUMENTS}
    payload["requirements.lock"] = expected
    payload.update({name: package / "examples" / name for name in RECIPES})
    # Validate every source before creating output. Existing paths are never overwritten.
    sources = {path.relative_to(package).as_posix(): file_record(path) for path in payload.values()}
    sources["uv.lock"] = file_record(package / "uv.lock")
    sources["pyproject.toml"] = file_record(package / "pyproject.toml")
    output.mkdir(parents=True, exist_ok=False)
    for name, path in payload.items():
        shutil.copyfile(path, output / name)
    (output / "wheels").mkdir()
    wheel_name = "wheels/" + wheel.name
    shutil.copyfile(wheel, output / wheel_name)
    manifest = {
        "schema": "equiframe-first-use-kit-1",
        "package": {
            "name": "equiframe",
            "version": version,
            "python": f">={python_minor},<3.{int(python_minor.split('.')[1]) + 1}",
        },
        "wheel": wheel_name,
        "dependency_roots": list(ROOTS),
        "source_payload": {"files": sources, "sha256": canonical_hash(sources)},
        "runtime_payload": {"files": runtime, "sha256": canonical_hash(runtime)},
        "files": {name: file_record(output / name) for name in sorted([*payload, wheel_name])},
        "scope": "Byte integrity and synthetic recipes; no human acceptance or public release",
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", "utf-8"
    )
    runpy.run_path(str(package / "examples" / "first_use" / "verify_kit.py"))["verify_kit"](output)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="fresh kit directory; never overwritten")
    parser.add_argument(
        "--write-requirements", action="store_true", help="export existing lock only"
    )
    parser.add_argument("--python-minor", choices=("3.10", "3.11", "3.12", "3.13"), default="3.12")
    args = parser.parse_args()
    if args.write_requirements:
        for minor in ("3.10", "3.11", "3.12", "3.13"):
            (ROOT / "examples" / "first_use" / requirement_name(minor)).write_text(
                locked_requirements(ROOT / "uv.lock", python_minor=minor), "utf-8"
            )
        (ROOT / "examples" / "journeys" / "requirements.lock").write_text(
            locked_requirements(ROOT / "uv.lock"), "utf-8"
        )
    if args.output is not None:
        manifest = build_kit(args.output, python_minor=args.python_minor)
        print("First-use kit built: " + str(args.output.resolve()))
        print("Exact wheel SHA-256: " + manifest["files"][manifest["wheel"]]["sha256"])
    elif not args.write_requirements:
        parser.error("provide --output or --write-requirements")


if __name__ == "__main__":
    main()
