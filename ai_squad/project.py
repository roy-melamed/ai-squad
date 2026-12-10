"""Operate on committed blobs without changing the checkout, index or current branch."""
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import uuid


MAX_CONTEXT = 64000


def git(root, *args, data=None, index=None, absent=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    if index:
        env["GIT_INDEX_FILE"] = str(index)
    proc = subprocess.run(["git", "--literal-pathspecs", "-c", "core.hooksPath=" + os.devnull,
                           *args], cwd=root, env=env, input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=60)
    if absent and proc.returncode == 1:
        return None
    if proc.returncode:
        raise ValueError(f"git {args[0]} failed. Check the repository, commit and Git identity")
    return proc.stdout


def rev(root, name):
    return git(root, "rev-parse", "--verify", name + "^{commit}").decode().strip()


def branch(root, ref):
    result = git(root, "rev-parse", "--verify", "--quiet", ref, absent=True)
    return result.decode().strip() if result else None


def safe_name(path):
    if not isinstance(path, str) or not path or any(c in path for c in "\\:\0\r\n"):
        raise ValueError("expected a project-relative file")
    for part in path.split("/"):
        if (part in ("", ".", "..") or part.lower() in (".git", ".squad") or
                part.lower().startswith(".env") or part.endswith((" ", "."))):
            raise ValueError("choose regular files outside private and metadata directories")
    return path


def tree(root, sha):
    entries = {}
    for line in git(root, "ls-tree", "-rz", "--long", sha).split(b"\0"):
        if line:
            meta, name = line.split(b"\t", 1)
            mode, kind, oid, size = meta.decode().split()
            entries[name.decode()] = (mode, oid, int(size) if kind == "blob" else None)
    return entries


def context(root, sha, settings):
    entries = tree(root, sha)
    files, total = {}, 0
    for name in settings["read"] + settings["edit"]:
        safe_name(name)
        if name not in entries:
            if name in settings["read"]:
                raise ValueError(f"missing input in Git revision: {name}")
            files[name] = None
            continue
        mode, oid, size = entries[name]
        if mode not in ("100644", "100755") or size is None:
            raise ValueError("only regular files can be selected")
        total += size
        if total > MAX_CONTEXT:
            raise ValueError("choose fewer files (64 KB total context limit)")
        raw = git(root, "cat-file", "blob", oid)
        if b"\0" in raw:
            raise ValueError("choose text files")
        files[name] = raw.decode()
    return files


def commit(root, ref, parent, previous, changes, allowed, job):
    if not isinstance(changes, list) or not changes:
        raise ValueError("build must supply file replacements")
    seen = set()
    entries = tree(root, parent)
    with TemporaryDirectory() as tmp:
        index = Path(tmp) / "index"
        git(root, "read-tree", parent, index=index)
        for change in changes:
            name, content = safe_name(change["path"]), change["content"]
            if name not in allowed["edit"] or name in seen:
                raise ValueError("duplicate or unapproved output path")
            if not isinstance(content, str) or "\0" in content:
                raise ValueError("expected text file content")
            if any(other.startswith(name + "/") or name.startswith(other + "/")
                   for other in entries.keys() | seen):
                raise ValueError("cannot replace a directory or parent file")
            seen.add(name)
            mode = entries[name][0] if name in entries else "100644"
            if mode not in ("100644", "100755"):
                raise ValueError("refusing to replace non-regular file")
            oid = git(root, "hash-object", "-w", "--stdin", data=content.encode()).decode().strip()
            git(root, "update-index", "--add", "--cacheinfo", mode, oid, name, index=index)
        updated = git(root, "write-tree", index=index).decode().strip()
        if updated == git(root, "rev-parse", parent + "^{tree}").decode().strip():
            raise ValueError("build made no change")
        # Check the entire resulting prompt budget before making the ref visible.
        context(root, updated, allowed)
        sha = git(root, "commit-tree", updated, "-p", parent, "-m",
                  f"AI Squad candidate {job}").decode().strip()
        checked_out = git(root, "worktree", "list", "--porcelain").decode().splitlines()
        if f"branch {ref}" in checked_out:
            raise ValueError("candidate branch is checked out")
        git(root, "update-ref", ref, sha, previous or "0" * len(sha))
        return sha


def run_checks(root, sha, config, log):
    """Test a disposable copy of the exact tree. No checkout, host credentials or network."""
    image = config["image"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/:@-]*", image):
        raise ValueError("invalid local image name")
    entries = tree(root, sha)
    if len(entries) > 20000 or sum(size or 0 for _, _, size in entries.values()) > 256_000_000:
        raise ValueError("project exceeds the disposable test copy limit")
    with TemporaryDirectory() as tmp:
        dest = Path(tmp) / "src"
        dest.mkdir(mode=0o755)
        with subprocess.Popen(["git", "cat-file", "--batch"], cwd=root,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
            for name, (mode, oid, size) in entries.items():
                if mode not in ("100644", "100755"):
                    raise ValueError("automated test copies require regular Git files")
                target = dest / safe_name(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                reader.stdin.write((oid + "\n").encode())
                reader.stdin.flush()
                header = reader.stdout.readline().decode().strip()
                raw = reader.stdout.read(size)
                if header != f"{oid} blob {size}" or len(raw) != size or reader.stdout.read(1) != b"\n":
                    raise ValueError("incomplete Git blob")
                target.write_bytes(raw)
                target.chmod(int(mode[-3:], 8))
            reader.stdin.close()
            if reader.wait(timeout=10):
                raise ValueError("could not materialize Git revision")
        for directory, _, _ in os.walk(dest):
            Path(directory).chmod(0o755)
        name = "squad-check-" + uuid.uuid4().hex
        cmd = ["docker", "run", "--rm", "--pull=never", "--name", name, "--network=none",
               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--user=65534:65534", "--pids-limit=128", "--memory=768m", "--cpus=1",
               "--tmpfs=/tmp:rw,exec,nosuid,nodev,size=512m,mode=1777",
               "--mount", f"type=bind,src={dest},dst=/input,readonly", "--entrypoint", "/bin/sh",
               image, "-ec", 'mkdir /tmp/work && cp -R /input/. /tmp/work/ && cd /tmp/work && '
               'export HOME=/tmp && exec /bin/sh -ec "$1"', "checks", config["check"]]
        with log.open("wb") as out:
            try:
                result = subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, timeout=240)
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=15)
                raise ValueError("test container timed out") from None
        if result.returncode in (125, 126, 127):
            raise ValueError("test container or command unavailable. Inspect the local test log")
        return result.returncode
