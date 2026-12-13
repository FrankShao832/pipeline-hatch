"""Tests for the Unreal Engine DCC adapter.

The adapter's job is to refuse drift, not to be clever: every test here pins a
fake engine on disk and checks that (a) a healthy launch produces the right
argv, and (b) each kind of drift produces a refusal with a readable reason.
"""

import json
import platform
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "launcher"))

from launcher.dcc.dcc_unreal import UnrealDCC, UnrealLaunchError
from launcher.core.config_manager import ConfigManager


ENGINE_VERSION = "5.7"
ENGINE_CL = 51494982


@pytest.fixture(autouse=True)
def reset_config():
    ConfigManager._instance = None
    ConfigManager._config_cache = {}
    yield


def _make_engine(root: Path, *, version="5.7.4", cl=ENGINE_CL, compatible=47537391) -> Path:
    """Create a minimal on-disk engine: Build.version + both binaries."""
    plat = {"Darwin": "Mac", "Linux": "Linux", "Windows": "Win64"}[platform.system()]
    binaries = root / "Engine" / "Binaries" / plat
    binaries.mkdir(parents=True, exist_ok=True)

    if platform.system() == "Darwin":
        editor = binaries / "UnrealEditor.app" / "Contents" / "MacOS" / "UnrealEditor"
    else:
        editor = binaries / "UnrealEditor"
    editor.parent.mkdir(parents=True, exist_ok=True)
    editor.write_text("#!/bin/sh\n")

    cmd = binaries / "UnrealEditor-Cmd"
    cmd.write_text("#!/bin/sh\n")

    build = root / "Engine" / "Build" / "Build.version"
    build.parent.mkdir(parents=True, exist_ok=True)
    build.write_text(json.dumps({
        "MajorVersion": int(version.split(".")[0]),
        "MinorVersion": int(version.split(".")[1]),
        "PatchVersion": int(version.split(".")[2]),
        "Changelist": cl,
        "CompatibleChangelist": compatible,
    }))
    return root


def _make_uproject(path: Path, association: str = ENGINE_VERSION) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "FileVersion": 3,
        "EngineAssociation": association,
        "Plugins": [{"Name": "PythonScriptPlugin", "Enabled": True}],
    }))
    return path


