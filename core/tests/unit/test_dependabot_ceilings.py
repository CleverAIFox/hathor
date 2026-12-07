"""`pyproject.toml`의 상한은 봇 설정에도 적혀 있는가 (D-0482).

D-0475가 `pytest>=8.3,<9.2`를 걸었다. 다음 달 Dependabot PR #23이 **상한을 넓히고**
pytest 9.2.0을 다시 실었고, `test_무리로_묶으면_한_워커로_간다`가 또 울었다. 봇은
`pyproject.toml`의 `<`를 «넘지 마라»가 아니라 «고쳐 쓸 줄»로 읽는다.

D-0342와 같은 부류다 — **거부한 판단은 봇이 읽는 자리에 적어야 막힌다.** 거기서는
결정 기록이었고 여기서는 매니페스트다. 그래서 두 곳이 한 벌인지 센다.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PYPROJECT = ROOT / "core" / "pyproject.toml"
DEPENDABOT = ROOT / ".github" / "dependabot.yml"

CAP = re.compile(r"^\s*([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?[^<]*<\s*([0-9][0-9.]*)")
"""`이름[extra]>=하한,<상한` → (이름, 상한). `<=`는 이 저장소에 없고 받지 않는다."""


def _requirements() -> list[str]:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    project = data["project"]
    found = list(project.get("dependencies", []))
    for group in project.get("optional-dependencies", {}).values():
        found += group
    for group in data.get("dependency-groups", {}).values():
        found += [entry for entry in group if isinstance(entry, str)]
    return found


def declared_caps() -> dict[str, str]:
    """매니페스트가 건 상한. 이름은 PEP 503으로 맞춘다."""
    caps: dict[str, str] = {}
    for line in _requirements():
        matched = CAP.match(line)
        if matched:
            caps[re.sub(r"[-_.]+", "-", matched.group(1)).lower()] = matched.group(2)
    return caps


def ignored_ceilings() -> dict[str, str]:
    """봇의 `uv` 블록이 막는 판. `versions: [">=X"]`만 센다."""
    text = DEPENDABOT.read_text(encoding="utf-8")
    block = next(b for b in re.split(r"\n  - package-ecosystem:", text) if '"uv"' in b)
    pairs = re.findall(
        r'- dependency-name: "([^"]+)"\s*\n\s*versions: \[">=\s*([0-9][0-9.]*)"\]', block
    )
    return {name.lower(): floor for name, floor in pairs}


def test_상한을_세는_자가_비지_않았다() -> None:
    """그물이 비면 아래 시험은 아무것도 안 보고 초록이다 (D-0230)."""
    assert "pytest" in declared_caps()


def test_매니페스트의_상한은_봇도_넘지_않는다() -> None:
    """**상한 하나마다 같은 판의 `ignore`가 있다** (D-0482).

    없으면 봇이 상한을 넓혀 올리고, CI가 초록이면 사람이 받는다. pytest 9.2는 시험이
    잡아 줬지만 `prefect<4`·`mlflow-skinny<4`가 넘어갈 때도 잡아 줄 시험은 없다.
    """
    caps = declared_caps()
    ignored = ignored_ceilings()
    missing = {name: cap for name, cap in caps.items() if ignored.get(name) != cap}
    assert not missing, (
        f"상한이 봇 설정에 없거나 판이 다르다: {missing} — "
        '.github/dependabot.yml의 uv 블록에 `versions: [">=상한"]`으로 적는다'
    )


def test_봇만_막고_매니페스트는_안_막은_판이_없다() -> None:
    """반대쪽. 상한을 풀고 `ignore`를 남기면 **봇이 영영 안 올린다** — 조용한 쪽이 더 나쁘다."""
    stale = set(ignored_ceilings()) - set(declared_caps())
    assert not stale, f"매니페스트에 상한이 없는데 봇만 막는다: {sorted(stale)}"
