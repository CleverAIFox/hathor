"""빌더 기기의 전제 도구 (D-0484).

맥으로 빌더를 옮기며 네 가지를 하나씩 터진 뒤에 찾았다. `make doctor`가 그것을 묻는지 본다.
기기를 바꿔 끼울 수 있게 `which`·`run`을 가짜로 준다.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from hathor.interfaces.cli.builder_tools import Finding, builder_findings, pinned_dot

ROOT = Path(__file__).resolve().parents[3]


def _fake_run(
    bash: str = "5", dot: str | None = None, rosetta: bool = True
) -> Callable[[list[str]], str | None]:
    def run(command: list[str]) -> str | None:
        if command[0] == "bash":
            return bash
        if command[0] == "arch":
            return "" if rosetta else None
        if command[0] == "dot":
            return dot
        raise AssertionError(command)

    return run


def _by_label(findings: list[Finding]) -> dict[str, Finding]:
    return {finding.label: finding for finding in findings}


def test_못은_저장소의_한_곳에서_읽는다() -> None:
    """그물이 비면 graphviz 줄은 언제나 「적어 둔다」로 지나간다 (D-0230)."""
    assert pinned_dot(ROOT)


def test_다_갖춘_맥은_고칠_것이_없다() -> None:
    pin = pinned_dot(ROOT)
    found = builder_findings(
        ROOT,
        "darwin",
        "arm64",
        lambda _: "/opt/homebrew/bin/ffmpeg",
        _fake_run(dot=f"dot - graphviz version {pin} (20261121.0218)"),
    )
    assert all(finding.ok for finding in found)
    assert set(_by_label(found)) == {"ffmpeg", "bash", "Rosetta 2", "graphviz"}


def test_맥의_기본_bash_3판은_고칠_것이다() -> None:
    """`declare -A`가 4판부터다 — `make_patch.sh`가 죽는다."""
    found = _by_label(builder_findings(ROOT, "darwin", "arm64", lambda _: "x", _fake_run(bash="3")))
    assert not found["bash"].ok
    assert "brew install bash" in found["bash"].hint


def test_Rosetta가_없으면_고칠_것이다() -> None:
    found = _by_label(
        builder_findings(ROOT, "darwin", "arm64", lambda _: "x", _fake_run(rosetta=False))
    )
    assert not found["Rosetta 2"].ok
    assert "--install-rosetta" in found["Rosetta 2"].hint


def test_리눅스는_Rosetta를_묻지_않고_apt를_권한다() -> None:
    found = _by_label(builder_findings(ROOT, "linux", "x86_64", lambda _: None, _fake_run()))
    assert "Rosetta 2" not in found
    assert found["ffmpeg"].hint == "sudo apt install ffmpeg"


def test_graphviz_판이_달라도_적어만_둔다() -> None:
    """리전은 제출본을 안 굽는다 — 거기서 판이 달라도 고칠 것이 아니다."""
    found = _by_label(
        builder_findings(
            ROOT, "linux", "x86_64", lambda _: "x", _fake_run(dot="dot - graphviz version 2.43.0")
        )
    )
    assert not found["graphviz"].ok
    assert found["graphviz"].hint == ""
    assert "2.43.0" in found["graphviz"].detail
