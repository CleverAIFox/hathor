"""빌더 기기의 전제 도구 (D-0484).

맥으로 빌더를 옮기며(D-0483) `make check`가 돌기까지 **네 가지를 손으로 찾았다** —
Rosetta 2 · bash 4+ · ffmpeg · graphviz의 판. 어느 것도 저장소에 안 적혀 있었고, 하나씩
터진 뒤에야 알았다. 문서에 적으면 다음 기기에서 아무도 안 읽는다(D-0067). 그래서
`make doctor`가 묻는다.

| 도구 | 없으면 | 판정 |
|---|---|---|
| ffmpeg | 시험이 `PATH`의 ffmpeg를 전제한다 | 고칠 것 |
| bash 4+ | `tools/make_patch.sh`의 `declare -A`가 죽는다. macOS 기본은 3.2 | 고칠 것 |
| Rosetta 2 (맥 arm64) | `pypandoc-binary` 휠의 pandoc이 x86_64라 docx가 안 나온다 | 고칠 것 |
| graphviz 판 | 렌더러 못(`proposal_source.RENDERERS`)과 다르면 제출본 배포가 막힌다 | 적어 둔다 |

graphviz만 「적어 둔다」인 까닭: 리전(GPU) 기기는 제출본을 안 굽는다. 거기서 `dot`이 없거나
판이 달라도 고칠 것이 아니다.
"""

from __future__ import annotations

import platform as _platform
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

PIN = re.compile(r'^RENDERERS = \{"dot": "([0-9][0-9.]*)"\}', re.MULTILINE)
DOT_VERSION = re.compile(r"version ([0-9][0-9.]*)")


class Finding(NamedTuple):
    ok: bool
    label: str
    detail: str
    hint: str
    """비어 있으면 「적어 둔다」, 차 있으면 「고칠 것」 — `doctor.check`의 약속 그대로다."""


def _capture(command: list[str]) -> str | None:
    """표준 출력과 오류를 합쳐 낸다. 못 돌면 `None`."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return (done.stdout + done.stderr).strip()


def pinned_dot(root: Path) -> str | None:
    """렌더러 못. **한 곳에서만 읽는다** (D-0043) — 여기 다시 적으면 두 벌이 된다."""
    source = root / "tools" / "proposal_source.py"
    if not source.is_file():
        return None
    found = PIN.search(source.read_text(encoding="utf-8"))
    return found.group(1) if found else None


def builder_findings(
    root: Path,
    system: str = sys.platform,
    machine: str = _platform.machine(),
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[[list[str]], str | None] = _capture,
) -> list[Finding]:
    """빌더 도구를 하나씩 본다. 기기를 바꿔 끼울 수 있게 다 인자로 받는다."""
    mac = system == "darwin"
    install = "brew install" if mac else "sudo apt install"
    found: list[Finding] = []

    ffmpeg = which("ffmpeg")
    found.append(
        Finding(
            ffmpeg is not None, "ffmpeg", ffmpeg or "없다", "" if ffmpeg else f"{install} ffmpeg"
        )
    )

    major = run(["bash", "-c", "echo ${BASH_VERSINFO[0]}"])
    bash_ok = major is not None and major.isdigit() and int(major) >= 4
    found.append(
        Finding(
            bash_ok,
            "bash",
            f"{major or '?'}판",
            "" if bash_ok else f"{install} bash — `declare -A`가 4판부터다 (make_patch.sh)",
        )
    )

    if mac and machine == "arm64":
        rosetta = run(["arch", "-x86_64", "/usr/bin/true"]) is not None
        found.append(
            Finding(
                rosetta,
                "Rosetta 2",
                "있다" if rosetta else "없다",
                ""
                if rosetta
                else "softwareupdate --install-rosetta --agree-to-license"
                " — pypandoc-binary의 pandoc이 x86_64다",
            )
        )

    pin = pinned_dot(root)
    banner = run(["dot", "-V"])
    match = DOT_VERSION.search(banner) if banner else None
    have = match.group(1) if match else None
    found.append(
        Finding(
            pin is not None and have == pin,
            "graphviz",
            f"dot {have or '없다'} · 못 {pin or '?'}",
            "",
        )
    )
    return found
