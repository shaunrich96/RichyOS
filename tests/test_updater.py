"""richy-update richyos: the installed richy-* packages follow the ones published from the repository."""
import functools
import http.server
import os
import pwd
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from richy import updater

ROOT = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def folders(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "WORK", tmp_path / "work")
    monkeypatch.setattr(updater, "PACMAN_DB", tmp_path / "pacman")
    monkeypatch.setattr(updater, "RUN_USER", tmp_path / "run-user")
    (tmp_path / "pacman/local").mkdir(parents=True)


class FakePacman:
    """Stands in for pacman, vercmp and the rest. `fail` lists the operations that exit with an error."""
    def __init__(self, installed, published, depends=None, fail=()):
        self.installed, self.published, self.depends, self.fail, self.calls = installed, published, depends or {}, fail, []

    def __call__(self, argv):
        self.calls.append(list(argv))
        if argv[0] == "vercmp":
            a, b = (int(v.rsplit("-", 1)[1]) for v in argv[1:])
            return 0, f"{(a > b) - (a < b)}\n"
        op = next((a for a in argv if a in ("-Syy", "-Sl", "-Si", "-Q", "-Swdd", "-U")), "")
        if op in self.fail:
            return 1, ""
        if op == "-Sl":
            return 0, "".join(f"richy {n} {v} [installed: x]\n" for n, v in self.published.items())
        if op == "-Q":
            return 0, "".join(f"{n} {v}\n" for n, v in self.installed.items())
        if op == "-Si":
            names = [a.removeprefix("richy/") for a in argv if a.startswith("richy/")]
            return 0, "".join(f"Name            : {n}\nDepends On      : {self.depends.get(n, 'None')}\n\n" for n in names)
        if op == "-Swdd":
            for a in argv:
                if a.startswith("richy/"):
                    (updater.WORK / "pkgs" / (a.removeprefix("richy/") + ".pkg.tar.zst")).touch()
        return 0, ""

    def installs(self):
        return [[Path(a).name.removesuffix(".pkg.tar.zst") for a in c if ".pkg.tar" in a] for c in self.calls if "-U" in c]


def test_only_our_own_outdated_packages_are_installed():
    p = FakePacman({"richy-shell": "1-5", "richy-apps": "1-7", "pcsx2": "1-1", "linux": "1-1"},
                   {"richy-shell": "1-7", "richy-apps": "1-7", "richy-plymouth": "1-7", "pcsx2": "1-9"})
    result, text = updater.update_richyos(p)
    assert result == "updated" and "richy-shell 1-7" in text
    assert p.installs() == [["richy-shell"]]       # not pcsx2 (built against newer libraries), not one nobody installed


def test_a_newer_local_version_is_never_downgraded():
    p = FakePacman({"richy-shell": "1-9"}, {"richy-shell": "1-7"})
    assert updater.update_richyos(p) == ("current", "") and p.installs() == []


def test_a_new_richyos_package_that_an_update_needs_comes_along():
    p = FakePacman({"richy-apps": "1-1"}, {"richy-apps": "1-2", "richy-new": "1-2", "richy-newer": "1-2"},
                   {"richy-apps": "steam  richy-new>=1", "richy-new": "richy-newer"})
    assert updater.update_richyos(p)[0] == "updated"
    assert p.installs() == [["richy-apps", "richy-new", "richy-newer"]]


def test_the_real_pacman_database_is_never_refreshed_on_its_own():
    p = FakePacman({"richy-shell": "1-5"}, {"richy-shell": "1-7"})
    updater.update_richyos(p)
    for c in p.calls:
        if any(a.startswith("-S") for a in c):
            assert c[c.index("--dbpath") + 1] == str(updater.WORK / "db"), c


@pytest.mark.parametrize("step", ["-Syy", "-Si", "-Swdd"])
def test_a_failed_download_is_tried_again_and_changes_nothing(step):
    p = FakePacman({"richy-shell": "1-5"}, {"richy-shell": "1-7"}, fail=[step])
    assert updater.update_richyos(p)[0] == "retry" and p.installs() == []
    assert updater.auto(p, updater.Config(False, False, True)) == 1


def test_a_busy_pacman_is_tried_again():
    (updater.PACMAN_DB / "db.lck").touch()
    p = FakePacman({"richy-shell": "1-5"}, {"richy-shell": "1-7"})
    assert updater.update_richyos(p)[0] == "retry" and p.installs() == []


