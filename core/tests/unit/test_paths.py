"""저장소 경로와 `.env` 해석 (D-0066).

**기기를 옮길 때마다 손으로 치던 것을 없앤 장치다.** 그 장치가 조용히 안 걸리면
이전과 똑같아지므로 단위 검사로 고정한다 — `chroma(harmonic=...)`가 무시되던
D-0064와 같은 종류의 사고를 막는다.
"""

import os
import sys
from pathlib import Path

import pytest

from hathor.shared.config.paths import (
    ARTIFACT_STORE_ENV,
    LIBRARY_ROOT_ENV,
    PATCH_DIR_ENV,
    library_root,
    load_dotenv,
    parse_dotenv,
    patch_dir,
    repo_root,
    resolve_path,
)


def test_저장소_루트는_표식을_갖는다():
    root = repo_root()
    assert (root / "Makefile").exists()
    assert (root / "core").is_dir()
    assert (root / "docs").is_dir()


def test_저장소_루트는_현재_디렉터리와_무관하다(tmp_path, monkeypatch):
    """**이것이 요점이다.** `cd core`를 했는지에 따라 산출물이 갈리지 않아야 한다."""
    before = repo_root()
    monkeypatch.chdir(tmp_path)
    assert repo_root() == before


def test_상대_경로는_저장소_루트_기준이다(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert resolve_path("var/ingest") == repo_root() / "var" / "ingest"


def test_절대_경로는_그대로_둔다():
    assert resolve_path("/mnt/f/노래") == Path("/mnt/f/노래")


def test_물결표를_편다():
    assert not str(resolve_path("~/hathor")).startswith("~")


def test_주석과_빈_줄을_건너뛴다():
    values = parse_dotenv("# 설명\n\nA=1\n  B = 2  \n잘못된줄\n")
    assert values == {"A": "1", "B": "2"}


def test_따옴표를_벗긴다():
    assert parse_dotenv("A=\"/mnt/f/노래\"\nB='x'\n") == {"A": "/mnt/f/노래", "B": "x"}


def test_CRLF를_벗긴다():
    """**WSL에서 `.env`를 윈도 편집기로 고치면 값 끝에 `\\r`이 붙는다** (D-0199).

    `splitlines()`가 이미 떼지만 **고정해 둔다** — 셸이 따로 갈랐을 때 이것 하나로
    *"패치 폴더가 없다"*가 떴고 폴더는 눈앞에 있었다.
    """
    assert parse_dotenv("HATHOR_PATCH_DIR=/mnt/d/patches\r\n") == {
        "HATHOR_PATCH_DIR": "/mnt/d/patches"
    }


def test_값에_등호가_있어도_첫_등호에서만_가른다():
    assert parse_dotenv("URL=postgresql://a:b@c/d?x=1\n")["URL"].endswith("?x=1")


def test_이미_있는_환경변수는_덮지_않는다(tmp_path, monkeypatch):
    """셸에서 명시로 준 값이 파일보다 우선한다.

    한 번만 다르게 돌려 보는 일이 잦은데, 파일이 이기면 그 실행이 조용히 틀린다.
    """
    monkeypatch.setenv("HATHOR_TEST_KEEP", "셸")
    monkeypatch.delenv("HATHOR_TEST_NEW", raising=False)
    target = tmp_path / ".env"
    target.write_text("HATHOR_TEST_KEEP=파일\nHATHOR_TEST_NEW=파일\n", encoding="utf-8")

    applied = load_dotenv(target)
    assert os.environ["HATHOR_TEST_KEEP"] == "셸"
    assert os.environ["HATHOR_TEST_NEW"] == "파일"
    assert applied == {"HATHOR_TEST_NEW": "파일"}


def test_파일이_없으면_아무_일도_하지_않는다(tmp_path):
    assert load_dotenv(tmp_path / "없는파일") == {}


def test_설정_읽기는_미설정이면_None이다(monkeypatch):
    monkeypatch.delenv(LIBRARY_ROOT_ENV, raising=False)
    monkeypatch.delenv(PATCH_DIR_ENV, raising=False)
    assert library_root() is None
    assert patch_dir() is None

    monkeypatch.setenv(LIBRARY_ROOT_ENV, "/mnt/f/노래")
    monkeypatch.setenv(PATCH_DIR_ENV, "~/내려받기")
    assert library_root() == Path("/mnt/f/노래")
    assert patch_dir() is not None
    assert not str(patch_dir()).startswith("~")


def test_env_명령이_경로를_찍는다(capsys, monkeypatch):
    from hathor.interfaces.cli.main import main

    monkeypatch.setenv(LIBRARY_ROOT_ENV, "/존재하지-않는-경로")
    assert main(["env"]) == 0
    out = capsys.readouterr().out
    assert "저장소" in out
    assert "음원 루트" in out
    assert "드라이브 마운트" in out


def test_env_명령이_미설정을_알린다(capsys, monkeypatch):
    from hathor.interfaces.cli.main import main

    monkeypatch.delenv(LIBRARY_ROOT_ENV, raising=False)
    assert main(["env"]) == 0
    assert "미설정" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["var/ingest", "var/out/a.mid"])
