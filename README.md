# MultiAgent Builder for Science

연구 프로젝트에 맞는 멀티에이전트 환경을 만드는 도구입니다.

## 1. 에이전트 환경 준비

에이전트를 돌리는 데 필요한 도구와 계정 연결을 확인합니다. `git`과 `python3`가 있으면 바로 실행할 수 있습니다. macOS, Linux, Windows(WSL)를 지원합니다.

연구 저장소(`PROJECT`) 안에 이 저장소를 받습니다.

```sh
cd PROJECT
git clone https://github.com/sunghwanism/MultiAgent-Builder-for-Science multi-agent-builder
cd multi-agent-builder
```

이 폴더에서 `claude`, `codex`, `agy` 중 하나를 열고, **쓸 서비스를 적어** 이렇게 말합니다.

> 내가 쓸 서비스는 claude, codex야. 에이전트 환경을 준비해 줘.

이후는 에이전트가 진행합니다.

1. 운영체제는 자동으로 감지합니다. 쓸 서비스를 지정하지 않았다면 먼저 묻습니다.
2. 고른 서비스의 설치와 로그인, herdr, graphify, Obsidian을 확인합니다.
3. 없는 항목과 실행할 명령을 보여 주고, 동의받은 항목만 설치합니다.
4. 로그인은 사용자가 자기 터미널에서 직접 합니다. 비밀번호나 키는 에이전트에게 주지 않습니다. 고른 서비스에 모두 로그인하기 전에는 herdr 설치가 `blocked`로 막힙니다.
5. 다시 확인해 `environment: ready`가 나오면 끝입니다.

| 항목 | 용도 |
|---|---|
| `git`, `uv` | herdr-setup 저장소 복제와 Graphify 설치 |
| Claude Code, Codex CLI, Antigravity CLI(`agy`) | 에이전트. 고른 것만 설치와 로그인을 확인 |
| [herdr](https://herdr.dev) | 에이전트를 패널에 띄움. 고른 서비스마다 연동을 확인 |
| graphify | 코드를 지식그래프로 만듦. 고른 서비스마다 스킬을 확인 |
| Obsidian | 지식그래프 노트 열기. 기본 설치 대상이며 요청 시 제외 |

Obsidian을 원하지 않으면 “Obsidian은 설치하지 마”라고 알려 주세요. 에이전트는 설치와 재검사 때마다 `--no-obsidian`을 붙입니다. Graphify는 항상 필요합니다.

`--os`는 생략할 수 있습니다. 직접 지정한 값이 감지 결과와 다르면 진행을 멈춥니다.

| 운영체제 | `--os` | 참고 |
|---|---|---|
| macOS | `macos` | Homebrew가 있으면 Obsidian도 에이전트가 설치 |
| Linux | `linux` | Flatpak이 있으면 Obsidian도 에이전트가 설치 |
| Windows | `wsl` | WSL 안에서 실행. Obsidian은 Windows에 설치. WSL 없는 Windows는 지원하지 않음 |

herdr는 [herdr-setup](https://github.com/sunghwanism/herdr-setup)(`git@github.com:sunghwanism/herdr-setup.git`)으로 설치합니다. SSH 키가 없으면 HTTPS로 받습니다. 플러그인, 단축키, graphify가 함께 설치되고, `~/.claude/CLAUDE.md`에 멀티 에이전트 규칙이 추가됩니다. herdr가 이미 있으면 플러그인과 단축키는 검사하지 않습니다. 필요하면 "herdr-setup을 다시 실행해 줘"라고 말합니다(`--install herdr`).

### 스킬과 규칙 공유

이 폴더의 스킬과 규칙은 세 CLI가 같은 원본을 씁니다. Claude Code는 `.claude/`, Codex와 `agy`는 `.agents/`에서 읽습니다. `agy`는 규칙 파일(`.agents/rules/`)을 읽고, Codex는 `AGENTS.md`의 안내에 따라 `rules/`를 읽습니다. 스킬이나 규칙을 더하거나 바꾼 뒤에는 다시 맞춥니다.

```sh
uv run python kit/share.py
```

### 아직 에이전트 CLI가 하나도 없다면

터미널에서 직접 실행합니다. 항목마다 설치할지 묻습니다.

```sh
python3 kit/check_env.py --clis claude codex --install
```

Obsidian 설치 질문에 `n`을 입력하면 이번 실행에서 제외합니다. 직접 다시 실행할 때도 제외하려면 다음 명령을 사용합니다.

```sh
python3 kit/check_env.py --clis claude codex --install --no-obsidian
```
