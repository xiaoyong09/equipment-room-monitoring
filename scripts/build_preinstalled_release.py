from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.distribution import build_preinstalled_release_bundle


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create a preinstalled offline release bundle with bundled runtime.")
    parser.add_argument("--project-root", default=str(PROJECT_ROOT))
    parser.add_argument("--output-root", default=str(PROJECT_ROOT / "deploy" / "output"))
    parser.add_argument("--config-path", default="")
    parser.add_argument("--frontend-dist", default="")
    parser.add_argument("--python-runtime-root", default="")
    parser.add_argument("--wheelhouse-root", default="")
    parser.add_argument("--python-exe", default=sys.executable)
    parser.add_argument("--include-onnx-requirements", action="store_true")
    parser.add_argument("--skip-dependency-install", action="store_true")
    parser.add_argument("--skip-archive", action="store_true")
    return parser


def _download_wheelhouse(project_root: Path, python_exe: str, wheelhouse_root: Path, include_onnx_requirements: bool) -> None:
    wheelhouse_root.mkdir(parents=True, exist_ok=True)
    download_temp_root = wheelhouse_root.parent / ".pip-temp"
    download_temp_root.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TMP"] = str(download_temp_root)
    env["TEMP"] = str(download_temp_root)
    env["PIP_NO_CACHE_DIR"] = "1"

    try:
        subprocess.run(
            [
                python_exe,
                "-m",
                "pip",
                "download",
                "--no-cache-dir",
                "-r",
                str(project_root / "requirements.txt"),
                "-d",
                str(wheelhouse_root),
            ],
            cwd=str(project_root),
            check=True,
            env=env,
        )
        requirements_onnx = project_root / "requirements-onnx.txt"
        if include_onnx_requirements and requirements_onnx.exists():
            subprocess.run(
                [
                    python_exe,
                    "-m",
                    "pip",
                    "download",
                    "--no-cache-dir",
                    "-r",
                    str(requirements_onnx),
                    "-d",
                    str(wheelhouse_root),
                ],
                cwd=str(project_root),
                check=True,
                env=env,
            )
    finally:
        shutil.rmtree(download_temp_root, ignore_errors=True)


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    project_root = Path(args.project_root).resolve()
    output_root = Path(args.output_root).resolve()
    temporary_wheelhouse = None
    wheelhouse_root = Path(args.wheelhouse_root).resolve() if args.wheelhouse_root else None

    try:
        if args.skip_dependency_install and not args.python_runtime_root:
            parser.error("--skip-dependency-install requires --python-runtime-root")

        if not args.skip_dependency_install and wheelhouse_root is None:
            temporary_wheelhouse = output_root / "_wheelhouse-staging"
            if temporary_wheelhouse.exists():
                shutil.rmtree(temporary_wheelhouse)
            _download_wheelhouse(
                project_root=project_root,
                python_exe=args.python_exe,
                wheelhouse_root=temporary_wheelhouse,
                include_onnx_requirements=args.include_onnx_requirements,
            )
            wheelhouse_root = temporary_wheelhouse

        result = build_preinstalled_release_bundle(
            project_root=project_root,
            output_root=output_root,
            config_path=args.config_path or None,
            frontend_dist=args.frontend_dist or None,
            python_runtime_root=args.python_runtime_root or None,
            wheelhouse_root=wheelhouse_root,
            skip_dependency_install=args.skip_dependency_install,
        )

        archive_path = ""
        if not args.skip_archive:
            bundle_root = Path(result["bundle_root"])
            archive_path = shutil.make_archive(str(bundle_root), "zip", root_dir=str(bundle_root.parent), base_dir=bundle_root.name)

        print(
            json.dumps(
                {
                    **result,
                    "archive_path": archive_path,
                },
                ensure_ascii=True,
                indent=2,
            )
        )
        return 0
    finally:
        if temporary_wheelhouse and temporary_wheelhouse.exists():
            shutil.rmtree(temporary_wheelhouse, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