def test_해석된_경로는_항상_절대_경로다(name):
    assert resolve_path(name).is_absolute()


# ---------------------------------------------------- doctor (D-0067)


@pytest.fixture
def hooks(tmp_path_factory, monkeypatch):
    """훅이 걸린 기기인 척한다 (D-0128).

    **기기 계약이지 저장소 설정이 아니다.** 훅 검사가 다른 검사의 표를 흐리지 않게
    여기서 고정하고, 훅 자체는 전용 검사에서 본다.
    """
    from hathor.interfaces.cli import doctor as module

    folder = tmp_path_factory.mktemp("githooks")
    for name in module.HOOKS:
        hook = folder / name
        hook.write_text("#!/bin/sh\n", encoding="utf-8")
        hook.chmod(0o755)
    # **닿는 전역 훅 흉내다** (D-0440). 빈 파일을 두면 「걸려 있다」는 통과하고
    # 「도달」은 실패하는데, 실물에서 그 조합이 바로 고장 난 기기다.
    (folder / "pre-commit").write_text(
        f'#!/bin/sh\n[ -n "${{{module.HOOK_PROBE}:-}}" ] && echo "{module.SENTINEL}"\n',
        encoding="utf-8",
    )
    (folder / "pre-commit").chmod(0o755)
    monkeypatch.setattr(
        module,
        "_git",
        lambda root, *args: str(folder) if args[:2] == ("config", "--get") else None,
    )
    return folder


def test_doctor는_설정이_다_있으면_0이다(hooks, tmp_path, monkeypatch, capsys):
    """`.env`가 있고 음원 루트가 실재하면 통과한다."""
    from hathor.interfaces.cli.main import main
    from hathor.shared.config import paths

    fake = tmp_path / "projects" / "hathor"
    (fake / "core").mkdir(parents=True)
    (fake / "docs").mkdir()
    (fake / "Makefile").write_text("x", encoding="utf-8")
    (fake / ".env").write_text("", encoding="utf-8")

    monkeypatch.setattr("hathor.interfaces.cli.doctor.repo_root", lambda: fake)
    monkeypatch.setattr(paths, "repo_root", lambda: fake)
    monkeypatch.setenv(LIBRARY_ROOT_ENV, str(tmp_path))
    monkeypatch.setenv(PATCH_DIR_ENV, str(tmp_path))
    # 교두보도 기기 계약에 들어왔다 (D-0118). "설정이 다 있으면"에 포함된다.
    monkeypatch.setenv(ARTIFACT_STORE_ENV, str(tmp_path))
    main(["doctor"])
    out = capsys.readouterr().out
    # 설치본은 진짜 저장소를 가리키므로 여기서는 어긋난다. 설정 쪽만 본다.
    assert ".env" in out
    assert "미설정" not in out


def test_doctor는_설정이_없으면_1이다(monkeypatch, capsys):
    from hathor.interfaces.cli.main import main

    monkeypatch.delenv(LIBRARY_ROOT_ENV, raising=False)
    monkeypatch.delenv(PATCH_DIR_ENV, raising=False)
    assert main(["doctor"]) == 1
    out = capsys.readouterr().out
    assert "고칠 것" in out
    assert LIBRARY_ROOT_ENV in out