def test_a_refused_install_tells_the_user_and_waits_for_the_next_day(monkeypatch):
    told = []
    monkeypatch.setattr(updater, "notify_users", lambda run, title, text: told.append(text))
    p = FakePacman({"richy-shell": "1-5"}, {"richy-shell": "1-7"}, fail=["-U"])
    assert updater.auto(p, updater.Config(False, False, True)) == 0
    assert len(told) == 1 and "sudo richy-update system" in told[0]


def test_auto_leaves_richyos_alone_when_switched_off(tmp_path):
    conf = tmp_path / "update.conf"
    conf.write_text("AUTO_RICHYOS=false\nAUTO_FLATPAK=false\n")
    p = FakePacman({"richy-shell": "1-5"}, {"richy-shell": "1-7"})
    assert updater.auto(p, updater.load_config(conf)) == 0 and p.calls == []
    assert updater.load_config(tmp_path / "missing").auto_richyos and \
        updater.load_config(ROOT / "pkgs/richy-apps/data/update.conf").auto_richyos


def test_logged_in_people_get_the_notification(monkeypatch):
    for uid in ("1000", "120", "4242"):
        (updater.RUN_USER / uid).mkdir(parents=True)
        (updater.RUN_USER / uid / "bus").touch()
    people = {1000: "shaun", 120: "sddm"}

    def getpwuid(uid):
        return pwd.struct_passwd((people[uid], "x", uid, uid, "", "/", "/bin/sh"))
    monkeypatch.setattr(pwd, "getpwuid", getpwuid)
    p = FakePacman({}, {})
    updater.notify_users(p, "title", "text")
    assert len(p.calls) == 1                                       # not the login screen's user, not an unknown one
    assert p.calls[0][:4] == ["runuser", "-u", "shaun", "--"] and p.calls[0][-2:] == ["title", "text"]


def test_the_daily_check_does_not_announce_what_the_timer_installs_itself():
    run = lambda argv: (0, "richy-shell 1-5 -> 1-7\nmesa 1 -> 2\n")      # noqa: E731
    assert updater.check_report(run, {}, None, None, skip_richyos=True)["system"] == ["mesa 1 -> 2"]
    assert len(updater.check_report(run, {}, None, None)["system"]) == 2


def test_dry_run_touches_nothing(capsys):
    assert updater.main(["richyos", "--dry-run"]) == 0
    assert "-Syy" in capsys.readouterr().out and not updater.WORK.exists()


def test_installer_and_updater_use_the_same_address():
    finish = (ROOT / "iso/airootfs/usr/local/bin/richy-finish-install").read_text()
    assert f'repo_url="{updater.REPO_URL}"' in finish


# ---- release numbers -------------------------------------------------------------------------------------------------

def pkgrel(pkgbuild, **env):
    out = subprocess.run(["bash", "-c", 'source "$1"; echo "$pkgrel"', "bash", str(pkgbuild)], capture_output=True, text=True,
                         env={"PATH": os.environ["PATH"], **env})
    return out.stdout.strip()


def test_every_package_takes_its_release_number_from_the_build():
    for pkgbuild in (ROOT / "pkgs").glob("*/PKGBUILD"):
        assert pkgrel(pkgbuild, RICHY_PKGREL="123") == "123" and pkgrel(pkgbuild) == "1", pkgbuild


def test_the_release_number_is_the_commit_count_and_a_shallow_clone_is_refused(tmp_path):
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    src, bin_ = tmp_path / "src", tmp_path / "bin"
    (src / "pkgs/ours").mkdir(parents=True)
    (src / "pkgs/ours/x").touch()
    (src / "iso").mkdir()
    (src / "iso/aur-packages.txt").touch()
    shutil.copy(ROOT / "build.sh", src)
    bin_.mkdir()
    for name, body in {"id": "echo 1000", "makepkg": 'echo "rel=$RICHY_PKGREL"; touch "$PKGDEST/a.pkg.tar.zst"',
                       "repo-add": ":"}.items():
        (bin_ / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_ / name).chmod(0o755)
    subprocess.run([*git, "init", "-q", str(src)], check=True)
    subprocess.run([*git, "-C", str(src), "add", "."], check=True)
    for i in range(3):
        subprocess.run([*git, "-C", str(src), "commit", "-q", "--allow-empty", "-m", str(i)], check=True)
    subprocess.run([*git, "clone", "-q", "--depth", "1", f"file://{src}", str(tmp_path / "shallow")], check=True)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "RICHY_BUILD_DIR": str(tmp_path / "out")}
    env.pop("RICHY_PKGREL", None)

    def repo(tree):
        return subprocess.run(["bash", str(tree / "build.sh"), "repo"], capture_output=True, text=True, env=env)
    assert "rel=3\n" in repo(src).stdout
    r = repo(tmp_path / "shallow")
    assert r.returncode != 0 and "shallow" in r.stderr


