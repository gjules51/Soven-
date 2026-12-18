"""
SOVEN token store

Saves a freshly issued refresh token for the local connect scripts
(get_youtube_token.py, get_tiktok_token.py) without ever printing it.

    github (default)  `gh secret set NAME`, with the token sent on stdin, so it
                      never appears in a command line, shell history or file.
    env               the local .env file, written atomically with mode 0600.

Tokens are never put in GitHub Actions artifacts or logs: on a public
repository anyone signed in to GitHub can download a run's artifacts.
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def save_to_github(name: str, value: str, repo: str = "", run=subprocess.run) -> None:
    """Store value as the repository secret `name` via the GitHub CLI."""

    if run is subprocess.run and not shutil.which("gh"):
        raise RuntimeError("The GitHub CLI (gh) is not installed. Install it and run "
                           "`gh auth login`, or use --save env.")
    command = ["gh", "secret", "set", name]
    if repo:
        command += ["--repo", repo]
    result = run(command, input=value, text=True, capture_output=True)
    if result.returncode != 0:
        # gh never echoes the secret body; show only its first error line.
        detail = (result.stderr or "").strip().splitlines()[:1]
        raise RuntimeError(f"gh secret set {name} failed: {detail[0] if detail else result.returncode}")


def save_to_env(env_path: Path, key: str, value: str) -> None:
    """Set key=value in env_path atomically, keeping other lines; file mode 0600."""

    env_path = Path(env_path)
    lines = env_path.read_text().splitlines() if env_path.exists() else []
    new_line = f'{key}="{value}"'
    out, replaced = [], False
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith(f"{key}=") or stripped.startswith(f"export {key}="):
            if not replaced:
                out.append(new_line)
                replaced = True
            continue  # drop duplicates
        out.append(line)
    if not replaced:
        out.append(new_line)

    fd, tmp = tempfile.mkstemp(dir=env_path.parent, prefix=".env.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write("\n".join(out) + "\n")
        os.replace(tmp, env_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    os.chmod(env_path, 0o600)


def save(name: str, value: str, where: str, repo: str = "", env_path: Path = None) -> str:
    """Save the token; return a safe description of where it went."""

    if where == "github":
        save_to_github(name, value, repo)
        return f"GitHub secret {name}" + (f" in {repo}" if repo else "")
    if where == "env":
        save_to_env(env_path, name, value)
        return f"{name} in {env_path} (permissions 600)"
    raise ValueError(f"Unknown destination: {where}")
