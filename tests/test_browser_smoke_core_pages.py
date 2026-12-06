import importlib.util
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "browser_smoke_core_pages.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("browser_smoke_core_pages", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_browser_smoke_core_pages_declares_expected_routes():
    module = _load_script_module()

    routes = module.default_routes()

    assert [route["name"] for route in routes] == [
        "Dashboard",
        "Cameras",
        "Sensors",
        "AudioSources",
        "Alarms",
        "Settings",
        "SystemHealth",
        "Watchboard",
    ]
    assert routes[0]["path"] == "/"


def test_browser_smoke_core_pages_parse_args_supports_auth_and_reports():
    module = _load_script_module()

    args = module.parse_args(
        [
            "--base-url",
            "http://127.0.0.1:8012",
            "--username",
            "admin",
            "--password",
            "secret",
            "--output-report",
            "reports",
        ]
    )

    assert args.base_url == "http://127.0.0.1:8012"
    assert args.username == "admin"
    assert args.password == "secret"
    assert args.output_report == "reports"


def test_browser_smoke_core_pages_writes_json_and_markdown_report(tmp_path):
    module = _load_script_module()
    report_dir = tmp_path / "browser-smoke"

    paths = module.write_report(
        {
            "ok": True,
            "auth": {
                "did_login": False,
                "login_attempted": False,
                "login_error": "",
                "password_supplied": False,
                "password_source": "none",
                "blocked_by_login": False,
                "login_redirect_count": 0,
                "detail": "Authentication was not required.",
            },
            "visited": [
                {"name": "Dashboard", "path": "/", "url": "http://127.0.0.1:8000/", "console_errors": []},
            ],
            "console_error_count": 0,
            "failed_pages": [],
        },
        report_dir,
    )

    json_path = Path(paths["json"])
    markdown_path = Path(paths["markdown"])
    assert json_path.exists()
    assert markdown_path.exists()
    assert json.loads(json_path.read_text(encoding="utf-8"))["ok"] is True
    assert "Authentication was not required." in markdown_path.read_text(encoding="utf-8")
    assert "Auth login attempted: `False`" in markdown_path.read_text(encoding="utf-8")
    assert "Auth password source: `none`" in markdown_path.read_text(encoding="utf-8")
    assert "核心页面冒烟报告" in markdown_path.read_text(encoding="utf-8")


def test_browser_smoke_core_pages_parse_args_supports_password_env():
    module = _load_script_module()

    args = module.parse_args(
        [
            "--username",
            "admin",
            "--password-env",
            "BROWSER_SMOKE_PASSWORD",
        ]
    )

    assert args.username == "admin"
    assert args.password == ""
    assert args.password_env == "BROWSER_SMOKE_PASSWORD"


def test_browser_smoke_core_pages_parse_args_supports_gateway_seed():
    module = _load_script_module()

    args = module.parse_args(["--seed-gateway"])

    assert args.seed_gateway is True


def test_prepare_auth_args_reads_password_from_env_without_exposing_the_value():
    module = _load_script_module()
    args = module.parse_args(["--username", "admin", "--password-env", "BROWSER_SMOKE_PASSWORD"])

    prepared = module.prepare_auth_args(args, {"BROWSER_SMOKE_PASSWORD": "secret-from-env"})

    assert prepared.password == "secret-from-env"
    assert prepared.password_source == "env:BROWSER_SMOKE_PASSWORD"

    summary = module.build_auth_summary(
        [{"name": "Dashboard", "redirected_to_login": False}],
        did_login=True,
        args=prepared,
    )

    assert summary["password_supplied"] is True
    assert summary["password_source"] == "env:BROWSER_SMOKE_PASSWORD"
    assert "secret-from-env" not in json.dumps(summary)


def test_auth_summary_marks_missing_password_when_login_redirect_blocks_pages():
    module = _load_script_module()
    args = module.parse_args(["--username", "admin"])

    summary = module.build_auth_summary(
        [
            {"name": "Dashboard", "redirected_to_login": True},
            {"name": "Sensors", "redirected_to_login": True},
        ],
        did_login=False,
        args=args,
    )

    assert summary == {
        "did_login": False,
        "login_attempted": False,
        "login_error": "",
        "password_supplied": False,
        "password_source": "none",
        "blocked_by_login": True,
        "login_redirect_count": 2,
        "detail": "Authentication is required, but no smoke password was supplied.",
    }


