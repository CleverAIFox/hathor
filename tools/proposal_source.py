#!/usr/bin/env python3
"""기획서의 정본을 `MASTER.md`에서 읽는다 (D-0221).

### 왜 따로 두나

기획서는 `MASTER.md` Part I ~ III를 **그대로** 밖에 내는 판이다. 빌드 도구
(`build_proposal.py` · `proposal_body.py`) · 그림 도구(`render_figures.py` ·
`render_charts.py`) · 화면과 대조 검사(`render_proposal.py`)가 **같은 자리를 같은
방식으로** 읽어야 한다. 네 곳이 제각기 자르면 한
곳만 경계를 바꾸는 날이 온다 — 그래서 자르는 법을 여기 한 곳에 둔다.

**표준 라이브러리만 쓴다.** `render_proposal.py`가 CI에서 이것을 부르고, CI에는 pandoc ·
graphviz · matplotlib이 없다.

### 지문

빌드가 정본 구간의 sha256을 docx 속성에 적는다. `render_proposal.py`가 지금 구간의 지문과
맞대어 **기획서가 `MASTER.md`보다 낡았는지** 본다. 숫자 몇 개가 아니라 **Part I ~ III
전체**가 대조 대상이 된다.

### 자물쇠

지문은 **정본**만 본다. 정본이 그대로여도 **생성기가 바뀌면 제출본은 낡는다** — 그 구멍은
`LOCK`(`docs/proposal/build.lock.json`)이 막는다 (D-0376).
"""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER = "docs/MASTER.md"

START = "## 취향 잠재 표현 기반 종단간 AI 음악 창작 시스템"
"""기획서가 시작하는 자리 — 표지 문구와 ※ 전제가 여기서부터다."""

END = "## 부록 A."
"""기획서가 끝나는 자리. 부록 · 작업 원칙 · 결정 대장은 안에서만 쓴다."""

FINGERPRINT = "hathor-source-sha256:"
"""docx 속성(`dc:description`)에 적는 머리말."""


class SourceError(LookupError):
    """정본의 모양이 도구의 기대와 다르다. **조용히 넘어가지 않는다.**"""


def master_text(root: Path = ROOT) -> str:
    return (root / MASTER).read_text(encoding="utf-8")


def source(root: Path = ROOT) -> str:
    """기획서가 되는 구간. 표지 문구부터 12절 끝까지."""
    text = master_text(root)
    start = text.find(START)
    end = text.find(END)
    if start < 0 or end < 0 or end <= start:
        raise SourceError(f"{MASTER}에서 `{START}` ~ `{END}` 구간을 못 찾았다")
    return text[start:end].rstrip() + "\n"


def fingerprint(root: Path = ROOT) -> str:
    return hashlib.sha256(source(root).encode("utf-8")).hexdigest()


def section(text: str, heading: str) -> str:
    """`heading`으로 시작하는 줄부터 **같거나 높은 단계의 다음 제목** 앞까지."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip() == heading.strip():
            level = len(line) - len(line.lstrip("#"))
            end = len(lines)
            for later in range(index + 1, len(lines)):
                match = re.match(r"^(#+) ", lines[later])
                if match and len(match.group(1)) <= level:
                    end = later
                    break
            return "\n".join(lines[index:end])
    raise SourceError(f"제목 `{heading}`이 없다")


@dataclass(frozen=True)
class Table:
    header: list[str]
    rows: list[list[str]]

    def column(self, name: str) -> list[str]:
        if name not in self.header:
            raise SourceError(f"표에 `{name}` 열이 없다 — 있는 열: {self.header}")
        index = self.header.index(name)
        return [row[index] for row in self.rows]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def tables(text: str) -> list[Table]:
    """마크다운 표 전부. 구분선(`|---|`)이 있어야 표로 본다."""
    found: list[Table] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines) - 1:
        if lines[index].lstrip().startswith("|") and re.match(
            r"^\s*\|[\s:|-]+\|\s*$", lines[index + 1]
        ):
            header = _cells(lines[index])
            rows: list[list[str]] = []
            index += 2
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                cells = _cells(lines[index])
                rows.append((cells + [""] * len(header))[: len(header)])
                index += 1
            found.append(Table(header, rows))
        else:
            index += 1
    return found


def table(heading: str, nth: int = 0, root: Path = ROOT) -> Table:
    """`heading` 절의 `nth`번째 표."""
    found = tables(section(source(root), heading))
    if len(found) <= nth:
        raise SourceError(f"`{heading}` 절에 표가 {nth + 1}개 없다")
    return found[nth]


def code_block(heading: str, root: Path = ROOT) -> str:
    """`heading` 절의 첫 코드 블록 본문."""
    match = re.search(r"```[a-z]*\n(.*?)\n```", section(source(root), heading), re.S)
    if not match:
        raise SourceError(f"`{heading}` 절에 코드 블록이 없다")
    return match.group(1)


def plain(cell: str) -> str:
    """표 칸의 마크다운 표기를 걷는다 — 굵게 · 백틱 · 취소선 · `<br>`."""
    cell = cell.replace("<br>", " ")
    return re.sub(r"\*\*|`|~~", "", cell).strip()


def number(cell: str) -> float:
    """칸에서 첫 수. `3.7/0.8/0.7%`는 3.7이다."""
    match = re.search(r"-?\d[\d,]*(?:\.\d+)?", plain(cell))
    if not match:
        raise SourceError(f"`{cell}`에 수가 없다")
    return float(match.group(0).replace(",", ""))


LOCK_NAME = "site/proposal.lock.json"
LOCK = ROOT / LOCK_NAME
"""제출본 옆의 **자물쇠** (D-0376). 생성기의 지문을 적어 둔다.