def _config(engine_root: Path, uproject: Path, **overrides) -> dict:
    config = {
        "name": "Unreal Engine",
        "role": "unreal",
        "engine_root": str(engine_root),
        "engine_version": ENGINE_VERSION,
        "engine_changelist": ENGINE_CL,
        "flags": {
            "project": "-project=",
            "log": "-log",
            "nosplash": "-nosplash",
            "abslog": "-abslog=",
        },
        "projects": {"DemoShow": str(uproject)},
        "default_project": "",
    }
    config.update(overrides)
    return config


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Engine + project on disk, launch dir redirected into tmp."""
    engine = _make_engine(tmp_path / "UE_5.7")
    uproject = _make_uproject(tmp_path / "proj" / "DemoShow.uproject")
    launch_dir = tmp_path / "launches"
    launch_dir.mkdir()
    monkeypatch.setattr(UnrealDCC, "_launch_dir", lambda self: launch_dir)
    monkeypatch.setenv("PIPELINE_PROJECT", "DemoShow")
    return engine, uproject, launch_dir


class TestUnrealCommand:
    def test_editor_command_shape(self, sandbox):
        engine, uproject, _ = sandbox
        dcc = UnrealDCC(_config(engine, uproject))

        cmd = dcc.build_command(project_path="/work/DemoShow/seq/shot/fx")

        assert cmd[0].endswith("UnrealEditor")
        assert f"-project={uproject}" in cmd
        assert "-log" in cmd
        assert "-nosplash" in cmd
        assert any(arg.startswith("-abslog=") for arg in cmd)
        # Never the .app wrapper, never `open -a`.
        assert "open" not in cmd
        assert not cmd[0].endswith(".app")

    def test_abslog_is_per_launch(self, sandbox):
        engine, uproject, launch_dir = sandbox
        dcc = UnrealDCC(_config(engine, uproject))

        first = [a for a in dcc.build_command() if a.startswith("-abslog=")][0]
        second = [a for a in dcc.build_command() if a.startswith("-abslog=")][0]

        assert first != second
        assert Path(first.split("=", 1)[1]).parent == launch_dir

    def test_cmd_mode_uses_headless_binary(self, sandbox):
        engine, uproject, _ = sandbox
        dcc = UnrealDCC(_config(engine, uproject))

        cmd = dcc.build_command(mode="cmd")

        assert cmd[0].endswith("UnrealEditor-Cmd")
        for flag in ("-unattended", "-nullrhi", "-nop4", "-stdout"):
            assert flag in cmd

    def test_show_maps_to_project(self, sandbox):
        engine, uproject, _ = sandbox
        dcc = UnrealDCC(_config(engine, uproject))

        assert dcc.resolve_uproject() == str(uproject)

    def test_workdir_derives_show_when_env_absent(self, sandbox, monkeypatch):
        engine, uproject, _ = sandbox
        monkeypatch.delenv("PIPELINE_PROJECT", raising=False)
        dcc = UnrealDCC(_config(engine, uproject))
        # No env, no mapped show → refuse rather than guess.
        with pytest.raises(UnrealLaunchError):
            dcc.build_command(project_path="/nowhere/at/all")

    def test_default_project_is_only_a_fallback(self, sandbox, monkeypatch):
        engine, uproject, _ = sandbox
        monkeypatch.setenv("PIPELINE_PROJECT", "SomeUnmappedShow")
        dcc = UnrealDCC(_config(engine, uproject, default_project=str(uproject)))

        assert dcc.resolve_uproject() == str(uproject)


class TestUnrealPreflight:
    def test_healthy_engine_and_project_pass(self, sandbox):
        engine, uproject, _ = sandbox
        dcc = UnrealDCC(_config(engine, uproject))

        assert dcc.preflight() == []
        assert dcc.executable_exists() is True

    def test_engine_version_drift_is_refused(self, sandbox):
        engine, uproject, _ = sandbox
        _make_engine(engine, version="5.8.0", cl=55116800, compatible=0)
        dcc = UnrealDCC(_config(engine, uproject))

        errors = dcc.preflight()

        assert any("version mismatch" in e for e in errors)
        with pytest.raises(UnrealLaunchError):
            dcc.build_command()

    def test_changelist_drift_is_refused(self, sandbox):
        engine, uproject, _ = sandbox
        _make_engine(engine, cl=99999999)
        dcc = UnrealDCC(_config(engine, uproject))

        assert any("changelist mismatch" in e for e in dcc.preflight())

    def test_project_engine_association_drift_is_refused(self, sandbox):
        engine, uproject, _ = sandbox
        _make_uproject(uproject, association="5.8")
        dcc = UnrealDCC(_config(engine, uproject))

        errors = dcc.preflight()

        assert any("targets engine" in e for e in errors)

    def test_missing_binary_is_refused(self, sandbox):
        engine, uproject, _ = sandbox
        for path in engine.rglob("UnrealEditor*"):
            if path.is_file():
                path.unlink()
        dcc = UnrealDCC(_config(engine, uproject))

        assert any("editor binary not found" in e for e in dcc.preflight())
        assert dcc.executable_exists() is False

    def test_missing_uproject_is_refused(self, sandbox):
        engine, uproject, _ = sandbox
        uproject.unlink()
        dcc = UnrealDCC(_config(engine, uproject))

        assert any(".uproject not found" in e for e in dcc.preflight())

    def test_unconfigured_engine_root_is_refused(self, tmp_path):
        uproject = _make_uproject(tmp_path / "P.uproject")
        config = _config(tmp_path / "missing", uproject)
        config["engine_root"] = ""
        dcc = UnrealDCC(config)

        assert any("engine_root is not configured" in e for e in dcc.preflight())


class TestUnrealEnvironment:
    def test_launch_record_is_written_and_exported(self, sandbox, tmp_path):
        engine, uproject, launch_dir = sandbox
        dcc = UnrealDCC(_config(engine, uproject))
        dcc.build_command()

        env = dcc.prepare_environment(
            SHOT="re_test_001", DEPARTMENT="fx", PIPELINE_SHOT="re_test_001",
            PIPELINE_DEPARTMENT="fx",
        )

        record_path = Path(env["PIPELINE_CONTEXT_FILE"])
        assert record_path.exists()
        assert record_path.parent == launch_dir
        record = json.loads(record_path.read_text())
        assert record["uproject"] == str(uproject)
        assert record["engine_version"] == ENGINE_VERSION
        assert record["launch_id"] == env["PIPELINE_LAUNCH_ID"]
        assert record["context"]["PIPELINE_SHOT"] == "re_test_001"

    def test_only_whitelisted_pipeline_keys_leak(self, sandbox):
        engine, uproject, _ = sandbox
        dcc = UnrealDCC(_config(engine, uproject))
        dcc.build_command()

        env = dcc.prepare_environment(PIPELINE_SHOT="s1", UNLISTED_KEY="should not pass")

        assert env.get("PIPELINE_SHOT") == "s1"
        assert "UNLISTED_KEY" not in env