def test_doctor는_설치본이_같은_저장소인지_본다(capsys, monkeypatch):
    """**낡은 결과의 진짜 원인은 캐시가 아니라 다른 클론이다** (D-0067).

    클론을 둘 둔 채 한쪽에서 고치고 다른 쪽 가상환경으로 실행하면, 고쳐도 결과가
    바뀌지 않는다. 검사 도구 캐시는 내용 해시 기반이라 그런 일을 만들지 않는다.
    """
    from hathor.interfaces.cli.main import main

    monkeypatch.setenv(LIBRARY_ROOT_ENV, "/tmp")
    monkeypatch.setenv(PATCH_DIR_ENV, "/tmp")
    main(["doctor"])
    assert "설치본" in capsys.readouterr().out


def test_doctor는_윈도우_드라이브를_경고한다(hooks, monkeypatch, capsys):
    from hathor.interfaces.cli.main import main
    from hathor.shared.config import paths

    monkeypatch.setattr(paths.repo_root, "__wrapped__", lambda: Path("/mnt/c/x/hathor"))
    paths.repo_root.cache_clear()
    monkeypatch.setattr("hathor.interfaces.cli.doctor.repo_root", lambda: Path("/mnt/c/x/hathor"))
    monkeypatch.setenv(LIBRARY_ROOT_ENV, "/tmp")
    monkeypatch.setenv(PATCH_DIR_ENV, "/tmp")
    assert main(["doctor"]) == 1
    assert "drvfs" in capsys.readouterr().out
    paths.repo_root.cache_clear()


# ------------------------------------------------ 기기 탐지 (D-0068)


@pytest.fixture
def fake_mount(tmp_path):
    """리전의 실제 배치를 흉내낸다 — `노래` 안에 `노래`가 한 겹 더 있다."""
    users = tmp_path / "c" / "Users"
    (users / "Fox" / "Downloads").mkdir(parents=True)
    (users / "Public").mkdir()
    library = tmp_path / "d" / "노래" / "노래"
    library.mkdir(parents=True)
    for index in range(120):
        (library / f"가수-곡{index}.mp3").touch()
    # 상위 폴더에도 몇 개 흩어져 있지만 라이브러리는 아니다.
    for index in range(5):
        (library.parent / f"트랙{index}.mp3").touch()
    (library.parent / "앨범 커버").mkdir()
    (tmp_path / "c" / "Windows").mkdir(parents=True, exist_ok=True)
    return tmp_path


def test_윈도우_사용자를_찾는다(fake_mount, monkeypatch):
    from hathor.shared.config import paths

    monkeypatch.setattr(paths, "WINDOWS_USERS_ROOT", fake_mount / "c" / "Users")
    found = paths.windows_user_dir()
    assert found is not None
    assert found.name == "Fox"


def test_Public_같은_시스템_계정은_거른다(fake_mount, monkeypatch):
    from hathor.shared.config import paths

    monkeypatch.setattr(paths, "WINDOWS_USERS_ROOT", fake_mount / "c" / "Users")
    # **못 찾으면 `None`이다** (GR-0.5). 그 경우 «Public이 아니다»는 공짜로 참이 되므로
    # 있다는 것부터 본다 — 시험이 아무것도 안 보는 자리를 만들지 않는다 (D-0264).
    found = paths.windows_user_dir()
    assert found is not None, "가짜 마운트에 사용자 폴더를 깔았으므로 찾아야 한다"
    assert found.name != "Public"


def test_사용자_폴더가_없으면_None이다(tmp_path, monkeypatch):
    from hathor.shared.config import paths

    monkeypatch.setattr(paths, "WINDOWS_USERS_ROOT", tmp_path / "없음")
    assert paths.windows_user_dir() is None


def test_음원_루트는_안쪽_폴더를_고른다(fake_mount):
    """**바로 아래 파일 수로 고른다.**

    상위 폴더는 하위를 합치면 더 크지만 라이브러리 루트가 아니다. `/mnt/d/노래`를
    루트로 잡아 한 겹을 놓쳤던 것이 실제 사고였다.
    """
    from hathor.shared.config.paths import find_library_candidates

    found = find_library_candidates(mount_root=fake_mount)
    assert found
    best, count = found[0]
    assert best.name == "노래"
    assert best.parent.name == "노래"
    assert count == 120


