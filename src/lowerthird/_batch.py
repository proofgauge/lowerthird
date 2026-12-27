"""Prepare a complete batch before replacing any of its previous exports."""

from __future__ import annotations

import shutil
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp


@dataclass(frozen=True)
class _FileState:
    identity: tuple[int, int]
    size: int
    modified_ns: int
    permissions: int


def _file_state(path: Path) -> _FileState | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Choose a regular output file: {path}")
    return _FileState(
        (info.st_dev, info.st_ino), info.st_size, info.st_mtime_ns, info.st_mode & 0o777
    )


def _check_paths(manifest: Path, outputs: list[Path]) -> list[tuple[Path, _FileState | None]]:
    """Check aliases, hard links and file/directory conflicts before creating directories."""
    source = manifest.stat()
    names = {manifest.resolve(strict=True)}
    identities = {(source.st_dev, source.st_ino)}
    directories: set[Path] = set()
    plan = []
    for output in outputs:
        # Resolve the parent only. A final symlink must be rejected even
        # when it points to a valid regular file.
        path = output.parent.resolve() / output.name
        before = _file_state(path)
        if path in names or (before and before.identity in identities):
            raise ValueError(
                f"Batch outputs must differ from the manifest and each other: {output}"
            )
        if path in directories or any(parent in names for parent in path.parents):
            raise ValueError(f"Batch output also requested as a directory: {output}")
        if any(p.is_symlink() and not p.is_dir() for p in output.parents):
            raise ValueError(f"Broken output directory link: {output}")
        names.add(path)
        directories.update(path.parents)
        if before:
            identities.add(before.identity)
        plan.append((path, before))
    return plan


@dataclass(frozen=True)
class _Delivery:
    target: Path
    before: _FileState | None
    staged: Path

    @property
    def backup(self) -> Path:
        return self.staged.parent / "previous"

    def check_target(self) -> None:
        if _file_state(self.target) != self.before:
            raise RuntimeError(f"Batch destination changed during rendering: {self.target}")

    def check_staged(self) -> _FileState:
        result = _file_state(self.staged)
        if not result or not result.size:
            raise RuntimeError(f"No data produced for {self.target}")
        return result

    def prepare(self) -> None:
        self.check_staged()
        self.check_target()
        if self.before:
            # A link preserves the original inode and costs no extra file data.
            # Some volumes only allow regular copies.
            try:
                self.backup.hardlink_to(self.target)
            except OSError:
                shutil.copy2(self.target, self.backup)
            if self.backup.stat().st_size != self.before.size:
                raise OSError(f"Incomplete recovery copy for {self.target}")
            self.staged.chmod(self.before.permissions)

    def restore(self, published: _FileState) -> None:
        if self.staged.exists():
            return  # The replacement did not happen.
        if _file_state(self.target) != published:
            raise OSError("Output changed after publication")
        if self.before:
            self.backup.replace(self.target)
        else:
            self.target.unlink(missing_ok=True)


@contextmanager
def staged_batch(manifest: Path, outputs: list[Path]) -> Iterator[list[Path]]:
    """Publish by same-filesystem renames and undo completed replacements on failure."""
    plan = _check_paths(manifest, outputs)
    deliveries: list[_Delivery] = []
    keep: set[Path] = set()
    try:
        for path, before in plan:
            path.parent.mkdir(parents=True, exist_ok=True)
            folder = Path(mkdtemp(prefix=".lowerthird-batch-", dir=path.parent))
            deliveries.append(_Delivery(path, before, folder / path.name))

        yield [item.staged for item in deliveries]

        for item in deliveries:
            item.prepare()

        attempted: list[tuple[_Delivery, _FileState]] = []
        try:
            for item in deliveries:
                item.check_target()
                attempted.append((item, item.check_staged()))
                item.staged.replace(item.target)
        except BaseException as error:
            # A second interrupt during rollback must leave recovery copies.
            keep.update(item.staged.parent for item, _ in attempted)
            failures = []
            for item, published in reversed(attempted):
                try:
                    item.restore(published)
                except (OSError, ValueError) as exc:
                    message = f"{item.target} ({exc})"
                    if item.before:
                        message += f", previous file at {item.backup}"
                    failures.append(message)
                else:
                    keep.discard(item.staged.parent)
            if failures:
                raise RuntimeError("Could not roll back " + ", ".join(failures)) from error
            raise
    finally:
        for item in deliveries:
            if item.staged.parent not in keep:
                shutil.rmtree(item.staged.parent, ignore_errors=True)
