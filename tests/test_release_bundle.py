import json
import subprocess
from pathlib import Path

from backend.core.distribution import build_offline_release_bundle
from backend.models.config import SystemConfig


def test_build_offline_release_bundle_creates_install_scaffold(tmp_path):
    project_root = tmp_path / "project"
    (project_root / "config").mkdir(parents=True)
    (project_root / "frontend" / "dist").mkdir(parents=True)
    (project_root / "scripts").mkdir(parents=True)
    (project_root / "docs").mkdir(parents=True)
    (project_root / "assets" / "models").mkdir(parents=True)
    (project_root / "backend").mkdir(parents=True)

    (project_root / "main.py").write_text("print('monitor')", encoding="utf-8")
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "requirements.txt").write_text("fastapi==0.104.1", encoding="utf-8")
    (project_root / "requirements-onnx.txt").write_text("onnxruntime==1.18.0", encoding="utf-8")
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "docs" / "现场验收最短清单.md").write_text("# checklist", encoding="utf-8")
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "scripts" / "start_backend.ps1").write_text("Write-Host start", encoding="utf-8")
    (project_root / "assets" / "models" / "model.pt").write_bytes(b"model")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        enable_voice=False,
        enable_push=True,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="live-secret",
        session_secret="live-session-secret",
        push_webhook="https://live.example.com/webhook",
    )
    (project_root / "config" / "system.json").write_text(config.to_json(), encoding="utf-8")

    output_root = tmp_path / "release-output"
    result = build_offline_release_bundle(project_root=project_root, output_root=output_root)

    bundle_root = Path(result["bundle_root"])
    manifest = json.loads((bundle_root / "manifest.json").read_text(encoding="utf-8"))
    distribution_config = json.loads((bundle_root / "config" / "system.json").read_text(encoding="utf-8"))

    assert result["ready"] is True
    assert (bundle_root / "scripts" / "install_offline_release.ps1").exists()
    assert (bundle_root / "scripts" / "bootstrap_runtime_security.py").exists()
    assert (bundle_root / "wheelhouse").is_dir()
    assert distribution_config["auth_password_hash"] == ""
    assert distribution_config["session_secret"] == "change-this-session-secret-before-delivery"
    assert distribution_config["push_webhook"] == ""
    assert manifest["paths"]["wheelhouse"].endswith("wheelhouse")
    assert manifest["paths"]["frontend_dist"].endswith("frontend/dist")


def test_install_offline_release_surfaces_preflight_failures(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    bundle_root = tmp_path / "bundle"
    scripts_dir = bundle_root / "scripts"
    wheelhouse_dir = bundle_root / "wheelhouse"
    scripts_dir.mkdir(parents=True)
    wheelhouse_dir.mkdir(parents=True)

    (bundle_root / "requirements.txt").write_text("", encoding="utf-8")
    (scripts_dir / "install_offline_release.ps1").write_text(
        (project_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts_dir / "preflight_check.py").write_text(
        "print('{\"ready\": false}')\nraise SystemExit(1)\n",
        encoding="utf-8",
    )

    target_root = tmp_path / "runtime"
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(scripts_dir / "install_offline_release.ps1"),
            "-TargetRoot",
            str(target_root),
        ],
        cwd=str(bundle_root),
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode != 0


def test_install_offline_release_can_bootstrap_before_preflight(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    bundle_root = tmp_path / "bundle"
    scripts_dir = bundle_root / "scripts"
    wheelhouse_dir = bundle_root / "wheelhouse"
    config_dir = bundle_root / "config"
    scripts_dir.mkdir(parents=True)
    wheelhouse_dir.mkdir(parents=True)
    config_dir.mkdir(parents=True)

    (bundle_root / "requirements.txt").write_text("", encoding="utf-8")
    (config_dir / "system.json").write_text(
        json.dumps(
            {
                "auth_enabled": True,
                "auth_username": "admin",
                "auth_password_hash": "",
                "session_secret": "change-this-session-secret-before-delivery",
            }
        ),
        encoding="utf-8",
    )
    (scripts_dir / "install_offline_release.ps1").write_text(
        (project_root / "scripts" / "install_offline_release.ps1").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (scripts_dir / "preflight_check.py").write_text(
        "\n".join(
            [
                "import json",
                "from pathlib import Path",
                "config = json.loads(Path('config/system.json').read_text(encoding='utf-8'))",
                "ready = config.get('auth_password_hash') == 'hash-ok' and config.get('session_secret') == 'secret-ok'",
                "print(json.dumps({'ready': ready}))",
                "raise SystemExit(0 if ready else 1)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (scripts_dir / "bootstrap_runtime_security.py").write_text(
        "\n".join(
            [
                "import json",
                "import sys",
                "from pathlib import Path",
                "",
                "args = sys.argv[1:]",
                "def get_arg(name, default=''):",
                "    try:",
                "        index = args.index(name)",
                "    except ValueError:",
                "        return default",
                "    if index + 1 >= len(args):",
                "        return default",
                "    return args[index + 1]",
                "",
                "config_path = Path(get_arg('--config-path'))",
                "credentials_output = Path(get_arg('--credentials-output'))",
                "username = get_arg('--username', 'admin')",
                "password = get_arg('--password', '')",
                "config = json.loads(config_path.read_text(encoding='utf-8'))",
                "config['auth_username'] = username",
                "config['auth_password_hash'] = 'hash-ok'",
                "config['session_secret'] = 'secret-ok'",
                "config_path.write_text(json.dumps(config), encoding='utf-8')",
                "credentials_output.parent.mkdir(parents=True, exist_ok=True)",
                "credentials_output.write_text(json.dumps({'username': username, 'password': password, 'session_secret': 'secret-ok'}), encoding='utf-8')",
                "print(json.dumps(config))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    target_root = tmp_path / "runtime"
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(scripts_dir / "install_offline_release.ps1"),
            "-TargetRoot",
            str(target_root),
            "-BootstrapUsername",
            "site-admin",
            "-BootstrapPassword",
            "StrongPassword123",
        ],
        cwd=str(bundle_root),
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0
    installed_config = json.loads((target_root / "config" / "system.json").read_text(encoding="utf-8"))
    assert installed_config["auth_username"] == "site-admin"
    assert installed_config["auth_password_hash"] == "hash-ok"
    assert installed_config["session_secret"] == "secret-ok"