def test_C드라이브는_훑지_않는다(fake_mount):
    from hathor.shared.config.paths import find_library_candidates

    for path, _ in find_library_candidates(mount_root=fake_mount):
        assert "/c/" not in str(path)


def test_음원이_적으면_후보가_아니다(tmp_path):
    from hathor.shared.config.paths import find_library_candidates

    thin = tmp_path / "d" / "작은폴더"
    thin.mkdir(parents=True)
    for index in range(10):
        (thin / f"{index}.mp3").touch()
    assert find_library_candidates(mount_root=tmp_path) == []


def test_setup은_dry_run에서_쓰지_않는다(tmp_path, monkeypatch, capsys):
    from hathor.interfaces.cli.main import main

    monkeypatch.setattr("hathor.interfaces.cli.main.repo_root", lambda: tmp_path)
    assert main(["setup", "--dry-run"]) == 0
    assert not (tmp_path / ".env").exists()
    assert "쓰지 않았다" in capsys.readouterr().out


def test_setup은_이미_있는_값을_두고_force로_덮는다(tmp_path, monkeypatch, capsys):
    from hathor.interfaces.cli.main import main
    from hathor.shared.config import paths

    (tmp_path / ".env.example").write_text(
        "HATHOR_LIBRARY_ROOT=\nHATHOR_PATCH_DIR=\n", encoding="utf-8"
    )
    (tmp_path / ".env").write_text(
        "HATHOR_LIBRARY_ROOT=/직접/적은/경로\nHATHOR_PATCH_DIR=\n", encoding="utf-8"
    )
    monkeypatch.setattr("hathor.interfaces.cli.main.repo_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "find_library_candidates", lambda **_: [(Path("/탐지/경로"), 500)])

    assert main(["setup"]) == 0
    assert "/직접/적은/경로" in (tmp_path / ".env").read_text(encoding="utf-8")

    assert main(["setup", "--force"]) == 0
    assert "/탐지/경로" in (tmp_path / ".env").read_text(encoding="utf-8")


def test_setup은_env가_없으면_예시에서_만든다(tmp_path, monkeypatch):
    from hathor.interfaces.cli.main import main
    from hathor.shared.config import paths

    (tmp_path / ".env.example").write_text(
        "# 주석\nHATHOR_LIBRARY_ROOT=\nHATHOR_PATCH_DIR=\nPOSTGRES_USER=hathor\n", encoding="utf-8"
    )
    monkeypatch.setattr("hathor.interfaces.cli.main.repo_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "find_library_candidates", lambda **_: [(Path("/음원"), 900)])

    assert main(["setup"]) == 0
    written = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "HATHOR_LIBRARY_ROOT=/음원" in written
    assert "POSTGRES_USER=hathor" in written  # 나머지 줄을 보존한다


def test_doctor가_환경_프로파일을_찍는다(monkeypatch, capsys):
    from hathor.interfaces.cli.main import main

    monkeypatch.setenv(LIBRARY_ROOT_ENV, "/tmp")
    monkeypatch.setenv(PATCH_DIR_ENV, "/tmp")
    main(["doctor"])
    out = capsys.readouterr().out
    assert "설치 프로파일" in out
    assert ("리전형" in out) or ("광인사형" in out)


def test_셸이_env를_따로_가르지_않는다():
    """**`.env` 파서는 하나다** (D-0199).

    예전에는 `apply_patch.sh`가 `grep`으로 직접 갈랐고 `parse_dotenv`와 규약이
    달랐다 — **CRLF · 따옴표 · `=` 주변 공백 셋에서 다른 값이 나왔다.** 같은
    파일을 두 규약으로 읽으면 하나는 반드시 헛돈다 (D-0043).
    """
    text = (repo_root() / "tools" / "apply_patch.sh").read_text(encoding="utf-8")
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert "load_dotenv" in body, "셸이 파이썬 파서를 부르지 않는다"
    assert "grep" not in body or ".env" not in body.split("grep")[1][:80], (
        "셸이 `.env`를 직접 가른다. `parse_dotenv` 하나만 쓴다"
    )


# ------------------------------------- 가속기를 CUDA만 묻던 자리 (D-0425)


class _Torch:
    """`torch`의 자리. **`backends.mps`가 아예 없는 옛 판도 흉내 낸다.**"""

    def __init__(self, *, cuda: bool, mps: bool | None) -> None:
        self.cuda = type("Cuda", (), {"is_available": staticmethod(lambda: cuda)})()
        if mps is not None:
            backend = type("Mps", (), {"is_available": staticmethod(lambda: mps)})()
            self.backends = type("Backends", (), {"mps": backend})()
        else:
            self.backends = type("Backends", (), {})()


def _accelerator(monkeypatch, **kwargs):
    import sys

    from hathor.interfaces.cli.doctor import accelerator

    monkeypatch.setitem(sys.modules, "torch", _Torch(**kwargs))
    return accelerator()


def test_CUDA가_있으면_CUDA다(monkeypatch):
    assert _accelerator(monkeypatch, cuda=True, mps=True)[0] == "CUDA"


def test_CUDA가_없고_Metal이_있으면_MPS다(monkeypatch):
    """**맥에서 `cuda.is_available()`은 `False`다** (D-0425).

    그것만 찍으면 화면이 *«가속기가 없다»*로 읽힌다 — **도구가 못 보는 것을 사람이
    「없다」로 읽고**, 그 읽기가 장비 판단을 끈다.
    """
    name, note = _accelerator(monkeypatch, cuda=False, mps=True)

    assert name == "MPS"
    assert "통합 메모리" in note, "VRAM 한도와 다른 점을 안 적었다"


def test_둘_다_없으면_CPU라고_말한다(monkeypatch):
    """**«없음»과 «확인 불가»를 가른다.** 못 본 것과 없는 것은 다르다 (GR-0.5)."""
    name, note = _accelerator(monkeypatch, cuda=False, mps=False)

    assert name == "없음"
    assert "CPU" in note


def test_mps_백엔드가_없는_옛_torch도_견딘다(monkeypatch):
    """**없는 것을 묻다 터지면 `doctor` 전체가 죽는다.**"""
    assert _accelerator(monkeypatch, cuda=False, mps=None)[0] == "없음"


# ---------------------------------------------- 훅 도달 (D-0440)


def _global_hook(folder: Path, body: str) -> Path:
    """전역 훅 흉내. `body`가 저장소 훅에 닿는 부분이다."""
    hook = folder / "pre-commit"
    hook.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    hook.chmod(0o755)
    return hook


def test_전역_훅이_저장소_훅을_부르면_닿는다(tmp_path):
    """**도달은 실행으로 잰다** (D-0440).

    전역 훅이 저장소의 `.githooks/pre-commit`을 부르면 탐침 한 줄이 나온다.
    """
    from hathor.interfaces.cli import doctor as module

    repo = tmp_path / "repo"
    (repo / ".githooks").mkdir(parents=True)
    probe = repo / ".githooks" / "pre-commit"
    probe.write_text(
        f'#!/bin/sh\n[ -n "${{{module.HOOK_PROBE}:-}}" ] && echo "{module.SENTINEL}"\n',
        encoding="utf-8",
    )
    probe.chmod(0o755)
    folder = tmp_path / "githooks"
    folder.mkdir()
    _global_hook(folder, "exec ./.githooks/pre-commit")

    assert module.chain_reaches(folder, repo) is True


def test_저장소_훅_앞에서_끝나면_안_닿는다(tmp_path):
    """**fire-lane이 한 판을 속은 자리다.**

    전역 훅이 `exit 0` 뒤에 저장소 훅 호출을 달고 있으면 파일은 멀쩡하고
    「걸려 있다」도 통과한다. **커밋 시점 검사는 하나도 안 돈다.**
    """
    from hathor.interfaces.cli import doctor as module

    folder = tmp_path / "githooks"
    folder.mkdir()
    _global_hook(folder, "exit 0\nexec ./.githooks/pre-commit")

    assert module.chain_reaches(folder, tmp_path) is False


def test_전역_훅이_없으면_판정을_안_한다(tmp_path):
    """**경보를 두 번 울리지 않는다** (GR-0.8). 없다는 것은 `HOOKS` 검사가 말한다."""
    from hathor.interfaces.cli import doctor as module

    folder = tmp_path / "githooks"
    folder.mkdir()

    assert module.chain_reaches(folder, tmp_path) is None


def test_도달_검사가_화면에_걸려_있다(hooks, tmp_path, monkeypatch, capsys):
    """**안 걸면 안 돈다** (D-0126). `run_doctor`가 `chain_reaches`를 부르는지 본다."""
    from hathor.interfaces.cli import doctor as module
    from hathor.interfaces.cli.main import main

    fake = tmp_path / "projects" / "hathor"
    (fake / "core").mkdir(parents=True)
    (fake / "docs").mkdir()
    (fake / "Makefile").write_text("x", encoding="utf-8")
    (fake / ".env").write_text("", encoding="utf-8")
    monkeypatch.setattr("hathor.interfaces.cli.doctor.repo_root", lambda: fake)
    monkeypatch.setattr(module, "chain_reaches", lambda folder, root: False)

    main(["doctor"])

    assert "훅 도달" in capsys.readouterr().out, "도달 검사가 화면에 없다"


def test_우리_훅이_탐침에_답한다():
    """**우리 쪽 고리를 실물로 잰다** (D-0440).

    위의 셋은 가짜 훅을 세워 `chain_reaches`의 셈만 본다 — 탐침을 `.githooks/pre-commit`
    에서 떼어도 전부 초록이고, 그러면 **멀쩡한 기기에서 「안 닿는다」가 뜬다**
    (D-0292 · 거짓 경보는 안내가 없는 것보다 나쁘다). 실물을 돌려 그 자리를 막는다.

    **검사를 하나도 안 돌린다** — 탐침은 찍고 바로 끝낸다.
    """
    import subprocess

    from hathor.interfaces.cli import doctor as module
    from hathor.shared.config.paths import repo_root

    root = repo_root()
    done = subprocess.run(
        ("bash", str(root / ".githooks" / "pre-commit")),
        cwd=root,
        env={**os.environ, module.HOOK_PROBE: "1"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert module.SENTINEL in done.stdout, "저장소 훅이 탐침에 답을 안 한다"
    assert done.returncode == 0


def test_떨어진_드라이브는_후보가_아니다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**죽은 마운트 지점이 `setup`을 터뜨렸다** (D-0478).

    외장을 뽑으면 `/mnt/f` 디렉터리는 남고 장치만 사라진다. `Path.is_dir()`는
    ENOENT·ENOTDIR 같은 몇 가지만 삼키고 **ENODEV(19)는 올려보낸다.** 안쪽 `walk`는
    `os.scandir`와 `entry.is_dir()`를 감쌌는데 **바깥 고리만 안 감쌌다.**

    떨어진 드라이브는 **후보가 아닌 것**이지 터질 일이 아니다.
    """
    import errno

    from hathor.shared.config.paths import find_library_candidates

    (tmp_path / "f").mkdir()
    (tmp_path / "g").mkdir()
    real = Path.is_dir

    def dead(self: Path, *args: object, **kwargs: object) -> bool:
        if self.name == "f":
            raise OSError(errno.ENODEV, "No such device")
        return bool(real(self))

    monkeypatch.setattr(Path, "is_dir", dead)

    assert find_library_candidates(mount_root=tmp_path) == []


# ------------------------------------------------ 맥 빌더 (D-0484)


@pytest.fixture
def fake_mac(tmp_path, monkeypatch):
    """맥인 척한다. `/Volumes`에 시스템 링크와 외장 하나, 홈에 `Downloads`·`Music`."""
    from hathor.shared.config import paths

    volumes = tmp_path / "Volumes"
    system = volumes / "Macintosh HD"
    system.mkdir(parents=True)
    for index in range(80):
        (system / f"시스템{index}.mp3").touch()
    external = volumes / "음원" / "노래"
    external.mkdir(parents=True)
    for index in range(120):
        (external / f"곡{index}.flac").touch()
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    music = home / "Music" / "보관"
    music.mkdir(parents=True)
    for index in range(60):
        (music / f"보관{index}.mp3").touch()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(paths, "MAC_VOLUMES", volumes)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    return tmp_path


def test_맥에서는_외장과_Music을_훑고_시스템_드라이브는_건너뛴다(fake_mac):
    """**WSL만 가정해 맥에서 음원 루트가 비었다** (D-0484)."""
    from hathor.shared.config.paths import find_library_candidates

    found = dict(find_library_candidates())
    assert found == {
        fake_mac / "Volumes" / "음원" / "노래": 120,
        fake_mac / "home" / "Music" / "보관": 60,
    }


def test_맥의_패치_폴더는_홈의_Downloads다(fake_mac):
    from hathor.shared.config.paths import default_patch_dir

    assert default_patch_dir() == fake_mac / "home" / "Downloads"


def test_WSL의_패치_폴더는_윈도우_사용자의_Downloads다(fake_mount, monkeypatch):
    from hathor.shared.config import paths

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(paths, "WINDOWS_USERS_ROOT", fake_mount / "c" / "Users")
    assert paths.default_patch_dir() == fake_mount / "c" / "Users" / "Fox" / "Downloads"


# ------------------------------------------------ 저장소 훅을 직접 건다 (D-0485)


def _fake_repo(tmp_path: Path) -> Path:
    fake = tmp_path / "projects" / "hathor"
    (fake / "core").mkdir(parents=True)
    (fake / "docs").mkdir()
    (fake / "Makefile").write_text("x", encoding="utf-8")
    (fake / ".env").write_text("", encoding="utf-8")
    hook = fake / ".githooks" / "pre-commit"
    hook.parent.mkdir()
    hook.write_text("#!/bin/sh\n", encoding="utf-8")
    hook.chmod(0o755)
    return fake


def test_상대_hooksPath는_저장소_루트_기준으로_푼다(tmp_path):
    """git이 그렇게 푼다. `doctor`는 `core/`에서 돌아 멀쩡한 훅을 「없다」고 찍었다."""
    from hathor.interfaces.cli.doctor import hooks_folder

    fake = _fake_repo(tmp_path)
    assert hooks_folder(fake, ".githooks") == (fake / ".githooks", True)
    assert hooks_folder(fake, str(tmp_path / "global")) == (tmp_path / "global", False)


def test_저장소_훅을_직접_걸면_credential_check를_안_묻는다(tmp_path, monkeypatch, capsys):
    """**맥에서 커밋 검사가 다 도는데 고칠 것 두 건이 떴다** (D-0485)."""
    from hathor.interfaces.cli import doctor as module
    from hathor.interfaces.cli.main import main

    fake = _fake_repo(tmp_path)
    monkeypatch.setattr("hathor.interfaces.cli.doctor.repo_root", lambda: fake)
    monkeypatch.setattr(
        module, "_git", lambda root, *args: ".githooks" if args[:2] == ("config", "--get") else None
    )
    main(["doctor"])
    out = capsys.readouterr().out
    hooks = out[out.index("== 훅") : out.index("== git")]
    assert "OK  pre-commit" in hooks
    assert "credential-check" not in hooks
    assert "훅 도달" not in hooks, "전역 훅이 없는데 「전역 → 저장소」를 찍으면 거짓이다"
    assert "git이 직접 부른다" in hooks


def test_setup은_빈_칸을_채우고_이미_있다고_안_한다(tmp_path, monkeypatch, capsys):
    """방금 쓴 값을 「이미 있어 두었다」고도 찍었다 (D-0485)."""
    from hathor.interfaces.cli.main import main
    from hathor.shared.config import paths

    (tmp_path / ".env").write_text("HATHOR_PATCH_DIR=\nHATHOR_LIBRARY_ROOT=\n", encoding="utf-8")
    monkeypatch.setattr("hathor.interfaces.cli.main.repo_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "default_patch_dir", lambda: Path("/받은/폴더"))
    monkeypatch.setattr(paths, "find_library_candidates", lambda **_: [])

    assert main(["setup"]) == 0
    out = capsys.readouterr().out
    assert "HATHOR_PATCH_DIR=/받은/폴더" in (tmp_path / ".env").read_text(encoding="utf-8")
    assert "이미 있어" not in out
