# Orca로 AI 에이전트에게 구현과 리뷰 맡기기

**이혁준** ([@HyukjoonLee](https://github.com/HyukjoonLee)) 지음

Orca에서 AI에게 구현을 맡기고, 다른 세션에서 검토한 뒤, 필요한 수정을 원래 담당에게 돌려보내는 방법을 배우는 한국어 가이드입니다.

“물 마시기”를 체크하고 완료 목록을 열었는데 방금 끝낸 일이 사라졌습니다. **어떤 조건을 주면 AI 리뷰어가 이 문제를 찾아낼까요?**

| 수정 전 · 완료 1개 | 수정 후 · 완료 2개 |
|:---:|:---:|
| ![완료 목록에 책 한 쪽 읽기만 보임](examples/task-list/images/before.png) | ![물 마시기와 책 한 쪽 읽기가 함께 보임](examples/task-list/images/after.png) |

[할 일 목록 실습](examples/task-list/README.md)에서 **진행 중 → 물 마시기 체크 → 완료** 순서로 조작하면 두 항목이 보여야 합니다. 리뷰 과정을 보여주려고 필터를 바꿀 때마다 체크를 초기화하는 오류를 일부러 넣었습니다. Claude Code 리뷰어가 원인을 짚고 원래 구현 담당인 Codex가 고친 뒤, Orca 내장 브라우저에서 같은 순서로 확인한 화면입니다.

**한 가지 CLI로도, 여러 CLI로도 진행할 수 있습니다.** 같은 도구를 쓸 때는 구현에 참여하지 않은 새 세션에 리뷰를 맡깁니다. 오류를 넣기 전에는 Codex 워커 두 명이 구현과 리뷰를 나눠 맡았습니다. Antigravity 워커와 단일 CLI에서의 재작업은 아직 실행하지 않았습니다. [실행 결과와 한계](examples/task-list/results.md)를 확인하세요.

## 라이선스

회사 업무와 유료 프로젝트에 사용할 수 있습니다. 원본이나 수정본을 판매할 때도 아래 조건을 지키면 됩니다.

- **[MIT](LICENSES/MIT.txt)** · 코드와 운영 설정의 사본이나 상당 부분에 저작권 표시와 허가문을 포함하세요.
- **[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.ko)** · 교육 문서, 실습 자료, 이미지와 지시문 템플릿을 공유할 때 저자·출처와 라이선스를 표시하고, 수정했다면 그 사실을 알려 주세요.

[파일별 적용 범위](LICENSE) · [재사용 사례와 출처 표기 예시](docs/sharing.md#자료를-다시-공유할-때)

## 처음이라면

한 번의 실습에서는 작업을 배정하는 코디네이터 외에 구현과 리뷰를 맡는 세션(워커)을 차례로 실행합니다. 이미 인증된 환경에서 첫 구현을 맡긴 뒤 리뷰 보고를 받기까지 약 2분 27초가 걸렸습니다. 설치와 브라우저 점검 시간은 별도입니다. 각 세션은 사용 중인 서비스의 한도를 쓰며, 수정과 재검토에는 추가 사용량이 듭니다.

1. [실습의 완료 조건 6개](examples/task-list/README.md#완료-조건과-수동-확인)를 읽어 보세요. 설치 없이 검토할 내용을 먼저 알 수 있습니다.
2. [Orca와 사용할 CLI를 준비](docs/setup.md)하고 아래 설정을 적용하세요. Codex, Claude Code, Antigravity 중 사용할 도구를 직접 고릅니다.
3. [빈 실습 저장소](examples/task-list/README.md#실습-저장소-준비)를 만들고 [시작 요청문](docs/orca.md#코디네이터에게-처음-전달할-요청)을 전달하세요. 코디네이터가 작업을 배정하고 결과를 완료 조건과 대조합니다.

## 설치해서 사용하기

[Orca 설치와 준비](docs/setup.md)에서 CLI 등록, 사용할 에이전트 CLI의 설치·로그인, Orca 실행 스킬 준비를 마칩니다. macOS·zsh·Git·Python 3.9 이상 환경에서 이 저장소를 clone하고 해당 폴더로 이동합니다.

> **설치 범위** — `apply`는 선택한 CLI의 사용자 지침을 바꿉니다. 다른 프로젝트의 새 세션에서도 역할 배정과 로컬 기록 규칙을 읽게 됩니다. 기본 설치는 `~/.local/bin/ai`와 `~/.zshrc`의 PATH도 설정합니다. 처음부터 `--skip-ai`를 붙이면 이 두 작업을 건너뜁니다. [변경 경로와 백업](docs/setup.md#4-이-레포의-설정-설치) · [해제 방법](docs/setup.md#해제)

<details>
<summary>도구 조합별 설정 미리 보기 명령 펼치기</summary>

자신의 구성에 맞는 한 줄만 골라 실행하세요. 도구를 여럿 고르면 그중 하나를 코디네이터로 지정합니다. 아래 코디네이터는 예시입니다.

| 사용할 도구 | 설정 미리 보기 |
|---|---|
| Codex | `python3 manage.py apply --agents codex --dry-run` |
| Claude Code | `python3 manage.py apply --agents claude --dry-run` |
| Antigravity | `python3 manage.py apply --agents antigravity --dry-run` |
| Claude Code와 Codex | `python3 manage.py apply --agents claude codex --coordinator claude --dry-run` |
| Codex와 Antigravity | `python3 manage.py apply --agents codex antigravity --coordinator codex --dry-run` |
| Antigravity와 Claude Code | `python3 manage.py apply --agents antigravity claude --coordinator antigravity --dry-run` |
| 세 도구 | `python3 manage.py apply --agents codex claude antigravity --coordinator codex --dry-run` |

</details>

기존 `ai` 명령을 유지하려면 미리 보기와 실제 설치 모두에 `--skip-ai`를 추가합니다. 적용할 때는 선택한 줄에서 `--dry-run`만 빼고 실행하세요. 기존 설정을 유지하며 가이드를 업데이트할 때는 [인자 없는 apply](docs/setup.md#가이드-자체-업데이트)를 사용합니다.

새 터미널에서 같은 폴더로 돌아와 연결과 선택을 확인합니다.

```bash
python3 manage.py status
python3 manage.py doctor
python3 manage.py profile
```

설치가 성공하면 설정 파일이 연결됩니다. `status`는 연결 상태, `doctor`는 경로와 일부 기본값, `profile`은 허용한 도구와 후보를 보여줍니다. [운영 준비](docs/orca.md#운영-준비-완료-기준)는 실제 워커의 실행·보고와 독립 리뷰까지 직접 확인하세요.

## 실습을 마쳤다면

| 궁금한 점 | 읽을 문서 |
|---|---|
| 어떤 일을 나누고 언제 혼자 끝낼까? | [역할의 의미](docs/concepts.md) · [순차·병렬 구성](docs/multi-agent.md) |
| 모델이 새로 나오면 어떻게 판단할까? | [모델 선택과 재평가](docs/model-selection.md) · [한도와 인계](docs/fallback.md) |
| 작업을 어떻게 전달하고 마무리할까? | [지시문 템플릿](templates/prompts.md) · [충돌과 재작업](docs/workflow.md) |
| 설치하면 어떤 지침을 읽을까? | [공통 지침](instructions/common.md) · [팀 스킬](skills/agent-team-guide/SKILL.md) · [공유 범위](docs/inherited-features.md) |
| 결과를 공유해도 될까? | [공유 전 점검](docs/sharing.md) |

`ai update`는 선택한 CLI를 업데이트합니다. `ai assess`는 Orca 모델 목록과 평가 시점을 확인하고, `ai route`는 허용된 후보 안에서 담당을 추천합니다. 새 모델을 발견해도 허용 범위는 그대로 유지합니다. 실제 실행과 한도에 따른 전환은 Orca 코디네이터가 맡습니다.
