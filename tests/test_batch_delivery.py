"""Exercise the real CLI and filesystem with small synthetic overlays."""

import json
import os
import shutil
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from lowerthird import cli


def _row(output, **settings):
    return {
        "title": "Open arcs",
        "theme": "minimal-glass",
        "resolution": "640x360",
        "output": str(output),
        **settings,
    }


def _manifest(folder, *rows, name="jobs.json"):
    path = folder / name
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def _run(path):
    return cli.main(["batch", str(path), "-d", str(path.parent)])


def _fails(path):
    with pytest.raises(SystemExit) as exc:
        _run(path)
    assert exc.value.code == 2


def _approved(path):
    Image.new("RGBA", (640, 360), (55, 113, 191, 175)).save(path)
    return path.read_bytes()


@pytest.mark.parametrize(
    "bad",
    [
        _row("last.invalid"),
        _row("last.gif", fps=101),
        _row("last.mp4", resolution="641x360"),
        _row("last.png", time_s="NaN"),
        _row("last.png", hold_duration="Infinity"),
        _row("last.png", in_duration=-1),
        _row("last.png", fps=29.97),
        _row("last.png", scale="NaN"),
        _row("last.png", safe_margin_pct=50),
        _row("last.png", accent_color=42),
        _row("last.png", backdrop="unknown"),
        {"output": "last.png"},
        None,
    ],
)
def test_invalid_final_job_never_starts_first_render(tmp_path, monkeypatch, capsys, bad):
    out = tmp_path / "first.png"
    original = _approved(out)
    jobs = _manifest(tmp_path, _row(out), bad)
    render = Mock()
    monkeypatch.setattr(cli, "export_lowerthird", render)
    _fails(jobs)
    render.assert_not_called()
    assert "Job #2" in capsys.readouterr().err
    assert out.read_bytes() == original
    assert set(tmp_path.iterdir()) == {out, jobs}


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ("first.png", "./first.png"),
        ("first.png", "uncreated/../first.png"),
        ("first.png", "first.png/next.png"),
        ("first.png/next.png", "first.png"),
    ],
)
def test_duplicate_or_conflicting_targets_do_not_create_directories(
    tmp_path, monkeypatch, one, two
):
    jobs = _manifest(tmp_path, _row(one), _row(two))
    render = Mock()
    monkeypatch.setattr(cli, "export_lowerthird", render)
    _fails(jobs)
    render.assert_not_called()
    assert list(tmp_path.iterdir()) == [jobs]


@pytest.mark.parametrize("alias", ["direct", "symbolic", "hard"])
def test_manifest_with_media_extension_cannot_be_replaced(tmp_path, alias):
    destination = "jobs.png" if alias == "direct" else "alias.png"
    jobs = _manifest(tmp_path, _row(destination), name="jobs.png")
    original = jobs.read_bytes()
    try:
        if alias == "symbolic":
            (tmp_path / destination).symlink_to(jobs)
        elif alias == "hard":
            (tmp_path / destination).hardlink_to(jobs)
    except OSError:
        pytest.skip("Requested link type unavailable")
    _fails(jobs)
    assert jobs.read_bytes() == original
    assert (tmp_path / destination).samefile(jobs)


@pytest.mark.parametrize("kind", ["hard", "parent"])
def test_existing_output_aliases_are_detected_before_render(tmp_path, monkeypatch, kind):
    first = tmp_path / "first.png"
    old = _approved(first)
    try:
        if kind == "hard":
            alias = tmp_path / "linked.png"
            alias.hardlink_to(first)
        else:
            link = tmp_path / "alias"
            link.symlink_to(tmp_path, target_is_directory=True)
            alias = link / first.name
    except OSError:
        pytest.skip("Requested link type unavailable")
    jobs = _manifest(tmp_path, _row(first), _row(alias))
    render = Mock()
    monkeypatch.setattr(cli, "export_lowerthird", render)
    _fails(jobs)
    render.assert_not_called()
    assert first.samefile(alias)
    assert first.read_bytes() == old


