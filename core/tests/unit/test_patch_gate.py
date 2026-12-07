"""패치 머리 관문의 단위 검사 (D-0352).

**`make check`이 뽑는 쪽을 한 번도 안 불렀다.** D-0351이 `make patch`를 만들고 거기서
멈췄다 — 뽑는 쪽이 망가지면 다음 패치를 뽑을 때 알게 되고, 그때는 받는 쪽에서 터진다.

그리고 **머리는 네 곳에 산다.** 두 곳에 적으면 어긋나고(D-0043) 넷이면 넷 다 어긋난다 —
실제로 D-0287이 선행 관문을 세운 뒤 그림과 README가 안 따라왔다.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

from tests.conftest import tool_module

ROOT = Path(__file__).resolve().parents[3]
CHECKER = tool_module("check_patch")


def _problems(name: str) -> list[str]:
    return cast("list[str]", getattr(CHECKER, name)())


def _ours(monkeypatch: pytest.MonkeyPatch) -> None:
    """**뽑기 자체를 재게 한다** (D-0433 · D-0472). 조건이 넷째로 늘어도 안 깨진다.

    잎(`merged_head`·`bot_head`)이 아니라 `ours()`를 집는다. `pull_once`는 우리가 안 쓴
    `HEAD`에서 건너뛰는데(D-0426 · D-0436), 가짜 뽑기를 먹여 **출력 처리를 보는 시험**까지
    건너뛰면 그 시험들이 PR 빌드에서 **빈 목록을 받고 빨개진다.** D-0433이 잎 하나를 집어
    합본만 막았고 D-0436이 봇 커밋을 더하자 다시 깨졌다 (ci #341). 건너뛰기는 제 시험이
    따로 본다 (`test_합본_커밋이면_뽑기를_건너뛴다`).
    """
    monkeypatch.setattr(CHECKER, "ours", lambda: True)


# ------------------------------------------------------------------ 저장소


def test_저장소가_통과한다() -> None:
    assert _problems("check_heads") == []
    assert _problems("check_floor") == []


def test_머리_셋과_곳_넷을_읽는다() -> None:
    """**그물이 비면 「전부 맞다」가 거짓으로 참이 된다** (D-0230)."""
    assert len(CHECKER.HEADS) == 3
    assert len(CHECKER.OPTIONAL_HEADS) == 1, "걸릴 때만 드는 머리 (D-0377)"
    where = cast("dict[str, str]", CHECKER.places())

    assert len(where) == 4
    assert all(len(text) > 200 for text in where.values()), "빈 본문을 읽고 통과한다"


# ------------------------------------------------------------------ 네 곳 대조 (카나리아)


@pytest.mark.parametrize("head", ["hathor-commit", "hathor-needs", "hathor-base", "hathor-after"])
def test_한_곳이_머리를_빠뜨리면_운다(head: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """**그날의 꼴이다** — D-0287이 선행 관문을 세우고 그림·README는 안 따라왔다."""
    where = cast("dict[str, str]", CHECKER.places())
    broken = dict(where)
    broken["README.md"] = where["README.md"].replace(f"# {head}:", "# 지워진것:")
    monkeypatch.setattr(CHECKER, "places", lambda: broken)

    problems = _problems("check_heads")

    assert problems and any("README.md" in one and head in one for one in problems)


def test_그림의_다른_구간은_안_센다() -> None:
    """**파이프 그림만 겨눈다.** 파일 전체로 보면 다른 그림이나 주석이 대신 만족시킨다."""
    body = cast("str", CHECKER.figure())

    # **`def patch_pipe` 줄 자체는 안 본다** (D-0444). 거기 이름이 있는 것이 당연해서
    # 조건이 성립하지 않았고, `or True`로 덮여 있었다. 겨냥은 아래 둘이 든다.
    assert "leak_gate" not in body, "다른 그림이 섞였다 — 대조가 거짓이 된다"
    assert all(f"# {head}:" in body for head in CHECKER.HEADS)


# ------------------------------------------------------------------ 소급 바닥


def test_소급_바닥이_받는_쪽과_같다() -> None:
    """**셸과 파이썬이 같은 수를 따로 들고 있다** — 그러면 어긋난다 (D-0043)."""
    taker = (ROOT / "tools" / "apply_patch.sh").read_text(encoding="utf-8")
    found = re.search(r"(?m)^BASE_FROM=([0-9]+)$", taker)

    assert found
    assert int(found.group(1)) == CHECKER.BASE_REQUIRED_FROM == 351


def test_바닥이_어긋나면_운다(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(CHECKER, "BASE_REQUIRED_FROM", 999)

    problems = _problems("check_floor")

    assert problems and "소급 바닥이 어긋난다" in problems[0]


def test_바닥이_사라지면_운다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**없는 것을 0으로 읽지 않는다** (GR-0.5). 상수가 지워지면 관문이 꺼진다."""
    fake = tmp_path / "apply_patch.sh"
    fake.write_text("# 바닥이 없다\n", encoding="utf-8")
    monkeypatch.setattr(CHECKER, "TAKER", fake)

    problems = _problems("check_floor")

    assert problems and "못 찾았다" in problems[0]


# ------------------------------------------------------------------ 실제로 뽑아 본다


def _two_commits(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """**제 부모를 가진 저장소를 손수 만든다** (D-0353).

    첫 판은 이 저장소의 부모가 있는지 보고 없으면 `pytest.skip()`했다. 그 건너뛰기 둘이
    `deadcheck.CEILING["건너뛴 시험"]`을 **15에서 17로 밀어 올렸고**, 이력을 훑으니
    그 천장의 가장 조였던 값은 **2**였다. **내가 더한 둘은 없앨 수 있는 둘이다** —
    시험이 제 부대를 들고 있으면 환경에 묻지 않는다.
    """
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docs").mkdir()

    def run(*args: str) -> None:
        subprocess.run(
            args,
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
            env=dict(
                os.environ,
                GIT_AUTHOR_NAME="x",
                GIT_AUTHOR_EMAIL="x@y",
                GIT_COMMITTER_NAME="x",
                GIT_COMMITTER_EMAIL="x@y",
            ),
        )

    run("git", "init", "-q", ".")
    (folder / "docs" / "DECISIONS.md").write_text("## D-0001. 첫 기록\n", encoding="utf-8")
    (folder / "a.txt").write_text("처음\n", encoding="utf-8")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "D-0001. 첫 기록")
    past = folder / "docs" / "DECISIONS.md"
    past.write_text(past.read_text(encoding="utf-8") + "\n## D-0002. 둘째\n", encoding="utf-8")
    (folder / "a.txt").write_text("둘째\n", encoding="utf-8")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "D-0002. 둘째")
    monkeypatch.setattr(CHECKER, "ROOT", folder)
    return folder