# ---- the real pacman, against a small repository on a local web server -----------------------------------------------

@pytest.mark.skipif(os.geteuid() != 0 or not all(map(shutil.which, ("pacman", "repo-add", "vercmp", "zstd", "bsdtar"))),
                    reason="needs pacman and root")
def test_a_real_pacman_updates_from_a_published_repository(tmp_path, monkeypatch):
    site, root, db, bin_ = tmp_path / "site", tmp_path / "root", updater.PACMAN_DB, tmp_path / "bin"
    for d in (site, root, bin_):
        d.mkdir()
    conf = tmp_path / "system.conf"
    conf.write_text("[options]\nArchitecture = auto\nSigLevel = Optional TrustAll\n")
    real = shutil.which("pacman")
    # what the updater asks of the system's pacman goes to a throwaway root instead
    (bin_ / "pacman").write_text(f'#!/bin/sh\ncase "$1" in -U|-Q) set -- --root {root} --dbpath {db} --config {conf} '
                                 f'--cachedir {tmp_path}/cache "$@" ;; esac\nexec {real} "$@"\n')
    (bin_ / "systemd-inhibit").write_text('#!/bin/sh\nwhile [ "${1#--}" != "$1" ]; do shift; done\nexec "$@"\n')
    for f in bin_.iterdir():
        f.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")

    def package(name, rel, folder, depends=(), backup=""):
        tree = tmp_path / "tree"
        shutil.rmtree(tree, ignore_errors=True)
        (tree / "etc").mkdir(parents=True)
        (tree / f"etc/{name}").write_text(f"release {rel}\n")
        info = f"pkgname = {name}\npkgver = 1.0-{rel}\npkgdesc = t\nurl = t\nbuilddate = 1\npackager = t\nsize = 1\narch = any\n"
        info += "".join(f"depend = {d}\n" for d in depends) + (f"backup = {backup}\n" if backup else "")
        (tree / ".PKGINFO").write_text(info)
        out = folder / f"{name}-1.0-{rel}-any.pkg.tar.zst"
        subprocess.run(["tar", "--zstd", "-cf", str(out), "-C", str(tree), ".PKGINFO", "etc"], check=True)
        return out

    old = tmp_path / "old"
    old.mkdir()
    first = [str(package(n, 9, old, backup=f"etc/{n}")) for n in ("richy-shell", "richy-apps", "pcsx2")]
    subprocess.run(["pacman", "-U", "--noconfirm", *first], check=True)
    (root / "etc/richy-apps").write_text("my own settings\n")
    published = [package("richy-shell", 10, site, ["richy-new"]), package("richy-apps", 10, site, backup="etc/richy-apps"),
                 package("richy-new", 10, site), package("pcsx2", 10, site)]
    subprocess.run(["repo-add", "-q", str(site / "richy.db.tar.zst"), *map(str, published)], check=True)

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    handler.func.log_message = lambda *a: None
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(updater, "REPO_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setenv("no_proxy", "127.0.0.1")

        def versions():
            return dict(l.split() for l in subprocess.run(["pacman", "-Q"], capture_output=True, text=True).stdout.splitlines())
        # a damaged file on the server: nothing is installed
        good = published[0].read_bytes()
        published[0].write_bytes(good[:-1] + b"x")
        assert updater.update_richyos(updater.default_run)[0] == "retry"
        assert versions() == {"richy-shell": "1.0-9", "richy-apps": "1.0-9", "pcsx2": "1.0-9"}
        published[0].write_bytes(good)

        result, text = updater.update_richyos(updater.default_run)
        assert result == "updated", text
        assert versions() == {"richy-shell": "1.0-10", "richy-apps": "1.0-10", "richy-new": "1.0-10", "pcsx2": "1.0-9"}
        assert (root / "etc/richy-shell").read_text() == "release 10\n"
        assert (root / "etc/richy-apps").read_text() == "my own settings\n"
        assert updater.update_richyos(updater.default_run) == ("current", "")
        server.shutdown()
    assert updater.update_richyos(updater.default_run)[0] == "retry"       # the server is gone: offline