`docs/` 바로 아래, 제출본 옆이다. **하위 폴더를 만들지 않는다** (D-0187) — thoth는
`docs/proposal/build.lock.json`에 두지만 이쪽 `docs/`는 축 셋과 시제 밖 파일만 받는다.

이름을 따로 두는 까닭: 판정 글에 **저장소 기준 경로**를 적어야 사람이 그 자리를 찾는다.
`LOCK.relative_to(ROOT)`는 시험이 다른 자리를 물릴 때 터진다 — 그 예외는 판정이 아니다.
"""

GENERATORS = (
    "tools/build_proposal.py",
    "tools/proposal_body.py",
    "tools/proposal_source.py",
    "tools/render_figures.py",
    "tools/render_charts.py",
    "site/proposal.template.html",
)
"""**제출본을 만드는 것 전부** (D-0376).

정본(`MASTER` Part I ~ III)이 안 바뀌어도 **이것들이 바뀌면 제출본은 낡는다.** 지문은
정본만 보므로 그 낡음을 아무도 못 봤다 — 실측으로 생성기를 건드린 판 11 중 **1판**이
docx를 다시 안 내고 지나갔다.

**바이트로 견주지 않는다.** docx는 zip이라 같은 입력에서 같은 바이트가 안 나온다
(graphviz 판이 기기마다 다르다: 2.43.0 ↔ 14.1.2). 그래서 **입력의 지문**을 적는다 —
thoth가 제 §126에서 같은 결론에 닿았고, 그 말을 그대로 빌린다:
*«docx 를 바이트로 견주지 않는다 … 그래서 입력의 지문을 적는다. 봉인과 같은 꼴이다.»*
"""


RENDERERS = {"dot": "16.1.2"}
"""제출본의 그림을 그리는 **렌더러의 못** (D-0377).

**빌더가 맥으로 바뀌었다** (D-0483). 윈도+WSL의 14.1.2에서 맥 Homebrew의 16.1.2로 옮겼다.
못은 «누구의 기기인가»를 박는 것이라 기기가 바뀌면 같이 바뀐다.

### 왜 못을 박나

D-0376이 **입력**에 자물쇠를 채웠다. 그런데 같은 입력에서 **두 기기가 다른 그림을 내고
둘 다 통과한다** — 실측: 그의 `dot` 14.1.2와 내 컨테이너 2.43.0이 같은 `dot` 입력에서
**그림 높이가 15~27% 다른** PNG를 냈다. *«빌더는 그의 기기다»*는 그때까지 **주장**이었고
아무 관문도 그것을 안 봤다.

### 왜 `dot` 하나인가

파이썬 쪽(matplotlib 3.11.2 · python-docx · pandoc)은 **`uv.lock`이 이미 못으로 박는다** —
두 기기에서 같은 판이 깔린다. `dot`은 운영체제 패키지라 **아무도 안 박는다.** 안 박힌
하나만 박는다 (GR-0.5 — 안 센 것을 박지 않는다).