def test_HEAD를_정말_뽑아_본다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**적혀 있다까지가 아니라 돌아간다까지 본다** (D-0352).

    `pull_once`가 실물 `make_patch.sh`를 불러 기준 위에서 붙여 보고 트리까지 맞춘 뒤
    버린다. **부모를 환경에서 빌리지 않는다** (D-0353).
    """
    _two_commits(tmp_path / "r", monkeypatch)

    assert cast("bool", CHECKER.has_parent())
    assert _problems("pull_once") == []


def test_이_저장소도_뽑힌다() -> None:
    """**합성만 보면 실물이 안 뽑히는 것을 놓친다.** 부모가 있을 때만 재고, 없으면
    `--no-live`가 그 자리를 덮는다 (그 쪽은 `test_얕은_클론을_통과로_안_적는다`가 본다)."""
    if not cast("bool", CHECKER.has_parent()):
        return

    assert _problems("pull_once") == []


def test_뽑기가_망가지면_운다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**뽑기가 터지는데 통과하면 그것이 빈 그물이다** (D-0230)."""
    _ours(monkeypatch)
    broken = tmp_path / "make_patch.sh"
    broken.write_text("#!/usr/bin/env bash\nexit 7\n", encoding="utf-8")
    monkeypatch.setattr(CHECKER, "MAKER", broken)

    problems = _problems("pull_once")

    assert problems and "못 뽑는다" in problems[0]


