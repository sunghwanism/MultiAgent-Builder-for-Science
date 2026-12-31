# MultiAgent Builder for Science

연구 프로젝트에 맞는 멀티에이전트 환경을 만드는 도구입니다.

## 1. 에이전트 환경 준비

에이전트를 돌리는 데 필요한 도구와 계정 연결을 확인합니다. `git`과 `python3`가 있으면 바로 실행할 수 있습니다. macOS와 Linux를 지원합니다.

연구 저장소(`PROJECT`) 안에 이 저장소를 받습니다.

```sh
cd PROJECT
git clone https://github.com/sunghwanism/MultiAgent-Builder-for-Science multi-agent-builder
cd multi-agent-builder
```

이 폴더에서 `claude`, `codex`, `agy` 중 하나를 열고, **사용할 서비스를 적어** 이렇게 말합니다.

> 내가 쓸 서비스는 claude, codex야. 에이전트 환경을 준비해 줘.

적은 서비스만 확인하고, 적지 않으면 에이전트가 어느 서비스를 쓸지 먼저 묻습니다. 쓰지 않는 서비스는 설치하거나 로그인하지 않아도 됩니다. 에이전트가 환경을 확인하고, 없는 것은 무엇을 설치할지 보여 준 뒤 동의를 받아 설치합니다. 브라우저 로그인은 안내에 따라 직접 합니다. 모든 필수 항목이 `ok`면 끝입니다.

셋 중 하나도 설치돼 있지 않다면 터미널에서 직접 실행합니다. `--clis`에는 쓸 서비스만 적습니다.

```sh
python3 kit/check_env.py --clis claude codex --install
```

| 항목 | 용도 |
|---|---|
| `git`, `uv` | 저장소와 Python 환경 관리 |
| Claude Code, Codex CLI, Antigravity CLI(`agy`) | 에이전트. 고른 것만 설치와 계정 로그인을 확인 |
| [herdr](https://herdr.dev) | 에이전트를 패널에 띄움 |
| graphify | 코드를 지식그래프로 만듦 |
| Obsidian (선택) | 지식그래프 노트 열기 |

- herdr는 [herdr-setup](https://github.com/sunghwanism/herdr-setup)으로 설치합니다. 플러그인, 단축키, graphify가 함께 설치되고, `~/.claude/CLAUDE.md`에 멀티 에이전트 규칙이 추가됩니다. 실행 전에 동의를 묻습니다.
- herdr가 이미 있으면 플러그인과 단축키는 따로 검사하지 않습니다. 필요하면 "herdr-setup을 다시 실행해 줘"라고 말합니다.
