# 에이전트 팀 운영 가이드와 설정 도구

Orca에서 AI 에이전트에게 작업을 맡기고, 결과를 독립적으로 검토하고, 완료 여부를 판단하는 방법을 배우는 한국어 가이드입니다. 역할별 운영 지침과 설정 도구를 함께 제공합니다.

**사용할 CLI는 직접 고릅니다.** 같은 CLI에서 구현과 리뷰를 별도 세션에 맡길 수 있고, 서로 다른 CLI에 나눠 맡길 수도 있습니다. 도구 수와 관계없이 작업 범위, 위험도, 검증 방법을 먼저 정합니다.

> 설치와 배정 계산은 임시 환경에서 테스트했습니다. Orca에서 워커 배정부터 독립 리뷰와 통합까지 이어지는 실습은 아직 전체 실행으로 검증하지 않았습니다.

## 설치해서 사용하기

[Orca 설치와 준비](docs/setup.md)에서 CLI 등록, 사용할 에이전트 CLI의 설치·로그인, Orca 실행 스킬 준비를 마칩니다. macOS·zsh·Git·Python 3.9 이상 환경에서 이 저장소를 clone하고 해당 폴더로 이동합니다.

> **설치 범위** — `apply`는 선택한 CLI의 사용자 지침을 바꿉니다. 다른 프로젝트의 새 세션에서도 역할 배정과 로컬 기록 규칙을 읽게 됩니다. 기본 설치는 `~/.local/bin/ai`와 `~/.zshrc`의 PATH도 설정합니다. 처음부터 `--skip-ai`를 붙이면 이 두 작업을 건너뜁니다. [변경 경로와 백업](docs/setup.md#4-이-레포의-설정-설치) · [해제 방법](docs/setup.md#해제)

아래에서 **자신의 구성에 맞는 한 줄만** 골라 변경 예정 경로와 역할별 후보를 확인하세요. 조합과 코디네이터는 예시입니다. 도구가 여럿일 때는 그중 하나를 코디네이터로 지정합니다.

| 사용할 도구 | 설정 미리 보기 |
|---|---|
| Codex | `python3 manage.py apply --agents codex --dry-run` |
| Claude Code | `python3 manage.py apply --agents claude --dry-run` |
| Antigravity | `python3 manage.py apply --agents antigravity --dry-run` |
| Claude Code와 Codex | `python3 manage.py apply --agents claude codex --coordinator claude --dry-run` |
| Codex와 Antigravity | `python3 manage.py apply --agents codex antigravity --coordinator codex --dry-run` |
| Antigravity와 Claude Code | `python3 manage.py apply --agents antigravity claude --coordinator antigravity --dry-run` |
| 세 도구 | `python3 manage.py apply --agents codex claude antigravity --coordinator codex --dry-run` |

기존 `ai` 명령을 유지하려면 미리 보기와 실제 설치 모두에 `--skip-ai`를 추가합니다. 적용할 때는 선택한 줄에서 `--dry-run`만 빼고 실행하세요. 기존 설정을 유지하며 가이드를 업데이트할 때는 [인자 없는 apply](docs/setup.md#가이드-자체-업데이트)를 사용합니다.

새 터미널에서 같은 폴더로 돌아와 연결과 선택을 확인합니다.

```bash
python3 manage.py status
python3 manage.py doctor
python3 manage.py profile
```

이제 별도의 [실습 저장소](examples/task-list/README.md)를 준비하고 [Orca 시작 요청문](docs/orca.md)을 사용하세요. 모델 선정은 [역할별로 다시 평가](docs/model-selection.md)합니다. 새로운 모델이 보여도 사용자가 허용한 범위를 자동으로 넓히지 않습니다.

## 어디서 시작하나요?

1. [개념과 역할](docs/concepts.md): 에이전트·코디네이터·오케스트레이션의 관계
2. [멀티 에이전트 구성](docs/multi-agent.md): 단일·순차·병렬 구성과 작업 분할
3. [역할별 모델 선택](docs/model-selection.md): 허용 후보, 모델 재평가, 사용량과 독립 리뷰
4. [첫 실습](examples/task-list/README.md): 가상의 할 일 목록에 필터 추가하기
5. [지시문 템플릿](templates/prompts.md): 코디네이터·구현자·리뷰어에게 전달할 내용
6. [진행과 실패 관리](docs/workflow.md): 충돌, 재작업, 인계, 완료 판단
7. [Orca에 적용하기](docs/orca.md): 개념을 실제 작업 환경에 연결하기

## 가장 작은 운영 흐름

```mermaid
flowchart LR
    U[사용자: 목적과 범위] --> C[코디네이터: 작업 명세]
    C --> I[구현 담당: 수정과 검증]
    I --> R[독립 리뷰: 근거 확인]
    R -->|수정 필요| I
    R -->|확인 완료| C
    C --> F[완료 조건 대조와 결과 보고]
```

오케스트레이션은 작업을 나누고 순서와 담당을 정해 결과를 통합하는 과정입니다. 코디네이터는 이 과정을 관리합니다. 이 흐름의 역할을 항상 별도 에이전트로 만들 필요는 없습니다. 작은 수정은 한 에이전트로 끝내고, 분리했을 때 검증이나 집중에 도움이 되는 경우에만 역할을 늘립니다. 역할 수와 동시 실행 수는 다릅니다.

실습에서는 같은 변경을 구현한 세션이 독립 리뷰까지 맡지 않도록 합니다. 같은 모델의 새 세션도 가능합니다.

## 설치 완료와 운영 준비 완료

`apply` 성공은 파일 연결 완료입니다. `status`는 연결을 검사하고 `doctor`는 경로·일부 기본값을 표시합니다. 현재 설치기는 Orca 설치를 강제 검사하지 않으며, 세 명령의 성공이 Orca 워커 실행 성공을 뜻하지 않습니다.

**운영 준비 완료**는 Orca에서 코디네이터의 작업 배정, 워커 실행·보고, 독립 리뷰, 결과 통합까지 작은 작업으로 확인했을 때 판단합니다. 이 저장소는 아직 해당 전체 흐름을 실제 실행으로 검증하지 않았습니다. [Orca 운영 준비 기준](docs/orca.md)을 확인하세요.

## 이 저장소의 범위

설치 가능한 [공통 운영 지침](instructions/common.md)과 [팀 스킬](skills/agent-team-guide/SKILL.md), 선택한 CLI를 업데이트하는 `ai update`, 설치·점검·해제 도구와 교육용 설명을 제공합니다. 선택한 도구와 역할별 후보를 로컬에 저장합니다. `ai assess`는 Orca 모델 목록과 평가 시점을 확인하고, `ai route`는 허용된 후보를 계산합니다. 에이전트 실행기·Orca 설치 프로그램·백그라운드 한도 감시기는 포함하지 않습니다. 한도 확인 후 실제 전환은 [전환·인계 절차](docs/fallback.md)에 따라 Orca 코디네이터가 수행합니다. 개인 작업 기록, 실제 서비스 정보, 인증정보 없이 가상의 사례만 사용합니다.

[공유판에 포함한 기능](docs/inherited-features.md)을 확인할 수 있습니다. 실습 결과를 다른 사람에게 전달하기 전에는 [공유 점검](docs/sharing.md)을 확인하세요. 외부 제품의 설치·모델 실행 절차는 사용하는 버전의 안내로 확인합니다. 설치 도구의 검증과 실제 에이전트 실행 검증은 구분합니다.
