"""Unreal Engine DCC implementation.

UE is not "just another DCC" — it is the first *project-centric* host in the
toolchain. Maya/Houdini/Nuke open a file in a shot folder; UE opens a
``.uproject`` that contains a whole show. Three things follow from that, and
they are the reason this module exists instead of a five-line config entry:

1. **Engine identity is pinned, never discovered.** ``dcc.yaml`` carries the
   engine version and changelist; every launch validates the engine's
   ``Build.version`` and the project's ``EngineAssociation`` against that pin.
   A 5.7 launcher refusing a 5.8 project (or the reverse) with a readable
   message beats an engine that silently upgrades a project and cannot be
   downgraded afterwards (``CompatibleChangelist == 0``).
2. **The binary is executed directly, never through ``open -a``.** LaunchServices
   decides for itself whether the caller's environment reaches the app; UE needs
   ``PIPELINE_*`` for its own bootstrap, so the environment has to be certain.
3. **Every launch writes a launch record.** The editor restarts itself on
   module changes and spawns commandlets / ``InterchangeWorker`` children that
   do not go through the launcher. ``PIPELINE_CONTEXT_FILE`` is what keeps the
   context — and the support story — alive across all of those.

Editor mode and commandlet mode share one command builder (``mode="cmd"``), so
the GUI launch and the headless one can never drift apart.

Config (shared, versioned) — ``config/dcc.yaml``::

    unreal:
      name: "Unreal Engine"
      role: "unreal"
      engine_version: "5.7"
      engine_changelist: 51494982
      flags: {...}
      projects:                      # show → .uproject (one project per show)
        CyberPunk: "${DEV}/projects/unreal/CyberPunk/CyberPunk.uproject"
      default_project: ""            # test fallback; never used in production

Config (machine-local) — ``config/local.yaml``::

    unreal:
      engine_root: "/Users/Shared/Epic Games/UE_5.7"
      executable: ".../UnrealEditor.app/Contents/MacOS/UnrealEditor"
"""

from __future__ import annotations

import json
import logging
import os
import platform
import time
import uuid
from pathlib import Path
from typing import Optional

from .base_dcc import BaseDCC

_log = logging.getLogger(__name__)

#: Sub-directory (under the platform binaries dir) per OS.
_PLATFORM_DIR = {"Darwin": "Mac", "Linux": "Linux", "Windows": "Win64"}


class UnrealLaunchError(RuntimeError):
    """Raised when a launch would violate the pinned engine/project contract."""