def test_auth_summary_reports_successful_login_without_blocking_redirects():
    module = _load_script_module()
    args = module.parse_args(["--username", "admin", "--password", "secret"])

    summary = module.build_auth_summary(
        [
            {"name": "Dashboard", "redirected_to_login": False},
            {"name": "Sensors", "redirected_to_login": False},
        ],
        did_login=True,
        args=args,
    )

    assert summary["did_login"] is True
    assert summary["login_attempted"] is True
    assert summary["login_error"] == ""
    assert summary["password_supplied"] is True
    assert summary["blocked_by_login"] is False
    assert summary["login_redirect_count"] == 0
    assert summary["detail"] == "Login completed and all checked pages stayed past the login route."


def test_browser_smoke_core_pages_help_runs_from_project_root():
    result = subprocess.run(
        [sys.executable, "scripts/browser_smoke_core_pages.py", "--help"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0
    assert "--base-url" in result.stdout


def test_login_helper_uses_visible_login_form_even_before_router_url_updates():
    module = _load_script_module()
    args = module.parse_args(["--username", "admin", "--password", "secret"])

    class FakeField:
        def __init__(self):
            self.value = None

        def fill(self, value):
            self.value = value

        def count(self):
            return 1

    class FakeButton:
        def __init__(self):
            self.clicked = False

        def click(self):
            self.clicked = True

        def count(self):
            return 1

    class FakePage:
        def __init__(self):
            self.url = "http://127.0.0.1:8026/"
            self.username = FakeField()
            self.password = FakeField()
            self.button = FakeButton()
            self.waited = False
            self.waited_for_timeout = None

        def wait_for_timeout(self, duration):
            self.waited_for_timeout = duration

        def get_by_label(self, label):
            if label == "用户名":
                return self.username
            if label == "密码":
                return self.password
            raise AssertionError(f"unexpected label: {label}")

        def get_by_role(self, role, name):
            assert role == "button"
            assert name == "登录"
            return self.button

        def wait_for_url(self, predicate, timeout):
            self.waited = True
            self.url = "http://127.0.0.1:8026/cameras"
            assert predicate(self.url) is True
            assert timeout == args.timeout_ms

    page = FakePage()

    did_login = module._login_if_needed(page, args)

    assert did_login is True
    assert page.waited_for_timeout == args.settle_ms
    assert page.username.value == "admin"
    assert page.password.value == "secret"
    assert page.button.clicked is True
    assert page.waited is True


def test_login_helper_does_not_submit_login_without_password():
    module = _load_script_module()
    args = module.parse_args(["--username", "admin"])

    class FakeField:
        def __init__(self):
            self.value = None

        def fill(self, value):
            self.value = value

        def count(self):
            return 1

    class FakeButton:
        def __init__(self):
            self.clicked = False

        def click(self):
            self.clicked = True

        def count(self):
            return 1

    class FakePage:
        def __init__(self):
            self.url = "http://127.0.0.1:8026/login"
            self.username = FakeField()
            self.password = FakeField()
            self.button = FakeButton()
            self.waited_for_timeout = None
            self.waited_for_url = False

        def wait_for_timeout(self, duration):
            self.waited_for_timeout = duration

        def get_by_label(self, label):
            if self.username.value is None:
                return self.username
            return self.password

        def get_by_role(self, role, name):
            assert role == "button"
            return self.button

        def wait_for_url(self, predicate, timeout):
            self.waited_for_url = True

    page = FakePage()

    did_login = module._login_if_needed(page, args)

    assert did_login is False
    assert page.waited_for_timeout == args.settle_ms
    assert page.username.value is None
    assert page.password.value is None
    assert page.button.clicked is False
    assert page.waited_for_url is False


def test_login_helper_reports_failed_login_without_timing_out():
    module = _load_script_module()
    args = module.parse_args(["--username", "admin", "--password", "wrong-password"])

    class FakeField:
        def __init__(self):
            self.value = None

        def fill(self, value):
            self.value = value

        def count(self):
            return 1

    class FakeButton:
        def __init__(self):
            self.clicked = False

        def click(self):
            self.clicked = True

        def count(self):
            return 1

    class FakePage:
        def __init__(self):
            self.url = "http://127.0.0.1:8026/login"
            self.username = FakeField()
            self.password = FakeField()
            self.button = FakeButton()

        def wait_for_timeout(self, duration):
            self.waited_for_timeout = duration

        def get_by_label(self, label):
            if self.username.value is None:
                return self.username
            return self.password

        def get_by_role(self, role, name):
            assert role == "button"
            return self.button

        def wait_for_url(self, predicate, timeout):
            raise TimeoutError("login stayed on /login")

    page = FakePage()

    did_login = module._login_if_needed(page, args)
    summary = module.build_auth_summary(
        [{"name": "Dashboard", "redirected_to_login": True}],
        did_login=did_login,
        args=args,
    )

    assert did_login is False
    assert page.username.value == "admin"
    assert page.password.value == "wrong-password"
    assert page.button.clicked is True
    assert args.login_attempted is True
    assert "login stayed on /login" in args.login_error
    assert summary["login_attempted"] is True
    assert "login stayed on /login" in summary["login_error"]
    assert summary["blocked_by_login"] is True
    assert summary["detail"] == "Authentication login failed; checked pages still redirected to login."


def test_request_failure_helper_ignores_aborted_navigation_requests():
    module = _load_script_module()
    bucket = []

    class FakeRequest:
        method = "GET"
        url = "http://127.0.0.1:8026/api/operations/overview"
        failure = "net::ERR_ABORTED"

    module._record_request_failure(FakeRequest(), bucket)

    assert bucket == []


def test_route_event_recorders_detach_prevents_late_error_mutation():
    module = _load_script_module()

    class FakePage:
        def __init__(self):
            self.handlers = {}
            self.removed = []

        def on(self, event_name, handler):
            self.handlers.setdefault(event_name, []).append(handler)

        def remove_listener(self, event_name, handler):
            self.removed.append((event_name, handler))
            self.handlers[event_name].remove(handler)

        def emit(self, event_name, payload):
            for handler in list(self.handlers.get(event_name, [])):
                handler(payload)

    class FakeMessage:
        def __init__(self, message_type, text):
            self.type = message_type
            self.text = text

    class FakeRequest:
        method = "GET"
        url = "http://127.0.0.1:8026/api/health/ready"
        failure = "net::ERR_FAILED"

    page = FakePage()
    console_errors = []
    page_errors = []
    request_failures = []

    handlers = module._attach_route_event_recorders(page, console_errors, page_errors, request_failures)
    page.emit("console", FakeMessage("warning", "ignored warning"))
    page.emit("console", FakeMessage("error", "first error"))
    page.emit("pageerror", RuntimeError("page failed"))
    page.emit("requestfailed", FakeRequest())

    assert console_errors == ["first error"]
    assert page_errors == ["page failed"]
    assert request_failures == ["GET http://127.0.0.1:8026/api/health/ready :: net::ERR_FAILED"]

    module._detach_route_event_recorders(page, handlers)
    page.emit("console", FakeMessage("error", "late error"))

    assert console_errors == ["first error"]
    assert [event_name for event_name, _handler in page.removed] == ["console", "pageerror", "requestfailed"]


def test_sensor_gateway_sample_check_clicks_detail_and_verifies_curl_sample():
    module = _load_script_module()
    args = module.parse_args([])

    class FakeLocator:
        def __init__(self, page, key, count=1):
            self.page = page
            self.key = key
            self._count = count

        @property
        def first(self):
            return self

        def count(self):
            self.page.counted.append(self.key)
            return self._count

        def click(self):
            self.page.clicked.append(self.key)

        def filter(self, has_text):
            return FakeLocator(self.page, f"{self.key}::{has_text}", 1)

    class FakePage:
        def __init__(self):
            self.clicked = []
            self.counted = []
            self.waited_for_timeout = None

        def wait_for_timeout(self, duration):
            self.waited_for_timeout = duration

        def get_by_role(self, role, name):
            return FakeLocator(self, f"role:{role}:{name}", 1)

        def get_by_text(self, text, exact=True):
            return FakeLocator(self, f"text:{text}:{exact}", 1)

        def locator(self, selector):
            return FakeLocator(self, f"locator:{selector}", 1)

    page = FakePage()

    result = module._check_sensor_gateway_ingest_sample(page, args)

    assert result["ok"] is True
    assert result["skipped"] is False
    assert page.waited_for_timeout == args.settle_ms
    assert "role:button:详情" in page.clicked
    assert "text:入站模拟样例:True" in page.counted
    assert "text:PowerShell curl.exe:True" in page.counted
    assert "role:button:复制 curl" in page.counted
    assert "locator:pre::curl.exe -X POST" in page.counted


def test_sensor_gateway_sample_check_skips_when_no_gateway_detail_button():
    module = _load_script_module()
    args = module.parse_args([])

    class EmptyLocator:
        @property
        def first(self):
            return self

        def count(self):
            return 0

    class EmptyPage:
        def get_by_role(self, role, name):
            assert role == "button"
            assert name == "详情"
            return EmptyLocator()

    result = module._check_sensor_gateway_ingest_sample(EmptyPage(), args)

    assert result["ok"] is True
    assert result["skipped"] is True
    assert "No gateway detail button" in result["detail"]


def test_sensor_gateway_sample_check_fails_without_detail_button_when_seeded():
    module = _load_script_module()
    args = module.parse_args(["--seed-gateway"])

    class EmptyLocator:
        @property
        def first(self):
            return self

        def count(self):
            return 0

    class EmptyPage:
        def get_by_role(self, role, name):
            assert role == "button"
            assert name == "详情"
            return EmptyLocator()

    result = module._check_sensor_gateway_ingest_sample(EmptyPage(), args)

    assert result["ok"] is False
    assert result["skipped"] is False
    assert "after gateway seed" in result["detail"]


def test_audio_sources_page_check_verifies_controls_and_row_actions():
    module = _load_script_module()
    args = module.parse_args([])

    class FakeLocator:
        def __init__(self, page, key, count=1, on_click=None):
            self.page = page
            self.key = key
            self._count = count
            self._on_click = on_click

        @property
        def first(self):
            return self

        def count(self):
            self.page.counted.append(self.key)
            return self._count

        def click(self):
            self.page.clicked.append(self.key)
            if callable(self._on_click):
                self._on_click()

    class FakePage:
        def __init__(self):
            self.clicked = []
            self.counted = []
            self.waited_for_timeout = None
            self.dialog_open = False

        def wait_for_timeout(self, duration):
            self.waited_for_timeout = duration

        def get_by_text(self, text, exact=True):
            count = 1
            if text == "新增声纹点位" and exact:
                return FakeLocator(self, f"text:{text}:{exact}", 1, on_click=lambda: setattr(self, "dialog_open", True))
            if text in {"新增声纹点位", "音频流地址", "联动摄像头"} and not self.dialog_open and text != "新增声纹点位":
                count = 0
            return FakeLocator(self, f"text:{text}:{exact}", count)

        def get_by_role(self, role, name):
            key = f"role:{role}:{name}"
            if role == "button" and name == "新增声纹点位":
                return FakeLocator(self, key, 1, on_click=lambda: setattr(self, "dialog_open", True))
            if role == "button" and name in {"音频流检测", "采集正常声音", "开始监测"}:
                return FakeLocator(self, key, 1)
            return FakeLocator(self, key, 1)

    page = FakePage()

    result = module._check_audio_sources_page(page, args)

    assert result["ok"] is True
    assert result["skipped"] is False
    assert page.waited_for_timeout == args.settle_ms
    assert "role:button:新增声纹点位" in page.clicked
    assert "text:声纹监测:True" in page.counted
    assert "text:联动摄像头:True" in page.counted
    assert "role:button:音频流检测" in page.counted
    assert "role:button:采集正常声音" in page.counted
    assert "role:button:开始监测" in page.counted


def test_audio_sources_page_check_skips_row_actions_when_no_audio_source_rows():
    module = _load_script_module()
    args = module.parse_args([])

    class FakeLocator:
        def __init__(self, page, key, count=1, on_click=None):
            self.page = page
            self.key = key
            self._count = count
            self._on_click = on_click

        @property
        def first(self):
            return self

        def count(self):
            self.page.counted.append(self.key)
            return self._count

        def click(self):
            self.page.clicked.append(self.key)
            if callable(self._on_click):
                self._on_click()

    class FakePage:
        def __init__(self):
            self.clicked = []
            self.counted = []
            self.waited_for_timeout = None
            self.dialog_open = False

        def wait_for_timeout(self, duration):
            self.waited_for_timeout = duration

        def get_by_text(self, text, exact=True):
            count = 1
            if text == "新增声纹点位" and exact:
                return FakeLocator(self, f"text:{text}:{exact}", 1, on_click=lambda: setattr(self, "dialog_open", True))
            if text in {"音频流地址", "联动摄像头"} and not self.dialog_open:
                count = 0
            return FakeLocator(self, f"text:{text}:{exact}", count)

        def get_by_role(self, role, name):
            key = f"role:{role}:{name}"
            if role == "button" and name == "新增声纹点位":
                return FakeLocator(self, key, 1, on_click=lambda: setattr(self, "dialog_open", True))
            if role == "button" and name in {"音频流检测", "采集正常声音", "开始监测"}:
                return FakeLocator(self, key, 0)
            return FakeLocator(self, key, 1)

    page = FakePage()

    result = module._check_audio_sources_page(page, args)

    assert result["ok"] is True
    assert result["skipped"] is True
    assert "No audio source row actions found" in result["detail"]


def test_seed_gateway_for_smoke_creates_gateway_when_missing():
    module = _load_script_module()
    args = module.parse_args(["--base-url", "http://127.0.0.1:8026", "--seed-gateway"])

    class FakeResponse:
        def __init__(self, status, payload):
            self.status = status
            self._payload = payload
            self.ok = 200 <= status < 300

        def json(self):
            return self._payload

    class FakeRequest:
        def __init__(self):
            self.posted = None

        def get(self, url):
            assert url == "http://127.0.0.1:8026/api/gateways"
            return FakeResponse(200, [])

        def post(self, url, data=None, headers=None):
            assert url == "http://127.0.0.1:8026/api/gateways"
            assert headers["Content-Type"] == "application/json"
            self.posted = json.loads(data)
            return FakeResponse(200, {"id": "gw-smoke-1"})

    class FakeContext:
        def __init__(self):
            self.request = FakeRequest()

    class FakePage:
        def __init__(self):
            self.context = FakeContext()

    page = FakePage()

    result = module._seed_gateway_for_smoke(page, args)

    assert result["ok"] is True
    assert result["skipped"] is False
    assert page.context.request.posted["name"] == "Browser Smoke HTTP Gateway"
    assert page.context.request.posted["protocol_type"] == "http-json"


def test_seed_gateway_for_smoke_skips_existing_gateway():
    module = _load_script_module()
    args = module.parse_args(["--base-url", "http://127.0.0.1:8026", "--seed-gateway"])

    class FakeResponse:
        ok = True
        status = 200

        def json(self):
            return [{"name": "Browser Smoke HTTP Gateway"}]

    class FakeRequest:
        def __init__(self):
            self.post_called = False

        def get(self, url):
            return FakeResponse()

        def post(self, url, data=None, headers=None):
            self.post_called = True
            raise AssertionError("post should not be called for an existing smoke gateway")

    class FakeContext:
        def __init__(self):
            self.request = FakeRequest()

    class FakePage:
        def __init__(self):
            self.context = FakeContext()

    page = FakePage()

    result = module._seed_gateway_for_smoke(page, args)

    assert result["ok"] is True
    assert result["skipped"] is True
    assert page.context.request.post_called is False


def test_login_helper_waits_for_spa_redirect_before_giving_up():
    module = _load_script_module()
    args = module.parse_args(["--username", "admin", "--password", "secret", "--settle-ms", "600"])

    class FakeField:
        def __init__(self, page):
            self.page = page
            self.value = None

        def fill(self, value):
            self.value = value

        def count(self):
            return 1 if self.page.form_visible else 0

    class FakeButton:
        def __init__(self, page):
            self.page = page
            self.clicked = False

        def click(self):
            self.clicked = True

        def count(self):
            return 1 if self.page.form_visible else 0

    class FakePage:
        def __init__(self):
            self.url = "http://127.0.0.1:8026/"
            self.form_visible = False
            self.username = FakeField(self)
            self.password = FakeField(self)
            self.button = FakeButton(self)
            self.waited_for_timeout = None
            self.waited_for_url = False

        def wait_for_timeout(self, duration):
            self.waited_for_timeout = duration
            self.form_visible = True

        def get_by_label(self, label):
            if label == "用户名":
                return self.username
            if label == "密码":
                return self.password
            raise AssertionError(f"unexpected label: {label}")

        def get_by_role(self, role, name):
            assert role == "button"
            assert name == "登录"
            return self.button

        def wait_for_url(self, predicate, timeout):
            self.waited_for_url = True
            self.url = "http://127.0.0.1:8026/cameras"
            assert predicate(self.url) is True
            assert timeout == args.timeout_ms

    page = FakePage()

    did_login = module._login_if_needed(page, args)

    assert did_login is True
    assert page.waited_for_timeout == 600
    assert page.username.value == "admin"
    assert page.password.value == "secret"
    assert page.button.clicked is True
    assert page.waited_for_url is True