def test_머리를_안_쓰는_뽑기를_잡는다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """머리 없이 성공하는 뽑기는 **통과시키면 안 된다.**"""
    _ours(monkeypatch)
    silent = tmp_path / "make_patch.sh"
    silent.write_text(
        '#!/usr/bin/env bash\nprintf "diff --git a/x b/x\\n" > "$OUT"\n', encoding="utf-8"
    )
    monkeypatch.setattr(CHECKER, "MAKER", silent)
    # **그날의 `HEAD`에 안 매인다** (D-0379). 첫 판은 매여 있었고, 제출본을 안 담은
    # 커밋 하나에 시험 둘이 빨개졌다 — 틀린 것은 커밋인데 판정은 시험을 가리켰다.
    monkeypatch.setattr(CHECKER, "touched_by_head", list)

    problems = _problems("pull_once")

    assert len(problems) == len(CHECKER.HEADS)


def test_얕은_클론을_통과로_안_적는다(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**못 잰 것을 통과로 세지 않는다** (GR-0.5). CI가 얕게 받으면 화면이 그렇게 말한다."""
    monkeypatch.setattr(CHECKER, "has_parent", lambda: False)
    monkeypatch.setattr("sys.argv", ["check_patch.py", "--check"])

    assert CHECKER.main() == 0
    assert "안 돌렸다" in capsys.readouterr().out


# ------------------------------------------------------------------ 배선


@pytest.mark.parametrize("where", ["Makefile", ".githooks/pre-commit", ".github/workflows/ci.yml"])
def test_세_곳에_다_걸려_있다(where: str) -> None:
    """**관문을 만들고 안 걸면 영원히 안 돈다** (D-0126)."""
    assert "tools/check_patch.py" in (ROOT / where).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["ci.yml", "wiring.yml"])
def test_CI가_부모를_받는다(name: str) -> None:
    """**얕은 클론에서는 뽑아 볼 수 없다.** 검사를 약하게 하는 대신 깊이를 올렸다.

    `wiring.yml`도 같이 본다 (D-0369). 그 잡만 깊이를 안 줘서 **같은 시험이 다른
    판정을 냈다** — 배선 둘이 CI에서만 「안 울었다」였다. 재는 환경이 갈리면 못이
    가리키는 수가 둘이 된다 (D-0043).
    """
    workflow = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
    first = workflow.index("- uses: actions/checkout@v7")

    assert "fetch-depth: 2" in workflow[first : first + 320], name


# ------------------------------------------------------------------ 배선 (심은 결함)


@pytest.mark.parametrize("part", ["check_heads", "check_floor", "check_after_table", "pull_once"])
def test_부품이_main에_배선돼_있다(
    part: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**부품을 재고 배선을 안 쟀다** (D-0352).

    심은 결함으로 재니 `main()`에서 `check_heads()`와 `pull_once()`를 빼도 아무 시험이
    안 울었다 — 시험이 그 함수를 **직접** 부르고 있었다. 여기는 `main()`을 거친다.

    **종료코드만 보면 안 된다** (D-0369). 첫 판은 `main() == 1`만 봤고, 얕은 클론에서는
    `pull_once()`가 **제 문제로** 1을 내므로 `check_heads()` 호출을 끊어도 1이었다 —
    CI(`fetch-depth` 없음)에서 이 자리 둘이 **「안 울었다」로 세어졌다.** 심은 글자가
    **화면에 닿는지**를 보면 깊이와 무관하다.
    """
    # **`has_parent`를 손에 쥔다** — 환경에 묻지 않으면 건너뛸 일이 없다 (D-0353).
    monkeypatch.setattr(CHECKER, "has_parent", lambda: True)
    monkeypatch.setattr(CHECKER, part, lambda *_: ["심은 것"])
    monkeypatch.setattr("sys.argv", ["check_patch.py", "--check"])

    assert CHECKER.main() == 1
    assert "심은 것" in capsys.readouterr().err, "심은 것이 화면에 안 닿았다"


# ------------------------------------------------- 붙인 뒤 할 일 (D-0377)
#
# **사람 머리에 두면 빠진다.** D-0376 패치가 docx를 안 담았고 「붙인 뒤 `make proposal`」이
# 내 설명문에만 있었다. 그가 경로 없이 `git apply`를 쳐서 **패치가 안 붙은 채** 빌드가
# 돌았고 docx만 담긴 빈 커밋이 생겼다 — `ship`에서야 막혔다, 두 단계 뒤였다.


def test_규칙이_비면_운다(monkeypatch: pytest.MonkeyPatch) -> None:
    """**그물이 비면 「아무 패치도 뒤처리가 필요 없다」가 거짓으로 참이 된다** (D-0230)."""
    monkeypatch.setattr(CHECKER, "AFTER_RULES", ())

    assert any("그물이 비었다" in one for one in _problems("check_after_table"))


def test_받는_쪽이_목록을_안_읽으면_운다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**두 곳에 적으면 어긋난다** (D-0043). 셸이 제 목록을 들면 여기와 갈린다."""
    fake = tmp_path / "apply_patch.sh"
    fake.write_text("#!/usr/bin/env bash\nBASE_FROM=351\n", encoding="utf-8")
    monkeypatch.setattr(CHECKER, "TAKER", fake)

    assert any("AFTER_ALLOWED" in one for one in _problems("check_after_table"))


def test_경로가_목표를_부른다() -> None:
    """**선언이 정본이다** (GR-0.7). 셸이 경로를 베끼지 않는다."""
    assert CHECKER.after_for(["site/proposal.docx", "tools/x.py"]) == ["proposal"]
    assert CHECKER.after_for(["tools/x.py"]) == []
    assert set(CHECKER.AFTER_ALLOWED) == {"proposal"}


def test_머리와_경로가_갈리면_운다() -> None:
    """**양방향** (D-0363). 빠뜨린 것도, 없는데 적힌 것도 든다."""
    assert CHECKER.after_drift(["site/proposal.docx"], "proposal") == []
    assert CHECKER.after_drift([], "") == []

    missing = CHECKER.after_drift(["site/proposal.docx"], "")
    assert missing and "없다»인데" in missing[0], missing

    extra = CHECKER.after_drift(["tools/x.py"], "proposal")
    assert extra and "«proposal»인데" in extra[0], extra


def test_뒤처리를_빠뜨린_뽑기를_잡는다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**심은 결함** (D-0069). 머리 셋만 쓰고 넷째를 안 쓰는 뽑기는 통과하면 안 된다.

    **건드린 경로를 손에 쥔다** (D-0379 · D-0353). `HEAD`에 물으면 그날 커밋이
    제출본을 건드렸느냐에 따라 판정이 갈린다.
    """
    _ours(monkeypatch)
    blind = tmp_path / "make_patch.sh"
    blind.write_text(
        "#!/usr/bin/env bash\n"
        'printf "# hathor-commit: x\\n" > "$OUT"\n'
        'printf "# hathor-needs: D-0001\\n" >> "$OUT"\n'
        'printf "# hathor-base: 0\\n" >> "$OUT"\n'
        'printf "diff --git a/x b/x\\n" >> "$OUT"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(CHECKER, "MAKER", blind)
    monkeypatch.setattr(CHECKER, "touched_by_head", lambda: ["site/proposal.docx"])

    problems = _problems("pull_once")

    assert any("hathor-after" in one for one in problems), problems


def test_뽑은_패치가_산출물을_안_담는다(tmp_path: Path) -> None:
    """**실물로 뽑아 안에 무엇이 들었는지 본다** (D-0377).

    docx는 받는 기기의 blob과 달라 **담으면 `git apply`가 이진 전제에서 터진다** —
    실측으로 한 번 터졌다. 빼는 것과 「뒤처리를 적는 것」은 **같이** 일어나야 한다:
    빼고 안 적으면 산출물이 낡고, 적고 안 빼면 패치가 안 붙는다.

    **실물 `HEAD`를 뽑으므로 합본 커밋에서는 못 돈다** (D-0433). 깃허브가 만든 합본도,
    그 아래 봇 커밋도 제목이 `D-XXXX.`가 아니다 — **뽑을 커밋이 아예 없다.**
    """
    # **잎을 집지 않는다** (D-0480). 봇 PR을 스쿼시로 합치면 부모가 하나라
    # `merged_head()`가 못 잡는다 — 「우리가 안 쓴 커밋」은 `ours()`에 모여 있다.
    if not cast("bool", CHECKER.has_parent()) or not cast("bool", CHECKER.ours()):
        return

    out = tmp_path / "뽑은.patch"
    done = subprocess.run(
        ["bash", str(CHECKER.MAKER)],
        cwd=CHECKER.ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
        env=dict(os.environ, OUT=str(out), REV="HEAD"),
    )
    assert done.returncode == 0, done.stderr

    body = out.read_text(encoding="utf-8", errors="replace")
    touched = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=CHECKER.ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout.split()

    # **목표로 모아서 본다** (D-0385). 규칙마다 따로 보고 있었는데 **두 규칙이 같은
    # 목표(`proposal`)를 가리킨다** — D-0383이 자물쇠 규칙을 더한 판이다. 제출본만
    # 건드린 커밋에서는 첫 규칙이 「적혀 있어야 한다」, 둘째가 「없어야 한다」로
    # **서로 반대를 요구했고**, HEAD가 어느 커밋이냐로 결과가 갈렸다 — D-0382와 같은
    # 부류의 네 번째다.
    for target in sorted({one for _trigger, one in CHECKER.AFTER_RULES}):
        triggers = [one for one, where in CHECKER.AFTER_RULES if where == target]
        hit = [one for one in triggers if one in touched]
        for one in hit:
            assert f"diff --git a/{one}" not in body, f"{one}을 담았다 — 받는 쪽에서 터진다"
        if hit:
            assert f"# hathor-after: {target}" in body, "빼고 **다시 만들라고 안 적었다**"
        else:
            assert f"# hathor-after: {target}" not in body, "안 건드렸는데 뒤처리를 적었다"


# ------------------------------- 생성물이 둘인데 하나만 다시 만들었다 (D-0424)


def test_기획서_생성물이_전부_뒤처리_규칙에_있다() -> None:
    """**빠진 생성물은 받는 쪽에서 훅이 잡는다** (D-0424).

    `site/proposal.html`이 규칙에 없었다. D-0423 패치가 `MASTER` §3을 건드려 화면이
    낡았는데 **뒤처리 머리는 docx만 알았고**, 받는 쪽에서 훅이 커밋을 막았다 —
    D-0377이 없애려던 바로 그 상황이 **생성물 하나 때문에 되살아났다.**

    **목록이 두 곳에 산다** (D-0043). `render_proposal`이 무엇을 만드는지 알고
    `check_patch`가 무엇을 다시 만들라 할지 안다. 둘을 여기서 맞댄다.
    """
    render = tool_module("render_proposal")
    made = {
        path.relative_to(ROOT).as_posix()
        for path in (cast("Path", render.OUT), cast("Path", render.DOCX))
    }
    declared = {trigger for trigger, _target in CHECKER.AFTER_RULES}

    assert made, "생성물을 한 개도 못 읽었다 — 이 검사가 빈 그물이다 (D-0230)"
    assert made <= declared, f"뒤처리 규칙에 없는 생성물이 있다: {sorted(made - declared)}"


def test_뒤처리_목표가_생성물을_전부_만든다() -> None:
    """**`make proposal`이 docx만 만들면 html이 낡는다** (D-0424).

    규칙에 적는 것과 목표가 만드는 것은 다른 일이다 — 적어만 두면 받는 쪽은
    *«적힌 대로 했는데 왜 막히지»*를 본다.
    """
    recipe = ROOT / "Makefile"
    body = recipe.read_text(encoding="utf-8")
    start = body.index("\nproposal:")
    block = body[start : body.index("\n\n", start)]

    assert "build_proposal.py" in block, "docx를 안 만든다"
    assert "render_proposal.py" in block, "화면을 안 만든다 — 받는 쪽에서 훅이 막는다"


def test_합본_커밋이면_뽑기를_건너뛴다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**PR 빌드의 `HEAD`는 깃허브가 만든 합본이다** (D-0426).

    우리가 보낼 패치가 아니라서 거기서 뽑기를 보면 *«제목이 `D-XXXX.`로 시작하지
    않는다»*가 늘 난다. `main`에 바로 미는 흐름이라 **PR 경로가 한 번도 안 밟혀서**
    봇이 첫 PR을 연 날 처음 났다.
    """
    folder = tmp_path / "repo"
    folder.mkdir()
    run = ["git", "-C", str(folder)]
    subprocess.run([*run, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*run, "config", "user.email", "t@t"], check=True)
    subprocess.run([*run, "config", "user.name", "t"], check=True)
    (folder / "a").write_text("1\n", encoding="utf-8")
    subprocess.run([*run, "add", "-A"], check=True)
    subprocess.run([*run, "commit", "-qm", "D-0001. 첫 기록"], check=True)
    subprocess.run([*run, "switch", "-qc", "곁가지"], check=True)
    (folder / "b").write_text("2\n", encoding="utf-8")
    subprocess.run([*run, "add", "-A"], check=True)
    subprocess.run([*run, "commit", "-qm", "D-0002. 곁가지"], check=True)
    subprocess.run([*run, "switch", "-q", "main"], check=True)
    subprocess.run([*run, "merge", "--no-ff", "-q", "-m", "Merge 곁가지", "곁가지"], check=True)

    monkeypatch.setattr(CHECKER, "ROOT", folder)

    assert CHECKER.merged_head() is True
    assert CHECKER.pull_once() == [], "합본에서 뽑기를 돌렸다"


def test_보통_커밋이면_안_건너뛴다(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """**건너뛰기가 늘 참이면 뽑기가 영영 안 돈다** (D-0230)."""
    folder = tmp_path / "repo"
    folder.mkdir()
    run = ["git", "-C", str(folder)]
    subprocess.run([*run, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*run, "config", "user.email", "t@t"], check=True)
    subprocess.run([*run, "config", "user.name", "t"], check=True)
    (folder / "a").write_text("1\n", encoding="utf-8")
    subprocess.run([*run, "add", "-A"], check=True)
    subprocess.run([*run, "commit", "-qm", "D-0001. 첫 기록"], check=True)

    monkeypatch.setattr(CHECKER, "ROOT", folder)

    assert CHECKER.merged_head() is False


# ----------------------------------- 합친 뒤의 봇 커밋 (D-0436)


def test_봇이_쓴_커밋이면_뽑기를_건너뛴다(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**스쿼시로 합치면 부모가 하나라 합본이 아니다** (D-0436).

    D-0426이 본 것은 PR 빌드였고 이것은 **합친 뒤 `main`의 push CI**다. 올라간 제목이
    `읽을 후보: …`라 `make patch`가 거절했고 관문이 빨개졌다 — **우리가 안 쓴
    커밋에서는 뽑기라는 물음 자체가 성립하지 않는다.**

    **돌았는지를 자국으로 본다.** 첫 판은 빈 목록만 봤고, 그래서 `ours()`에서
    `bot_head()`를 떼어 내도 **시험이 초록이었다** — 미러의 `HEAD`가 진짜로 뽑히는
    커밋이라 뽑기가 성공하고 빈 목록이 돌아왔다. **빈 그물이었다** (D-0230).
    """
    mark = tmp_path / "돌았다"
    maker = tmp_path / "make_patch.sh"
    maker.write_text(f'#!/usr/bin/env bash\ntouch "{mark}"\nexit 7\n', encoding="utf-8")
    for name in ("check_heads", "check_floor", "check_after_table"):
        monkeypatch.setattr(CHECKER, name, lambda: [])
    monkeypatch.setattr(CHECKER, "MAKER", maker)
    monkeypatch.setattr(CHECKER, "has_parent", lambda: True)
    monkeypatch.setattr(CHECKER, "merged_head", lambda: False)
    monkeypatch.setattr(CHECKER, "bot_head", lambda: True)
    monkeypatch.setattr(sys, "argv", ["check_patch.py", "--check"])

    assert _problems("pull_once") == []
    assert not mark.exists(), "봇 커밋인데 뽑기를 실제로 돌렸다"
    assert CHECKER.main() == 0
    said = capsys.readouterr().out

    assert "건너뜀" in said
    assert CHECKER.BOT in said, "누가 쓴 커밋이라 건너뛰는지 안 적는다"


def test_합본_커밋이면_화면이_합본이라_적는다(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """**`main()`의 `merged_head()` 배선을 본다** (D-0353).

    `test_합본_커밋이면_뽑기를_건너뛴다`는 `merged_head()`를 **직접** 부른다. 그래서
    `main()`에서 `elif merged_head():`를 끊어도 아무 시험도 안 울었다 — 요약 줄이
    *«뽑기 실측 1판»*으로 **거짓 통과를 적는데도** 초록이었다 (GR-0.5). 여기는
    `main()`을 거쳐 화면을 본다.
    """
    for name in ("check_heads", "check_floor", "check_after_table"):
        monkeypatch.setattr(CHECKER, name, lambda: [])
    monkeypatch.setattr(CHECKER, "has_parent", lambda: True)
    monkeypatch.setattr(CHECKER, "merged_head", lambda: True)
    monkeypatch.setattr(CHECKER, "bot_head", lambda: False)
    monkeypatch.setattr(sys, "argv", ["check_patch.py", "--check"])

    assert CHECKER.main() == 0
    said = capsys.readouterr().out

    assert "합본 커밋" in said, "합본인데 요약 줄이 합본이라 안 적는다"
    assert "실측" not in said, "건너뛴 뽑기를 실측으로 적었다"


def test_우리가_쓴_커밋이면_안_건너뛴다(monkeypatch: pytest.MonkeyPatch) -> None:
    """**그물이 늘 비면 관문이 아니다** (D-0230). 둘 다 아니면 실제로 뽑는다."""
    monkeypatch.setattr(CHECKER, "merged_head", lambda: False)
    monkeypatch.setattr(CHECKER, "bot_head", lambda: False)

    assert cast("bool", CHECKER.ours())


def test_봇_이름이_워크플로와_같다() -> None:
    """**두 곳에 적으면 어긋난다** (D-0043). 봇이 이름을 바꾸면 여기가 먼저 운다."""
    flow = (CHECKER.ROOT / ".github" / "workflows" / "papers.yml").read_text(encoding="utf-8")

    assert f'git config user.name  "{CHECKER.BOT}"' in flow


@pytest.mark.parametrize(
    ("author", "bot"),
    [("dependabot[bot]", True), ("github-actions[bot]", True), ("fox", False)],
)
def test_Dependabot이_쓴_HEAD도_봇이다(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, author: str, bot: bool
) -> None:
    """**#24를 스쿼시로 합친 main이 빨개졌다** (D-0486). 실물 git으로 작성자를 읽힌다."""
    env = {"GIT_CONFIG_GLOBAL": "/dev/null", "HOME": str(tmp_path), "PATH": os.environ["PATH"]}
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True, env=env)
    subprocess.run(
        [
            "git",
            "-c",
            f"user.name={author}",
            "-c",
            "user.email=x@y",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "deps: bump the python group (#24)",
        ],
        cwd=tmp_path,
        check=True,
        env=env,
    )
    monkeypatch.setattr(CHECKER, "ROOT", tmp_path)

    assert CHECKER.bot_head() is bot


def test_실물_가드는_ours_하나다() -> None:
    """**잎을 집으면 셋째가 올 때 또 깨진다** (D-0436 · D-0480).

    `ours()`는 «우리가 안 쓴 커밋»의 경우를 **한 이름에 모아 두려고** 생겼다.
    그 docstring이 *«셋째가 올 때마다 조건을 또 덧붙이지 않도록»*이라 적어 놨는데
    **적어 두는 것으로는 안 멈췄다** — 세 번 연속 누군가 `merged_head()`나
    `bot_head()`를 직접 `if`에 걸었고, 그때마다 새 경우가 생기면 그 자리만
    안 고쳐졌다.

    `check_patch.main`은 뺀다 — 요약 줄이 **어느 쪽이었는지**를 적어야 해서
    둘을 갈라 봐야 한다 (GR-0.5).
    """
    import ast
    from collections.abc import Iterator

    allowed = {"ours", "main"}
    leaves = {"merged_head", "bot_head"}

    def called(node: ast.AST) -> Iterator[str]:
        for call in ast.walk(node):
            if isinstance(call, ast.Call):
                f = call.func
                yield f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")

    targets = (
        Path(str(CHECKER.__file__)),
        Path(str(CHECKER.ROOT)) / "core" / "tests" / "unit" / "test_patch_gate.py",
    )
    bad: list[str] = []
    for path in targets:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef) or fn.name in allowed:
                continue
            for node in ast.walk(fn):
                if isinstance(node, ast.If) and (hit := leaves & set(called(node.test))):
                    bad.append(f"{path.name}:{node.lineno} {fn.name} → {sorted(hit)[0]}()")

    assert not bad, "실물 가드는 ours()를 쓴다: " + " · ".join(bad)