자물쇠에는 **실제로 돈 판**을 적고, 여기 못과 다르면 **배포에서 막는다.** 내 컨테이너가
낸 판은 2.43.0으로 적히고 배포가 멈춘다 → `# hathor-after: proposal`이 그의 기기에서
14.1.2로 다시 낸다. 기기 의존이 **선언되고 관문이 문다.**
"""


def generator_marks() -> dict[str, str]:
    """생성기마다 sha256 앞 16자. **없는 파일은 「없다」** — 조용히 빠지지 않는다."""
    marks = {}
    for name in GENERATORS:
        path = ROOT / name
        marks[name] = (
            hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else "없다"
        )
    return marks


def locked() -> dict[str, str]:
    """자물쇠에 적힌 지문. 파일이 없으면 **빈 것** — `stale()`이 그것을 문제로 든다."""
    if not LOCK.is_file():
        return {}
    try:
        kept = json.loads(LOCK.read_text(encoding="utf-8"))["생성기"]
        return {str(name): str(mark) for name, mark in kept.items()}
    except (json.JSONDecodeError, AttributeError, TypeError, KeyError) as error:
        raise SourceError(f"{LOCK_NAME}가 깨졌다: {error}") from error


def recorded_figures() -> dict[str, str]:
    """자물쇠에 적힌 **그림 이름표** — 이름 → sha256 (D-0393). 옛 자물쇠에는 없다."""
    if not LOCK.is_file():
        return {}
    kept = json.loads(LOCK.read_text(encoding="utf-8")).get("그림", {})
    return {str(name): str(mark) for name, mark in kept.items()}


def recorded_renderers() -> dict[str, str]:
    """자물쇠에 적힌 **실제로 돈** 렌더러 판. 옛 자물쇠에는 없다 — 빈 것으로 읽는다."""
    if not LOCK.is_file():
        return {}
    kept = json.loads(LOCK.read_text(encoding="utf-8")).get("렌더러", {})
    return {str(name): str(mark) for name, mark in kept.items()}


def stale() -> list[str]:
    """**제출본이 선언보다 낡았나** (D-0376 · D-0377). 빈 목록이 초록이다.

    **양방향으로 본다** (D-0363). 지문이 어긋난 것만 보면 `GENERATORS`에서 이름을
    빼는 날 자물쇠에 남은 줄이 조용히 죽는다.
    """
    want = generator_marks()
    have = locked()
    if not have:
        return [f"{LOCK_NAME}가 없다 — `make proposal`이 적는다"]
    problems = [
        f"`{name}`이 바뀌었는데 제출본을 다시 안 냈다 "
        f"(자물쇠 {have.get(name, '없다')} ↔ 지금 {mark})"
        for name, mark in want.items()
        if have.get(name) != mark
    ]
    problems += [
        f"자물쇠에 `{name}`이 남아 있다 — 생성기 목록에서 빠졌다"
        for name in sorted(have)
        if name not in want
    ]
    drawn = recorded_renderers()
    problems += [
        f"제출본을 {name} {drawn.get(name, '안 적혔다')}이 그렸다 — 못은 {pinned}다. "
        "그 판이 깔린 기기에서 `make proposal`을 돌린다 (D-0377)"
        for name, pinned in RENDERERS.items()
        if drawn.get(name) != pinned
    ]
    return problems


if __name__ == "__main__":
    print(f"{MASTER} 기획서 구간 · {len(source().splitlines())}줄 · 지문 {fingerprint()[:16]}")


DOCX = ROOT / "site" / "proposal.docx"
"""제출본. **그림의 정본이기도 하다** (D-0391)."""


def baked() -> dict[str, str]:
    """**제출본 안에 든 그림**의 sha256. 자물쇠가 지키는 쪽이다 (D-0377).

    `python-docx`는 넣은 PNG를 **재압축하지 않는다** — 실측으로 28장 전부 바이트가
    같았다. 그래서 docx가 그림의 정본 노릇을 하고, **따로 커밋할 까닭이 없다**
    (3.5MB를 아낀다).
    """
    with zipfile.ZipFile(DOCX) as bundle:
        return {
            name: hashlib.sha256(bundle.read(name)).hexdigest()
            for name in bundle.namelist()
            if name.startswith("word/media/")
        }


def unpack(into: Path) -> list[str]:
    """제출본 속 그림을 **이름 그대로** 꺼낸다 (D-0393). 문제를 낸다.

    ### 왜 꺼내나 — 다시 그리면 갈린다

    D-0391이 못 재던 것을 재는 자를 놓았고 **하루 만에 답이 왔다**: 러너가 다시 그린
    **16장이 제출본과 달랐다.** `graphviz`로 그리는 것만 그랬고 `matplotlib` 차트
    12장은 같았다 — **판을 박은 쪽은 멀쩡하고 안 박은 쪽만 갈렸다.**

    러너에 `dot 14.1.2`를 깔 길이 없다(ubuntu-24.04 apt는 2.43.0). 그러나 **제출본
    안에 그 판이 그린 PNG가 그대로 들어 있다** — `python-docx`가 재압축을 안 하므로
    꺼내 쓰면 웹과 PDF가 **같은 바이트**를 본다. 따로 커밋할 것도(3.5MB), 러너가
    다시 그릴 것도 없다.

    ### 이름표는 자물쇠가 든다

    zip 안의 이름은 `word/media/rId10.png`라 쓸모가 없다. `seal()`이 **이름 → sha256**
    표를 적어 두므로 해시로 되찾는다 (실측 28/28).
    """
    marks = recorded_figures()
    if not marks:
        return ["자물쇠에 그림 이름표가 없다. `make proposal`로 다시 낸다 (D-0393)"]
    inside = {digest: name for name, digest in baked().items()}
    into.mkdir(parents=True, exist_ok=True)
    missing: list[str] = []
    with zipfile.ZipFile(DOCX) as bundle:
        found = {
            hashlib.sha256(bundle.read(one)).hexdigest(): one
            for one in bundle.namelist()
            if one.startswith("word/media/")
        }
        for name, digest in marks.items():
            where = found.get(digest)
            if where is None:
                missing.append(name)
                continue
            (into / name).write_bytes(bundle.read(where))
    if missing:
        return [
            f"제출본에서 그림 {len(missing)}장을 못 찾았다: {' '.join(sorted(missing)[:5])}"
            f"{' …' if len(missing) > 5 else ''}. 자물쇠가 제출본보다 낡았다 (D-0393)"
        ]
    if len(marks) != len(inside):
        return [f"자물쇠가 {len(marks)}장을 드는데 제출본에는 {len(inside)}장이 있다"]
    return []


def redrawn(where: Path) -> list[str]:
    """**다시 그린 그림이 제출본 속 그림과 같은가** (D-0391).

    ### 러너 쪽에 못이 없었다

    D-0368이 *«사본을 옮기는 대신 같은 정본에서 다시 그린다»*를 골랐다. 그 전제는
    **«같은 정본 + 같은 도구 = 같은 그림»**인데, D-0377이 그 전제가 깨질 수 있다는 것을
    찾아 `RENDERERS`로 **그의 기기**를 박았다. **러너는 안 박았다.**

    배포 잡은 PDF를 **그의 docx에서** 굽고 그림은 **러너가 다시 그린다.** 둘이 다르면
    같은 사이트에 **두 판의 그림**이 올라간다 — 웹에서 보는 그림과 PDF 속 그림이 다르다.

    러너에 `dot 14.1.2`를 깔 길이 없으므로(ubuntu-24.04 apt는 2.43.0) **맞추는 대신
    견준다.** 같으면 그것이 증명이고, 다르면 **배포가 멈춘다** — 못 잰 것을 괜찮다고
    적지 않는다 (GR-0.5).
    """
    inside = set(baked().values())
    if not inside:
        return ["제출본에 그림이 한 장도 없다 — 자르는 법이 깨졌다"]
    found = sorted(where.glob("*.png"))
    if not found:
        return [f"{where}에 그림이 없다. 먼저 `render_figures.py --out`을 돌린다"]
    odd = [one.name for one in found if hashlib.sha256(one.read_bytes()).hexdigest() not in inside]
    if odd:
        return [
            f"다시 그린 그림 {len(odd)}장이 제출본 속 그림과 다르다: {' '.join(odd[:5])}"
            f"{' …' if len(odd) > 5 else ''}. **웹과 PDF가 갈린다** — "
            f"그리는 판이 다르다 (못: dot {RENDERERS['dot']}) (D-0391)"
        ]
    return []
