"""Keep this fork in sync with upstream and update through the fork repository."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from typing import Any

import requests

UPSTREAM_REPOSITORY = "YunLiuZ/ok-Onmyoji"
FORK_REPOSITORY = "Diffelentor/ok-Onmyoji"
SYNC_WORKFLOW = "sync-upstream.yml"
GITHUB_API = "https://api.github.com"

_STABLE_TAG = re.compile(r"^v\d+(?:\.\d+){1,3}$")
_POST_TAG = re.compile(r"^(v\d+(?:\.\d+){1,3})-post(\d+)$")
_CREDENTIAL_TARGET = "ok-Onmyoji/forksync"
_RETRY_SECONDS = 6 * 60 * 60
_WAIT_SECONDS = 10 * 60

log = logging.getLogger("ok")


def start_background_update_check(instance_id: int = 1) -> None:
    """Run one fork synchronization check when the main instance starts."""
    if instance_id != 1:
        return
    if os.environ.get("OK_ONMYOJI_DISABLE_FORK_SYNC", "").lower() in {"1", "true", "yes"}:
        log.info("fork update check disabled by OK_ONMYOJI_DISABLE_FORK_SYNC")
        return

    threading.Thread(
        target=_check_in_background,
        name="ok-onmyoji-fork-update",
        daemon=True,
    ).start()


def _check_in_background() -> None:
    try:
        time.sleep(3)
        try:
            import pyappify
        except ImportError:
            log.info("fork update skipped: pyappify is not installed")
            return
        if not _uses_launcher(pyappify):
            log.info("fork update skipped: running from a source checkout")
            return

        current_tag = str(getattr(pyappify, "app_version", "") or "")
        upstream_tag = _latest_stable_upstream_tag()
        if not _upstream_is_newer(upstream_tag, current_tag):
            log.info(
                "fork update check: current %s already covers upstream %s",
                current_tag or "<unknown>",
                upstream_tag,
            )
            return

        target_tag = _latest_fork_post_tag(upstream_tag)
        if target_tag is None:
            if _retry_too_soon(upstream_tag):
                log.info("fork update check: upstream %s sync was attempted recently", upstream_tag)
                return
            token = _dispatch_sync(upstream_tag)
            _save_sync_attempt(upstream_tag)
            target_tag = _wait_for_fork_post_tag(upstream_tag, token)

        if target_tag is None:
            log.error(
                "fork update check: upstream %s is available, but fork synchronization "
                "did not produce a tag; keeping the current version",
                upstream_tag,
            )
            return

        log.info("fork update check: updating %s -> %s from %s", current_tag, target_tag, FORK_REPOSITORY)
        pyappify.update_to_version(target_tag)
    except Exception:
        log.exception("fork update check failed; the current version will continue to run")


def _uses_launcher(pyappify_module: Any) -> bool:
    """Support both PyAppify 1.x and 2.x public module layouts."""
    for owner in (
        pyappify_module,
        getattr(pyappify_module, "updates", None),
    ):
        uses_launcher = getattr(owner, "uses_launcher", None)
        if callable(uses_launcher):
            return bool(uses_launcher())
    return bool(
        getattr(pyappify_module, "pyappify_version", None)
        or getattr(pyappify_module, "pyappify_executable", None)
    )


def _session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "Accept": "application/vnd.github+json",
            "User-Agent": "ok-Onmyoji-fork-updater",
            "X-GitHub-Api-Version": "2022-11-28",
        }
    )
    return session


def _get_json(path: str, *, token: str | None = None) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = _session().get(
        f"{GITHUB_API}{path}",
        headers=headers,
        timeout=15,
    )
    response.raise_for_status()
    return response.json()


def _latest_stable_upstream_tag() -> str:
    try:
        payload = _get_json(f"/repos/{UPSTREAM_REPOSITORY}/releases/latest")
        tag = str(payload.get("tag_name") or "")
        if _STABLE_TAG.fullmatch(tag):
            return tag
    except requests.RequestException as error:
        log.warning("fork update check: latest upstream release query failed: %s", error)

    tags = _get_json(f"/repos/{UPSTREAM_REPOSITORY}/tags?per_page=100")
    stable_tags = [str(item.get("name") or "") for item in tags]
    stable_tags = [tag for tag in stable_tags if _STABLE_TAG.fullmatch(tag)]
    if not stable_tags:
        raise RuntimeError("upstream repository has no stable release tag")
    return max(stable_tags, key=_version_tuple)


def _latest_fork_post_tag(upstream_tag: str) -> str | None:
    refs = _get_json(
        f"/repos/{FORK_REPOSITORY}/git/matching-refs/tags/{upstream_tag}-post",
    )
    return _highest_post_tag(refs, upstream_tag)


def _highest_post_tag(refs: Any, upstream_tag: str) -> str | None:
    candidates: list[tuple[int, str]] = []
    for item in refs:
        tag = str(item.get("ref") or "").removeprefix("refs/tags/")
        match = _POST_TAG.fullmatch(tag)
        if match and match.group(1) == upstream_tag:
            candidates.append((int(match.group(2)), tag))
    return max(candidates)[1] if candidates else None


def _wait_for_fork_post_tag(upstream_tag: str, token: str | None = None) -> str | None:
    deadline = time.monotonic() + _WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            refs = _get_json(
                f"/repos/{FORK_REPOSITORY}/git/matching-refs/tags/{upstream_tag}-post",
                token=token,
            )
            tag = _highest_post_tag(refs, upstream_tag)
            if tag:
                return tag
        except requests.RequestException as error:
            log.warning("fork update check: waiting for %s failed: %s", upstream_tag, error)
        time.sleep(10)
    return None


def _dispatch_sync(upstream_tag: str) -> str:
    token = _github_token()
    if not token:
        raise RuntimeError(
            "cannot trigger fork synchronization: GitHub credential was not found; "
            "run tools/configure_fork_sync.py or set OK_ONMYOJI_FORK_SYNC_TOKEN"
        )
    response = _session().post(
        f"{GITHUB_API}/repos/{FORK_REPOSITORY}/actions/workflows/{SYNC_WORKFLOW}/dispatches",
        headers={"Authorization": f"Bearer {token}"},
        json={"ref": "master", "inputs": {"upstream_tag": upstream_tag}},
        timeout=15,
    )
    if response.status_code == 204:
        return token
    detail = response.text[:500]
    raise RuntimeError(
        f"GitHub rejected the fork synchronization request ({response.status_code}): {detail}"
    )


def _github_token() -> str | None:
    for name in (
        "OK_ONMYOJI_FORK_SYNC_TOKEN",
        "GH_TOKEN",
        "GITHUB_TOKEN",
    ):
        value = os.environ.get(name, "").strip()
        if value:
            return value

    try:
        import win32cred

        credential = win32cred.CredRead(
            _CREDENTIAL_TARGET,
            win32cred.CRED_TYPE_GENERIC,
        )
        blob = credential.get("CredentialBlob") or b""
        return blob.decode("utf-8").strip() or None
    except Exception:
        return _git_credential_token()


def _git_credential_token() -> str | None:
    env = os.environ.copy()
    env.update(
        {
            "GCM_INTERACTIVE": "Never",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    try:
        completed = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for line in completed.stdout.splitlines():
        if line.startswith("password="):
            return line.partition("=")[2].strip() or None
    return None


def _state_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    directory = os.path.join(base, "ok-Onmyoji")
    os.makedirs(directory, exist_ok=True)
    return os.path.join(directory, "fork-sync.json")


def _load_state() -> dict[str, Any]:
    try:
        with open(_state_path(), "r", encoding="utf-8") as state_file:
            state = json.load(state_file)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _retry_too_soon(upstream_tag: str) -> bool:
    state = _load_state()
    if state.get("tag") != upstream_tag:
        return False
    try:
        attempted = datetime.fromisoformat(str(state.get("attempted_at") or ""))
    except ValueError:
        return False
    if attempted.tzinfo is None:
        attempted = attempted.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - attempted).total_seconds() < _RETRY_SECONDS


def _save_sync_attempt(upstream_tag: str) -> None:
    try:
        with open(_state_path(), "w", encoding="utf-8") as state_file:
            json.dump(
                {
                    "tag": upstream_tag,
                    "attempted_at": datetime.now(timezone.utc).isoformat(),
                },
                state_file,
            )
    except OSError:
        log.warning("fork update check: could not save synchronization retry state")


def _version_tuple(tag: str) -> tuple[int, ...]:
    match = re.search(r"(\d+(?:\.\d+){1,3})", tag)
    if not match:
        return (0,)
    return tuple(int(part) for part in match.group(1).split("."))


def _upstream_is_newer(upstream_tag: str, current_tag: str) -> bool:
    current_base = _POST_TAG.sub(r"\1", current_tag)
    return _version_tuple(upstream_tag) > _version_tuple(current_base)