class UnrealDCC(BaseDCC):
    """Unreal Engine application handler."""

    #: Filled by :meth:`preflight`; shown by the launcher when a launch is refused.
    last_error: str = ""

    def __init__(self, config: dict):
        super().__init__(config)
        self._engine_root = config.get("engine_root", "")
        self._engine_version = str(config.get("engine_version", "") or "")
        self._engine_changelist = config.get("engine_changelist")
        self._projects = config.get("projects") or {}
        self._default_project = config.get("default_project", "")

        # Set by build_command(), consumed by prepare_environment().
        self._launch_id: Optional[str] = None
        self._log_path: Optional[Path] = None
        self._context_path: Optional[Path] = None
        self._uproject: Optional[str] = None

    # ── Paths ──────────────────────────────────────────────────────────────

    @property
    def engine_root(self) -> str:
        """Engine install root (``.../UE_5.7``), machine-local."""
        return self._engine_root

    def _binaries_dir(self) -> Optional[Path]:
        """``<engine>/Engine/Binaries/<Mac|Linux|Win64>``, or None if unset."""
        plat = _PLATFORM_DIR.get(platform.system())
        if not self._engine_root or not plat:
            return None
        return Path(self._engine_root) / "Engine" / "Binaries" / plat

    def _editor_binary(self) -> Optional[Path]:
        """The editor executable UE must be *exec'd* with (not the .app)."""
        binaries = self._binaries_dir()
        if binaries is None:
            return None
        if platform.system() == "Darwin":
            return (binaries / "UnrealEditor.app" / "Contents" / "MacOS"
                    / "UnrealEditor")
        suffix = ".exe" if platform.system() == "Windows" else ""
        return binaries / f"UnrealEditor{suffix}"

    def _cmd_binary(self) -> Optional[Path]:
        """Headless entry point used by publishers, validation and CI."""
        binaries = self._binaries_dir()
        if binaries is None:
            return None
        suffix = ".exe" if platform.system() == "Windows" else ""
        return binaries / f"UnrealEditor-Cmd{suffix}"

    # ── Project resolution ─────────────────────────────────────────────────

    def _show_from_context(self, project_path: Optional[str]) -> str:
        """Resolve the show this launch belongs to.

        Order: an explicit ``PIPELINE_PROJECT``/``SHOW`` from the environment
        (shell launches, nested launches), then the workdir's first segment
        below a configured project root (``<root>/<show>/<seq>/...``). The
        workdir is what the launcher hands us, so the derived path is the
        normal case.
        """
        for key in ("PIPELINE_PROJECT", "SHOW"):
            value = os.environ.get(key, "")
            if value:
                return value

        if not project_path:
            return ""

        try:
            from launcher.core.config_manager import config_manager

            projects = config_manager.get_project_list()
        except Exception:                                   # config must not crash a launch
            return ""

        workdir = Path(project_path)
        for entry in projects:
            root = entry.get("root") or ""
            if not root:
                continue
            try:
                rel = workdir.relative_to(root)
            except ValueError:
                continue
            if rel.parts:
                return rel.parts[0]
        return ""

    def resolve_uproject(self, project_path: Optional[str] = None) -> str:
        """Return the ``.uproject`` for this launch.

        One UE project per **show**, never per shot: the shot is a level and a
        sequence inside the project, delivered as ``PIPELINE_SHOT``.

        Raises:
            UnrealLaunchError: no project is mapped for the show and no test
                fallback is configured.
        """
        show = self._show_from_context(project_path)

        mapped = self._projects.get(show) if show else None
        if mapped:
            return os.path.expandvars(os.path.expanduser(mapped))

        if self._default_project:
            fallback = os.path.expandvars(os.path.expanduser(self._default_project))
            _log.warning(
                "No UE project mapped for show %r — falling back to %s. "
                "Map the show in dcc.yaml → unreal.projects before real work.",
                show or "(unknown)", fallback,
            )
            return fallback

        raise UnrealLaunchError(
            f"No Unreal project mapped for show {show or '(unknown)'}. "
            "Add it under dcc.yaml → unreal.projects."
        )

    # ── Validation ─────────────────────────────────────────────────────────

    def _engine_build_info(self) -> dict:
        """Read ``<engine>/Engine/Build/Build.version`` (empty dict if absent)."""
        if not self._engine_root:
            return {}
        path = Path(self._engine_root) / "Engine" / "Build" / "Build.version"
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def preflight(self, project_path: Optional[str] = None) -> list[str]:
        """Return the reasons this launch must not happen (empty = go).

        Checks, cheapest first: the binary, the engine build manifest, the
        pinned version/CL, and the project's ``EngineAssociation``.
        """
        errors: list[str] = []

        binary = self._editor_binary()
        if binary is None:
            errors.append(
                "engine_root is not configured — set dcc.unreal.engine_root in "
                "config/local.yaml"
            )
        elif not binary.exists():
            errors.append(f"editor binary not found: {binary}")

        build = self._engine_build_info()
        if not build:
            errors.append(
                f"cannot read Build.version under {self._engine_root or '(unset)'}"
            )
        else:
            actual = (
                f"{build.get('MajorVersion')}.{build.get('MinorVersion')}."
                f"{build.get('PatchVersion')}"
            )
            if self._engine_version and not actual.startswith(self._engine_version):
                errors.append(
                    f"engine version mismatch: installed {actual}, "
                    f"pinned {self._engine_version}"
                )
            pinned_cl = self._engine_changelist
            if pinned_cl and build.get("Changelist") != pinned_cl:
                errors.append(
                    f"engine changelist mismatch: installed {build.get('Changelist')}, "
                    f"pinned {pinned_cl}"
                )
            if build.get("CompatibleChangelist") == 0:
                # Not fatal, but worth saying out loud: this engine's assets are
                # one-way. It is exactly how the 5.8 incident nearly happened.
                _log.warning(
                    "Engine %s has CompatibleChangelist=0 — projects opened here "
                    "cannot be downgraded.", actual,
                )

        try:
            uproject = self.resolve_uproject(project_path)
        except UnrealLaunchError as exc:
            errors.append(str(exc))
            uproject = ""

        if uproject:
            if not os.path.exists(uproject):
                errors.append(f".uproject not found: {uproject}")
            else:
                association = self._read_engine_association(uproject)
                if self._engine_version and association:
                    if not association.startswith(self._engine_version):
                        errors.append(
                            f"project targets engine {association!r}, "
                            f"launcher pins {self._engine_version!r} "
                            f"({uproject})"
                        )

        self.last_error = "\n".join(errors)
        if errors:
            _log.error("Unreal preflight failed:\n%s", self.last_error)
        return errors

    @staticmethod
    def _read_engine_association(uproject: str) -> str:
        """Return ``EngineAssociation`` from a ``.uproject`` ("" if unreadable)."""
        try:
            with open(uproject, "r", encoding="utf-8") as fh:
                return str(json.load(fh).get("EngineAssociation", "") or "")
        except (OSError, ValueError):
            return ""

    def executable_exists(self) -> bool:
        """True only when the pinned engine can actually start.

        The generic check in :class:`BaseDCC` would accept any existing path;
        here a version drift is as fatal as a missing binary, so the full
        preflight decides (the launch itself is validated again in
        :meth:`build_command` — this one is for the UI's early warning).
        """
        return not self.preflight()

    # ── Launch ─────────────────────────────────────────────────────────────

    def _launch_dir(self) -> Path:
        """Where launch records and per-launch logs live (user-writable)."""
        path = Path.home() / ".pipeline_hatch" / "launches"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def build_command(
        self,
        file_path: Optional[str] = None,
        project_path: Optional[str] = None,
        mode: str = "editor",
    ) -> list[str]:
        """Build the UE command line.

        Args:
            file_path: Unused — UE opens a project, not a scene file (the shot
                arrives as ``PIPELINE_SHOT`` and is resolved by the bridge).
            project_path: Shot/department workdir, used to derive the show.
            mode: ``"editor"`` (interactive) or ``"cmd"`` (headless: publisher,
                validation, CI). Same builder, different entry point.

        Returns:
            Full argv list, ready for ``Popen`` with ``start_new_session=True``.

        Raises:
            UnrealLaunchError: preflight failed (version drift, missing binary…).
        """
        errors = self.preflight(project_path)
        if errors:
            raise UnrealLaunchError(
                "Unreal launch refused:\n" + "\n".join(f"  • {e}" for e in errors)
            )

        uproject = self.resolve_uproject(project_path)
        launch_dir = self._launch_dir()
        # A launch id must be unique per launch, not per second: two launches in
        # the same second would otherwise share one log file — and overwriting
        # the log is exactly what the per-launch log exists to prevent.
        self._launch_id = (
            f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        )
        self._uproject = uproject
        self._log_path = launch_dir / f"{self._launch_id}.log"
        self._context_path = launch_dir / f"{self._launch_id}.json"

        flags = self._flags
        project_switch = flags.get("project", "-project=")
        abslog_switch = flags.get("abslog", "-abslog=")

        if mode == "cmd":
            binary = self._cmd_binary()
            args = [
                f"{project_switch}{uproject}",
                f"{abslog_switch}{self._log_path}",
                "-unattended",
                "-nullrhi",
                "-nop4",              # headless must never touch source control
                "-stdout",
                "-FullStdOutLogOutput",
            ]
        else:
            binary = self._editor_binary()
            args = [
                f"{project_switch}{uproject}",
                f"{abslog_switch}{self._log_path}",  # one log per launch, never overwritten
                flags.get("log", "-log"),
                flags.get("nosplash", "-nosplash"),
            ]

        return [str(binary)] + args

    def launch_cwd(self, project_path: Optional[str] = None) -> Optional[str]:
        """UE takes the project by switch, so the cwd is irrelevant."""
        return None

    def prepare_environment(self, **kwargs) -> dict[str, str]:
        """Environment for the launch, plus the persisted launch record.

        Two layers, deliberately separated:

        * pipeline context (whitelisted by ``dcc.yaml → pipeline.env_vars``) —
          what the bridge plugin reads;
        * engine settings (DDC, P4, render devices) — **not** here. Those belong
          in ``DefaultEngine.ini`` and command-line switches; an env var that
          silently overrides a project setting is undebuggable.
        """
        env = self.parse_env_file()

        for key in self.get_pipeline_env_keys():
            if key in kwargs:
                env[key] = str(kwargs[key])

        for key, value in self.env_vars_config.items():
            if key in kwargs:
                env[key] = str(kwargs[key])

        # The launch record: env is only the first hop (the editor re-execs
        # itself on module changes, and commandlets never see the launcher).
        if self._context_path and self._launch_id:
            record = {
                "launch_id": self._launch_id,
                "engine_version": self._engine_version,
                "uproject": self._uproject,
                "log": str(self._log_path),
                "context": {k: v for k, v in kwargs.items() if v not in (None, "")},
            }
            try:
                with open(self._context_path, "w", encoding="utf-8") as fh:
                    json.dump(record, fh, indent=2, ensure_ascii=False)
                env["PIPELINE_CONTEXT_FILE"] = str(self._context_path)
                env["PIPELINE_LAUNCH_ID"] = self._launch_id
            except OSError as exc:                      # never block a launch on this
                _log.warning("Could not write launch record %s: %s",
                             self._context_path, exc)

        return env