def test_late_image_write_failure_keeps_both_previous_exports(tmp_path, monkeypatch, capsys):
    first, last = tmp_path / "first.png", tmp_path / "last.png"
    old = [_approved(first), _approved(last)]
    jobs = _manifest(tmp_path, _row(first), _row(last))
    save = Image.Image.save

    def interrupted(image, path, *args, **kwargs):
        if Path(path).name == last.name:
            Path(path).write_bytes(b"partial")
            raise OSError("No space left")
        return save(image, path, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", interrupted)
    _fails(jobs)
    messages = capsys.readouterr()
    assert "Exported" not in messages.out
    assert "Job #2" in messages.err and "last.png" in messages.err
    assert [first.read_bytes(), last.read_bytes()] == old
    assert set(tmp_path.iterdir()) == {first, last, jobs}


@pytest.mark.parametrize("failure", ["empty", "concurrent edit"])
def test_check_all_staged_results_before_publishing(tmp_path, monkeypatch, failure):
    first, last = tmp_path / "first.png", tmp_path / "last.png"
    previous = _approved(first)
    jobs = _manifest(tmp_path, _row(first), _row(last))

    def render(spec, path, **kwargs):
        if path.name == last.name:
            if failure == "empty":
                path.touch()
                return
            last.write_bytes(b"edited by another process")
        path.write_bytes(b"rendered")

    monkeypatch.setattr(cli, "export_lowerthird", render)
    _fails(jobs)
    assert first.read_bytes() == previous
    if failure == "empty":
        assert not last.exists()
    else:
        assert last.read_bytes() == b"edited by another process"


@pytest.mark.parametrize("interrupt", [False, True])
def test_failed_publish_restores_previous_files_and_removes_new_ones(
    tmp_path, monkeypatch, interrupt
):
    first, new, last = (tmp_path / name for name in ("first.png", "new.png", "last.png"))
    old = [_approved(first), _approved(last)]
    jobs = _manifest(tmp_path, _row(first), _row(new), _row(last))
    replace = Path.replace
    reached = []

    def publish(path, destination):
        if destination == last and path.name == last.name:
            reached.append(destination)
            assert first.read_bytes() != old[0] and new.exists()
            if interrupt:
                replace(path, destination)
                raise KeyboardInterrupt
            raise OSError("Cannot publish final frame")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", publish)
    if interrupt:
        with pytest.raises(KeyboardInterrupt):
            _run(jobs)
    else:
        _fails(jobs)
    assert reached == [last]
    assert [first.read_bytes(), last.read_bytes()] == old
    assert set(tmp_path.iterdir()) == {first, last, jobs}


def test_recovery_copy_survives_failed_rollback(tmp_path, monkeypatch, capsys):
    first, last = tmp_path / "first.png", tmp_path / "last.png"
    old = _approved(first)
    jobs = _manifest(tmp_path, _row(first), _row(last))
    replace = Path.replace

    def cannot_replace(path, destination):
        if destination == last or (destination == first and path.name == "previous"):
            raise PermissionError("Destination locked")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", cannot_replace)
    _fails(jobs)
    (backup,) = tmp_path.glob(".lowerthird-batch-*/previous")
    assert backup.read_bytes() == old
    assert str(backup.parent) in capsys.readouterr().err
    assert not last.exists()


def test_rollback_does_not_replace_a_concurrent_edit(tmp_path, monkeypatch):
    first, last = tmp_path / "first.png", tmp_path / "last.png"
    old = _approved(first)
    jobs = _manifest(tmp_path, _row(first), _row(last))
    replace = Path.replace

    def late_edit(path, destination):
        if destination == last:
            first.write_bytes(b"separate edit")
            raise OSError("Cannot publish last file")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", late_edit)
    _fails(jobs)
    assert first.read_bytes() == b"separate edit"
    (backup,) = tmp_path.glob(".lowerthird-batch-*/previous")
    assert backup.read_bytes() == old


@pytest.mark.parametrize("short_write", [True, False])
def test_backup_failure_keeps_the_originals(tmp_path, monkeypatch, short_write):
    first, last = tmp_path / "first.png", tmp_path / "last.png"
    old = [_approved(first), _approved(last)]
    jobs = _manifest(tmp_path, _row(first), _row(last))
    copy = shutil.copy2

    def no_space(source, destination):
        if source == last:
            if short_write:
                destination.write_bytes(b"partial")
                return destination
            raise OSError("No space left for backup")
        return copy(source, destination)

    monkeypatch.setattr(Path, "hardlink_to", Mock(side_effect=OSError("No link support")))
    monkeypatch.setattr(shutil, "copy2", no_space)
    _fails(jobs)
    assert [first.read_bytes(), last.read_bytes()] == old
    assert set(tmp_path.iterdir()) == {first, last, jobs}


def test_successful_batch_without_hardlink_support(tmp_path, monkeypatch, capsys):
    first = tmp_path / "first.png"
    previous = _approved(first)
    first.chmod(0o640)
    jobs = _manifest(
        tmp_path,
        _row(first, time_s=0, backdrop="transparent"),
        _row("sub/hold.PNG", scale=0.25),
    )
    manifest_bytes = jobs.read_bytes()
    monkeypatch.setattr(Path, "hardlink_to", Mock(side_effect=OSError("No link support")))
    assert _run(jobs) == 0
    assert capsys.readouterr().out.count("Exported") == 2
    assert first.read_bytes() != previous
    if os.name == "posix":
        assert first.stat().st_mode & 0o777 == 0o640
    with Image.open(first) as opening, Image.open(tmp_path / "sub/hold.PNG") as held:
        assert opening.size == held.size == (640, 360)
        assert opening.getchannel("A").getbbox() is None
        assert held.getchannel("A").getbbox() is not None
    assert jobs.read_bytes() == manifest_bytes
    assert not list(tmp_path.rglob(".lowerthird-*"))
