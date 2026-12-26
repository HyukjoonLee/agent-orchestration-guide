# 설치·점검·업데이트·해제

**이 가이드의 기본 사용에는 Orca가 필요합니다.** Orca 설치 → 사용할 에이전트 CLI 설치·로그인 → 이 레포 설정 적용 → Orca 실습 순서로 준비합니다. `orca-cli`·`orchestration` 가이드도 현재 설치 버전에서 사용할 수 있어야 합니다. 외부 제품 설치와 인증은 이 레포가 자동 처리하지 않습니다.

현재 지원 범위는 **macOS + zsh + Python 3.9 이상**입니다. Python 패치 버전을 강제하거나 시스템 Python을 교체하지 않습니다. Git도 필요합니다. Windows·Linux 설치는 검증하지 않았습니다. 새 Mac에서 Git 실행 시 개발 도구가 없다는 안내가 나오면 [Apple Command Line Tools 설치 안내](https://developer.apple.com/documentation/xcode/installing-the-command-line-tools)에 따라 `xcode-select --install`로 설치를 요청할 수 있습니다. 설치 후 `git --version`과 `python3 --version`을 다시 확인하세요. Command Line Tools 설치만으로 Python 3.9 이상이 보장되는 것은 아닙니다.

clone은 파일을 내려받는 단계입니다. `apply`를 실행해야 지침·스킬·명령이 연결됩니다. 이 설치는 에이전트 CLI·Orca 설치, 로그인, 모델 접근 권한, 실행 중인 세션 이전을 대신하지 않습니다.

> **실습 프로젝트 밖에도 적용됩니다.** Orca 스킬과 이 가이드의 설정은 사용자 홈에 설치합니다. `apply`는 선택한 CLI의 새 세션이 모든 프로젝트에서 [공통 지침](../instructions/common.md)과 로컬 프로필을 참조하도록 합니다. 여기에는 팀 배정과 세션 기록을 Git에 올리지 않는 규칙이 포함됩니다. `--dry-run`으로 경로와 추가할 블록을 확인한 후 적용하세요. [해제 절차](#해제)는 가이드가 관리하는 부분만 제거합니다.

## 1. Orca 설치와 CLI 등록

공식 링크 확인일: **2026-11-14**. 이 문서의 설치 명령은 안내용이며 작성 과정에서 앱을 새로 설치하거나 업데이트하지 않았습니다.

- [Orca 공식 다운로드](https://orca.dev/download)
- [Orca 공식 설치 안내](https://orca.dev/docs/install)
- [Orca 공식 문서](https://orca.dev/docs)

다운로드 페이지에서 자신의 Mac에 맞는 **Apple Silicon 또는 Intel** DMG를 선택하고 앱을 설치·실행합니다. 공식 설치 문서의 현재 macOS 요구사항은 13.4 이상이며, 사용할 에이전트 CLI의 요구사항도 함께 확인하세요. Homebrew를 이미 사용한다면 다음 공식 명령으로 설치할 수도 있습니다. DMG와 Homebrew 중 한 방법을 선택합니다.

```bash
brew install --cask stablyai/orca/orca
```

첫 실행에서 필요한 폴더 접근과 기존 설정 가져오기 항목을 확인하세요. 기존 설정 가져오기를 무조건 선택할 필요는 없습니다. Orca에서 작업할 저장소를 추가하고, **Settings → General → Orca CLI**에서 CLI를 등록합니다. 새 터미널에서 다음을 확인합니다. [CLI 등록 안내](https://orca.dev/docs/cli/overview)

```bash
command -v orca
orca --version
orca agent models --help
```

Orca 1.4.323에서 `agent models`의 도움말과 목록 조회를 확인했습니다. 지원하지 않으면 [모델 선택 안내](model-selection.md)에 따라 해당 CLI에서 원인을 확인하세요. Orca에서 목록을 확인할 수 있을 때까지 해당 도구는 배정에서 제외합니다. 버전 번호만으로 기능 지원을 추정하지 마세요.

`orca`를 찾지 못하면 앱의 CLI 등록과 새 터미널의 PATH를 확인하세요. 이 가이드의 명령은 macOS 일반 설치 기준입니다. 다른 운영체제나 개발 빌드의 실행 파일 이름을 그대로 적용하지 않습니다.

## 2. 사용할 에이전트 CLI 설치·로그인

사용할 도구를 하나 이상 선택합니다. 선택한 도구에서 코디네이터·구현·독립 리뷰를 별도 세션으로 진행할 수 있는지 확인합니다. 이미 설치·로그인되어 있다면 재설치 대신 현재 환경을 확인하세요.

| 도구 | 공식 설치·시작 안내 | 설치 시 도구 이름 |
|---|---|---|
| Codex | [Codex CLI](https://learn.chatgpt.com/docs/codex/cli) | `codex` |
| Claude Code | [설치 안내](https://code.claude.com/docs/en/setup) | `claude` |
| Antigravity | [시작 안내](https://antigravity.google/docs/getting-started) | `antigravity` (실행 파일 `agy`) |

사용할 도구만 공식 절차에 따라 설치하고 각 계정으로 로그인합니다. 설치 위치·지원 모델·요금제는 제품별로 확인합니다. Orca 설치나 이 레포 설치가 다른 제품의 인증을 대신하지 않습니다. `ai update`도 최초 설치·로그인 명령은 아닙니다.

Orca에서 사용할 도구로 세션을 열 수 있는지 확인하세요. 실행 파일이 있다는 것과 계정의 모델 접근이 가능한 것은 별개의 확인입니다.

## 3. Orca 실행 스킬 준비

Orca의 `orca-cli`·`orchestration`은 실제 작업 배정과 진행 관리를 위한 실행 가이드입니다. 이 레포의 `agent-team-guide`는 역할·검증 기준을 정하는 정책이며 실행 스킬을 대체하지 않습니다. [공식 스킬 안내](https://orca.dev/docs/cli/skills)

Orca **1.4.323**에서 설치 도움말, 대상별 미리 보기와 두 가이드 조회를 확인했습니다. 실제 설치 쓰기는 실행하지 않았습니다. 아래는 Claude Code를 선택한 예시입니다. **두 설치 명령의 `--agent` 값**을 사용할 도구로 바꾸세요. `codex`, `claude`, `antigravity` 중 여러 개면 `claude,codex`처럼 쉼표로 연결합니다. 생략하면 Orca가 감지한 다른 도구까지 포함될 수 있습니다. 공유 스킬 원본은 `~/.agents/skills`에 설치됩니다.

```bash
orca skills install --help
orca skills install --skill orca-cli --skill orchestration --agent claude --dry-run
orca skills install --skill orca-cli --skill orchestration --agent claude
orca skills get orca-cli
orca skills get orchestration
```

실제 설치 명령은 로컬 스킬 파일을 변경합니다. 먼저 dry-run 결과의 대상 에이전트와 경로를 확인하세요. 건너뛴 항목이나 기존 수정본이 있으면 그 이유를 확인하고, 강제 덮어쓰기로 해결하지 않습니다. 사용할 CLI를 나중에 추가했다면 해당 에이전트에서도 실행 스킬을 읽을 수 있는지 다시 확인하세요.

`skills get` 성공은 가이드 조회 성공이며 설치 위치·에이전트의 인식·워커 실행 성공을 보장하지 않습니다. 명령이 지원되지 않으면 현재 설치가 이 가이드에 필요한 기능을 제공하는지 공식 안내에서 확인하세요.

## 설정 설치 전에 알아둘 범위

현재 `apply`는 Orca가 없어도 파일 연결을 수행합니다. `status`와 `doctor`도 Orca의 워커 실행·리뷰·통합을 검증하지 않습니다. 따라서 이 명령이 성공해도 아직 “같은 운영 환경이 준비됐다”고 판단하지 않습니다. [Orca 운영 준비 기준](orca.md)을 실제 실행으로 확인해야 합니다.

`ai update`와 지침 연결은 기술적으로 Orca 없이도 동작하지만, 이것만으로 이 가이드의 기본 운영 흐름이 충족되지는 않습니다.

## 4. 이 레포의 설정 설치

GitHub에서 이 저장소의 Code 메뉴에 표시되는 HTTPS 또는 SSH 주소를 복사합니다. 비공개 상태라면 먼저 저장소 접근 권한이 필요합니다. 아래 `<복사한 저장소 주소>`는 실제 주소로 바꿔 실행하세요.

```bash
git clone <복사한 저장소 주소> agent-orchestration-guide
cd agent-orchestration-guide
```

계정 토큰을 clone 주소에 넣거나 설정 파일에 기록하지 마세요.

### 도구별 설정 미리 보기

**이미 설치했다면** [가이드 자체 업데이트](#가이드-자체-업데이트)로 기존 설정을 유지하세요. `apply --agents`를 다시 실행하면 역할별 후보가 새로 만들어집니다.

처음 설치할 때는 `--agents`로 사용할 도구를 지정합니다. **아래에서 한 줄만** 실행하세요. 여러 도구를 사용할 때는 `--coordinator`로 조율할 도구를 고릅니다. 표의 조합별 코디네이터는 예시입니다.

> 기존 `ai` 명령이나 셸 설정을 유지하려면 미리 보기와 실제 설치 모두에 [`--skip-ai`](#이미-ai-명령이-있다면)를 붙이세요.

| 사용할 도구 | 설정 미리 보기 |
|---|---|
| Codex | `python3 manage.py apply --agents codex --dry-run` |
| Claude Code | `python3 manage.py apply --agents claude --dry-run` |
| Antigravity | `python3 manage.py apply --agents antigravity --dry-run` |
| Claude Code와 Codex | `python3 manage.py apply --agents claude codex --coordinator claude --dry-run` |
| Codex와 Antigravity | `python3 manage.py apply --agents codex antigravity --coordinator codex --dry-run` |
| Antigravity와 Claude Code | `python3 manage.py apply --agents antigravity claude --coordinator antigravity --dry-run` |
| 세 도구 | `python3 manage.py apply --agents codex claude antigravity --coordinator codex --dry-run` |

`--dry-run`은 사용자 홈을 변경하지 않습니다. 예정 경로, 링크 대상과 추가할 관리 블록을 확인하세요. 기존 개인 지침의 본문은 출력하지 않지만 개인 경로가 포함될 수 있습니다.

### 적용과 확인

변경 범위를 확인했다면 선택한 줄에서 `--dry-run`만 빼고 실행합니다. 새 터미널을 열어 이 저장소로 돌아온 뒤 다음 명령으로 연결 상태, 명령 경로와 역할별 후보를 확인하세요.

```bash
python3 manage.py status
python3 manage.py doctor
python3 manage.py profile
```

기존 터미널은 바뀐 PATH를 아직 읽지 않아 `ai: MISSING`을 표시할 수 있습니다. 에이전트도 새 세션에서 지침을 읽게 하세요.

`python3`가 3.9 미만이면 설치된 `python3.12` 같은 지원 버전으로 위 명령을 실행합니다. 설치된 `ai` 명령은 `python3`가 3.9 미만이면 PATH에서 `python3.99`부터 `python3.9`까지의 고정된 이름을 높은 버전부터 찾습니다.

### 변경되는 경로

| 설치 대상 | 연결되는 원본 또는 동작 |
|---|---|
| `~/.agents/instructions/agent-orchestration-guide.md` | `instructions/common.md` |
| `~/.agents/skills/agent-team-guide/` | `skills/agent-team-guide/` |
| `~/.claude/skills/agent-team-guide/` | Claude 선택 시 같은 스킬 원본 |
| `~/.local/bin/ai` | `bin/ai` |
| `~/.codex/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md` | 선택한 도구에만 가이드·로컬 프로필 참조 블록 추가 |
| 비어 있지 않은 `~/.codex/AGENTS.override.md` | Codex 선택 시 같은 참조 블록 추가 |
| `~/.agents/state/agent-orchestration-guide/profile.json` | 도구 선택·역할별 모델·허용 대체 순서·skip-ai 저장 |
| `~/.zshrc` | `ai` 설치 시 `.local/bin` PATH 관리 블록 추가 |

관리 블록 이름은 `agent-orchestration-guide`입니다. 기존 `agent-settings` 블록·공통 정책 경로는 대체하지 않습니다. 함께 설치하면 두 지침이 읽힐 수 있습니다. 기존 개인 정책을 유지할지 공유판 재현 프로필을 사용할지 시작 요청에 명시하세요. 물리적 파일 보존이 정책 충돌의 자동 해결을 뜻하지는 않습니다.

기존 비관리 파일과 다른 대상을 가리키는 링크를 덮어쓰지 않습니다. 지침·셸 파일 자체가 심볼릭 링크인 경우에도 자동 수정하지 않습니다. 설치가 멈추면 표시된 경로를 확인하고 기존 구성을 보존한 채 배치 방법을 정하세요.

## 도구 선택과 변경

처음 선택한 도구 개수에 관계없이 동일한 역할과 검증 기준을 적용합니다. `--agents`에 사용할 도구만 나열하세요. 하나를 고르면 그 도구가 조율을 맡습니다. 둘 이상이면 `--coordinator`로 지정합니다. 예를 들어 세 도구를 함께 쓰면서 Codex가 조율한다면 아래처럼 구성합니다.

```bash
python3 manage.py apply --agents codex claude antigravity --coordinator codex --dry-run
python3 manage.py apply --agents codex claude antigravity --coordinator codex
python3 manage.py profile
```

**기존 설치 갱신** 시 `python3 manage.py profile`로 version을 확인하세요. 버전 1은 기존 후보와 순서를 유지합니다. 새 배정 정책을 쓰려면 실제 사용할 도구와 옵션을 모두 지정해 미리 본 뒤 버전 2로 다시 생성합니다. 새 프로필에서는 작업 역할마다 여러 도구가 동시에 후보가 될 수 있고, 일반 리뷰와 고난도 리뷰의 목록이 분리됩니다. 이전 설치기는 버전 2를 읽을 수 없습니다.

`apply --agents ...`는 역할별 후보를 새로 구성하므로 fallback·skip-ai 선택을 유지하려면 해당 옵션도 다시 지정해야 합니다. 사용자가 직접 편집한 후보도 다시 생성됩니다. 도구 선택은 이 명령으로만 바꾸며 profile.json의 agents를 직접 편집하지 않습니다. 에이전트는 사용자의 명시 지시 없이 이 명령이나 profile 편집으로 허용 범위를 넓히지 않습니다. `apply`만 실행하면 저장된 설정을 그대로 재사용합니다. 기존 버전에서 업그레이드해 로컬 프로필이 없다면 최초 한 번 도구 선택이 필요합니다.

선택에서 제외한 도구의 이 가이드 관리 블록·소유한 Claude 스킬 링크를 제거하고 개인 지침은 보존합니다. CLI 자체나 인증은 삭제하지 않습니다. 변경 후 새 세션을 열고 `status`를 확인하세요. 이미 실행 중인 세션이나 워커는 자동 종료·재설정하지 않습니다.

`--allow-fallback`은 같은 도구 안에서 [대체 모델](fallback.md)을 추가합니다. 이 옵션이 없어도 버전 2에서 다른 도구가 해당 역할의 첫 후보로 등록돼 있으면 새 작업을 맡을 수 있습니다. 특정 도구만 허용하려면 그 역할의 후보를 제한하세요. [역할별 설정과 재평가](model-selection.md)를 참고하세요.

## 설치 지침과 스킬 인식 확인

새 에이전트 세션에서 공통 지침 경로와 `agent-team-guide/SKILL.md`, 그 안의 `references/runtime-profile.md`를 실제로 읽을 수 있는지 확인하세요. 자동 스킬 목록 노출 여부는 CLI별로 별도 확인이 필요합니다. 목록에 보이지 않는 경우 관리 블록에 연결된 경로를 명시해 읽게 할 수 있으나, 이를 자동 발견 성공으로 기록하지 않습니다. 읽을 수 없다면 작업 배정 전에 설치·권한 상태를 확인하세요.

## 5. Orca에서 첫 작업 요청

설치 후 새 Orca 에이전트 세션을 열어 [첫 실습](../examples/task-list/README.md)을 진행합니다. **설정 레포와 실제 수정할 실습 프로젝트는 별개**입니다. [Orca 운영 안내](orca.md)의 시작 요청문으로 작업 대상·지침 인식·실행 가이드 준비 상태를 먼저 확인하세요.

[실행 사례와 검증 범위](../examples/task-list/results.md)를 참고해 새 환경에서도 실제 워커를 배정하고 보고·검증·리뷰·통합까지 확인하세요.

## 이미 ai 명령이 있다면

`--skip-ai`로 새 `ai` 링크 생성을 건너뛸 수 있습니다. 이때 `.zshrc`도 수정하지 않습니다. 처음부터 건너뛴 경우 로컬 상태 폴더의 `ai-unmanaged` 파일로 기록해 해제할 때도 두 경로를 건드리지 않습니다. 이전에 설치한 링크나 PATH 블록이 있으면 적용할 때는 유지하고 해제할 때 정리합니다. 이전 버전에서 `--skip-ai`를 사용해도 추가됐던 PATH 블록도 정리 대상입니다. 이후 명령은 가이드 폴더에서 `ai` 대신 `python3 manage.py`를 사용하세요.

```bash
python3 manage.py apply --agents claude --skip-ai --dry-run
python3 manage.py apply --agents claude --skip-ai
python3 manage.py status
```

이 선택은 로컬 프로필에 저장되어 다음 apply/status에서도 유지됩니다. 설치기는 `~/.local/bin/ai`의 비관리 파일과 충돌하면 중단합니다. 다른 폴더에 있는 동명 명령은 새 PATH에서 우선순위가 바뀔 수 있습니다. 설치기에서 셸 함수·별칭은 삭제하지 않습니다. 같은 이름의 함수·별칭이 있다면 사용자가 정의를 확인하고 새 터미널에서 실행 파일이 선택되는지 점검해야 합니다.

`.local/bin`은 일반 환경에서 PATH 앞에 추가됩니다. 활성 가상환경의 실행 경로가 PATH에 있으면 그 우선순위를 보존합니다. 이 처리는 `ai`뿐 아니라 `.local/bin`의 다른 명령 선택에도 영향을 줄 수 있습니다.

## ai update

```bash
ai --help
ai update
```

원본의 일괄 업데이트 동작을 계승하고 선택한 도구만 호출하도록 확장했습니다. 로컬 프로필의 도구 순서대로 PATH에서 실행 파일을 찾아 `update` 인자를 전달합니다. 선택하지 않은 도구는 설치되어 있어도 호출하지 않습니다. 프로필이 없거나 잘못되면 실행을 멈춥니다. `ai`는 PATH에서 Python 3.9 이상을 찾아 설치기의 기능을 호출합니다. 없는 도구는 건너뛰고 일부 실패 후에도 나머지를 계속 실행합니다. 성공은 0, 일부 실패 또는 설치 도구가 하나도 없으면 1, 잘못된 인자는 2로 종료합니다.

이 명령은 **실제 설치된 도구를 업데이트**합니다. 설치 방식이나 CLI 버전이 `update`를 지원하지 않으면 실패할 수 있으며 해당 도구의 설치 방식에 맞는 업데이트 절차를 따라야 합니다. 테스트에서는 가짜 CLI로 순서·실패 처리·종료 코드를 확인했고, 사용자 기기의 실제 도구 업데이트는 실행하지 않았습니다.

## 가이드 자체 업데이트

```bash
git status --short --branch
git pull --ff-only
python3 manage.py apply
python3 manage.py status
```

미커밋 변경이나 분기가 있으면 먼저 내용을 대조하세요. 자동 reset·강제 덮어쓰기를 사용하지 않습니다. `--skip-ai` 선택은 저장된 프로필에서 재사용합니다. 링크된 지침·스크립트는 pull된 내용이 반영되고, 관리 블록 변경은 apply로 반영됩니다. 체크아웃을 이동하면 링크가 끊길 수 있으므로 이동 전에 해제하고 새 위치에서 설치하세요.

## 진단과 백업

`status`는 파일 연결과 관리 블록을 검사합니다. `doctor`는 선택한 CLI와 필수 Git·Orca·관리 ai의 경로를 확인하고 선택한 도구의 Codex·Claude 저장 기본값만 읽습니다. 선택하지 않은 도구는 DISABLED이며 진단 실패 원인이 아닙니다. 필요한 CLI가 없거나, PATH에서 먼저 찾은 `ai`가 이 체크아웃의 `bin/ai`가 아니면(다른 `ai`가 가리는 경우) 종료 코드 1입니다. Antigravity 모델 실행·계정 접근·실제 적용 설정은 검사하지 않습니다. 프로젝트별 Claude 기본값은 `doctor --project <프로젝트 경로>`로 확인할 수 있습니다. 진단 출력의 로컬 경로는 외부 공유 전에 확인하세요. 저장된 `service_tier`는 실제 세션 등급이 아닙니다. 재현 프로필의 Standard 목표와 실제 실행 기록을 별도로 대조하고 Fast 등급 상속 여부를 확인하세요.

변경 전 원본은 `~/.agents/state/agent-orchestration-guide/backups/`에 보관합니다. `manifest.json`에 원래 경로와 백업 파일의 대응이 기록됩니다. 설치·해제 중 실패하면 이번 작업을 복구합니다. 백업에는 기존 개인 지침이 포함될 수 있으므로 공유하지 않습니다. 반복 설치로 변경이 없으면 새 백업을 만들지 않습니다.

## 해제

원래 체크아웃 위치에서 실행합니다.

```bash
python3 manage.py uninstall --dry-run
python3 manage.py uninstall
```

이 체크아웃을 가리키는 관리 링크와 가이드 이름의 관리 블록만 제거합니다. 다른 정책 경로가 이미 존재하면 다른 설치의 연결을 지우지 않도록 해제를 중단합니다. 다른 `ai` 명령은 보존하며, 지침 파일의 블록 밖에 나중에 추가한 내용도 유지합니다. 관리 블록 안에서 직접 편집한 내용은 함께 제거되므로 필요한 부분은 먼저 보존하세요.

평가를 확인한 경우 로컬 `assessments/`의 역할별 확인일과 비교값은 남습니다. 해제는 과거 백업 전체를 덮어써 복원하지 않습니다. 빈 지침 파일·빈 디렉터리와 로컬 백업은 남을 수 있습니다. 설치한 CLI·인증·프로젝트 파일도 삭제하지 않습니다. 새 터미널·세션을 열어 적용 상태를 확인하세요.

## 검증 범위

```bash
python3 -m unittest discover -s tests -v
```

임시 홈에서 기존 지침 보존, 반복 설치, 충돌 거부, 설치·해제 실패 복구, 가상환경 PATH, 로컬 기록 제외와 진단 출력 제한을 검사합니다. 단일 도구별 설치, 도구 선택 변경·복구, 허용 후보 선택·소진·계정 제한도 검사합니다. `ai` 테스트는 가짜 CLI만 호출합니다. 실제 각 제품이 지침을 읽는지, 모델 접근이 되는지, 실제 업데이트가 성공하는지는 사용 환경에서 별도로 확인해야 합니다.
