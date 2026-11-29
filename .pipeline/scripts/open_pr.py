
"""Copies the pipeline result into the data repository checkout, commits it and publishes it.

Copied: the JSON data files (KERNEL_FILES), the new icons of out/icons into large/, small/ and webp/. manifest.json
(the version stamp) is committed from the checkout itself, never copied: out/manifest.json belongs to the Kaggle kernel.

Publish modes: `pr` (default, a pull request for review), `merge` (pull request with auto-merge, the PR stays as an
audit trail) and `push` (straight to main). The branch is named ci/update-<KERNEL_VERSION>.
Needs GH_PAT or GITHUB_TOKEN and DATA_REPO (owner/name); without them nothing is published.

Usage: python .pipeline/scripts/open_pr.py [--repo data] [--out out] [--mode pr|merge|push]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = ROOT / ".pipeline"

# Copied from out/. manifest.json is deliberately excluded: the kernel writes its
# own manifest.json there (icon counts) and it would overwrite the version stamp.
KERNEL_FILES = ["items.json", "items.compact.json", "items.desc.json",
                "items.craft.json", "items.recycle.json"]

COMMIT_FILES = KERNEL_FILES + ["manifest.json"]


def run(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    """Runs a command in cwd, prints its first two words and ends the script with git's error when check is set and it fails."""
    proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    print("$", " ".join(args[:2]), "…")
    if check and proc.returncode != 0:
        sys.exit(f"git failed: {proc.stderr[-500:]}")
    return proc


def copy_delta(out: Path, repo: Path) -> list[Path]:
    """Copies the icon files of out/icons/<set>/ into <set>/ of the repository. Returns the destination files."""
    copied = []
    icons = out / "icons"
    if icons.is_dir():
        for sub in ("large", "small", "webp"):
            src_root = icons / sub
            if not src_root.is_dir():
                continue
            for src in src_root.rglob("*"):
                if not src.is_file():
                    continue
                dst = repo / sub / src.relative_to(src_root)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                copied.append(dst)
    return copied


def commit(repo: Path, title: str, body: str) -> str:
    """Commits the staged data files and icons on the update branch. Returns the branch name, or an empty string when
    nothing changed.
    """
    run(["git", "checkout", "-B", branch()], repo)
    # git add drops the whole pathspec list if one name matches nothing.
    existing = [f for f in COMMIT_FILES if (repo / f).exists()]
    run(["git", "add", "--"] + existing, repo, check=False)
    run(["git", "add", "large", "small", "webp"], repo, check=False)
    staged = run(["git", "diff", "--cached", "--name-only"], repo).stdout.split()
    if not staged:
        print("no changes — no PR needed")
        return ""
    run(["git", "-c", "user.name=github-actions[bot]", "-c", "user.email=actions@users.noreply.github.com",
         "commit", "-m", title, "-m", body], repo)
    return run(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo).stdout.strip()


def branch() -> str:
    """The update branch: ci/update-<KERNEL_VERSION>, or ci/update-local outside CI."""
    v = os.environ.get("KERNEL_VERSION", "local")
    return f"ci/update-{v}"


def publish(repo: Path, title: str, body: str, mode: str) -> None:
    """mode: pr (open for review), merge (open and auto-merge), push (commit to main).

    Auto-merge still leaves the branch and the PR behind as an audit trail; a
    direct push does not, and leaves nothing to roll back to but the previous
    commit.
    """
    token = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN", "")
    data_repo = os.environ.get("DATA_REPO", "")
    if not token or not data_repo:
        print("no GH_PAT or DATA_REPO - nothing will be published")
        return

    run(["git", "remote", "set-url", "origin",
         f"https://x-access-token:{token}@github.com/{data_repo}.git"], repo, check=False)

    if mode == "push":
        run(["git", "push", "origin", "HEAD:main"], repo)
        print(f"pushed directly to main")
        return

    run(["git", "push", "--force", "origin", branch()], repo)
    run(["gh", "pr", "create", "--repo", data_repo, "--base", "main",
         "--head", branch(), "--title", title, "--body", body], repo, check=False)

    if mode == "merge":
        merged = run(["gh", "pr", "merge", "--repo", data_repo, "--squash",
                      "--delete-branch", "--auto", branch()], repo, check=False)
        if merged.returncode != 0:
            print("auto-merge not accepted; the PR is open and needs a manual merge")
        else:
            print("auto-merge armed; the PR merges itself once required checks pass")


def summarize(out: Path, repo: Path) -> str:
    """The pull request text: icon count, the updated data files and the game version."""
    lines = []
    man = out / "manifest.json"
    if man.is_file():
        d = json.loads(man.read_text(encoding="utf-8"))
        lines.append(f"- icons added: {d.get('count', 0)} (upscale {d.get('upscaled', 0)} of {d.get('requested', 0)})")
    for f in KERNEL_FILES:
        p = out / f
        if p.is_file():
            lines.append(f"- updated `{f}`")
    stamp = repo / "manifest.json"
    if stamp.is_file():
        try:
            lines.append(f"- game version: `{json.loads(stamp.read_text(encoding='utf-8')).get('version')}`")
        except (OSError, json.JSONDecodeError):
            pass
    if not lines:
        lines.append("- no changes")
    return "\n".join(lines)


def main() -> int:
    """Copies, commits and publishes. Does nothing when there is no change."""
    ap = argparse.ArgumentParser(description="Copy artifacts and publish them")
    ap.add_argument("--repo", type=Path, default=ROOT / "data")
    ap.add_argument("--out", type=Path, default=ROOT / "out")
    ap.add_argument("--title", default="chore: refresh data from the game")
    ap.add_argument("--mode", choices=("pr", "merge", "push"),
                    default=os.environ.get("PUBLISH_MODE", "pr"),
                    help="pr: open for review; merge: open and auto-merge once checks pass; "
                         "push: commit straight to main (default pr, $PUBLISH_MODE)")
    args = ap.parse_args()

    repo = args.repo.resolve()
    out = args.out.resolve()
    if not (repo / ".git").is_dir():
        sys.exit(f"{repo} is not a git repository")

    if not out.is_dir():
        print(f"no output directory {out} — publishing the worktree as is")
        # Without the Kaggle output (no icon delta) the data files already sit in the checkout.
        out = repo                                                                          

    for f in KERNEL_FILES:
        src = out / f
        if src.is_file() and src.resolve() != (repo / f).resolve():
            shutil.copy2(src, repo / f)

    copied = copy_delta(out, repo)
    print(f"copied {len(copied)} icon files")

    body = (summarize(out, repo) + f"\n\nGenerated {datetime.now(timezone.utc).isoformat(timespec='seconds')}"
            f"\n\nKernel version: {os.environ.get('KERNEL_VERSION', 'local')}")
    b = commit(repo, args.title, body)
    if b:
        publish(repo, args.title, body, args.mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())