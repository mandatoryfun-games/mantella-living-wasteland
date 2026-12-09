"""The test suite must not be able to lie about what it ran.

The suite once reported green while 28 async tests had never
executed: requirements-test.txt pinned `pytest-asyncio=0.26.0` with a single
`=`, pip parsed that as a bare package name, the plugin was never installed,
and every `@pytest.mark.asyncio` test was collected and silently skipped.
A green run meant nothing and nobody could tell.

These tests check the instrument rather than the code. If any of them fail,
no other result in the suite can be trusted.
"""
import pathlib
import re
import socket

import pytest

# Anchored to this file, never to the working directory: a suite that only
# passes when launched from one folder is another way of not being run.
REPO = pathlib.Path(__file__).resolve().parent.parent
REQUIREMENTS = REPO / "requirements-test.txt"

# Anything the suite needs in order to RUN, as opposed to what the app needs
# in order to work.
REQUIRED_PLUGINS = ("pytest", "pytest-asyncio", "pytest-mock")


class TestTheTestDependenciesAreDeclared:
    """They were not declared anywhere at all: requirements-test.txt had been
    deleted, so the suite only ran because this one machine happened to have
    the plugins installed."""

    def test_the_file_exists(self):
        assert REQUIREMENTS.is_file(), \
            "test dependencies are not declared - a fresh clone cannot run the suite"

    @pytest.mark.parametrize("package", REQUIRED_PLUGINS)
    def test_each_plugin_is_declared(self, package):
        text = REQUIREMENTS.read_text(encoding="utf-8")
        assert re.search(rf"^{re.escape(package)}==", text, re.M), \
            f"{package} is not pinned in {REQUIREMENTS}"

    def test_every_pin_uses_a_real_equality(self):
        # The original defect. `name=1.2.3` is not a version pin - pip reads
        # it as the package name "name=1.2.3" or ignores the version - and
        # nothing warns.
        bad = []
        for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            if not line or line.startswith("-"):
                continue
            if re.search(r"[^=<>!~]=[^=]", line):
                bad.append(line)
        assert not bad, f"single '=' is not a version pin: {bad}"

    @pytest.mark.parametrize("package", REQUIRED_PLUGINS)
    def test_the_declared_version_is_the_installed_one(self, package):
        from importlib.metadata import version, PackageNotFoundError
        text = REQUIREMENTS.read_text(encoding="utf-8")
        declared = re.search(rf"^{re.escape(package)}==([^\s;]+)", text, re.M)
        assert declared, f"{package} not pinned"
        try:
            installed = version(package)
        except PackageNotFoundError:
            pytest.fail(f"{package} is declared but not installed")
        assert installed == declared.group(1), (
            f"{package} installed {installed}, declared {declared.group(1)} - "
            f"the suite is not running what it says it runs")


class TestAsyncTestsActuallyExecute:
    """The heart of it. A collected-but-never-run async test is invisible."""

    @pytest.mark.asyncio
    async def test_this_coroutine_really_ran(self):
        # If pytest-asyncio is missing this does not fail - it is skipped or
        # warned about - which is precisely why the canary below exists.
        import asyncio
        await asyncio.sleep(0)
        type(self).ran = True

    def test_the_canary_above_was_executed(self):
        assert getattr(type(self), "ran", False), (
            "an async test was collected but never executed - pytest-asyncio "
            "is missing or inactive, and every async test in the suite is a "
            "no-op")

    def test_the_plugin_is_registered_with_pytest(self, pytestconfig):
        assert pytestconfig.pluginmanager.hasplugin("asyncio"), \
            "pytest-asyncio is not loaded"

    def test_a_mode_is_configured(self, pytestconfig):
        # Without an explicit mode the behaviour depends on the installed
        # version's default, which is exactly the kind of silent change that
        # started this.
        assert pytestconfig.getini("asyncio_mode") in ("strict", "auto")


class TestTheSuiteRunsOffline:
    """No test may reach a third-party API. Route tests once ran against live
    OpenRouter using the user's own key."""

    @pytest.mark.expects_blocked_network
    def test_an_outbound_connection_is_refused(self):
        with pytest.raises(Exception) as caught:
            socket.create_connection(("example.com", 80), timeout=1)
        assert "blocked" in str(caught.value).lower(), (
            f"the suite can reach the internet: {caught.value!r}")

    def test_loopback_is_still_allowed(self):
        # Local fakes and test servers must keep working.
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.connect_ex(("127.0.0.1", 1))       # refused is fine, blocked is not
        except Exception as e:
            assert "blocked" not in str(e).lower(), "loopback must stay open"
        finally:
            s.close()


class TestNothingIsQuietlySkipped:
    """The standing rule is that the suite runs offline with zero skips. A
    skip is indistinguishable from a pass in the summary line."""

    def test_the_session_hook_is_installed(self):
        conftest = (REPO / "tests" / "conftest.py").read_text(encoding="utf-8")
        assert "pytest_sessionfinish" in conftest and "skipped" in conftest, \
            "nothing reports skipped tests at the end of a run"


class TestTheAppDoesNotPhoneHome:
    """Gradio calls its analytics endpoint from a background thread on
    startup. Nobody asked for that, it fails noisily offline, and it has to
    be switched off before gradio is imported anywhere."""

    def test_it_is_disabled_in_the_suite(self):
        import os
        assert os.environ.get("GRADIO_ANALYTICS_ENABLED") == "False"

    def test_the_app_disables_it_too(self):
        main = (REPO / "main.py").read_text(encoding="utf-8")
        assert "GRADIO_ANALYTICS_ENABLED" in main
        # Must come before any import that could pull gradio in.
        assert main.index("GRADIO_ANALYTICS_ENABLED") < main.index("from src.")
