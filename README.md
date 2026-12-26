# AI 에이전트 오케스트레이션 가이드

**이혁준** ([@HyukjoonLee](https://github.com/HyukjoonLee)) 지음

## 이 저장소를 만든 이유

**어떤 모델에 구현을 맡길까? 그 모델이 놓친 문제는 누가 찾아낼까?**

AI와 함께 개발할 때마다 하던 고민입니다. 저는 여러 AI 세션을 관리할 수 있는 **Orca**에서 구현과 리뷰를 나눠 맡기고, 반복하던 지시를 규칙으로 정리했습니다.

다른 개발자도 직접 해 볼 수 있도록 제가 쓰는 [운영 규칙](docs/inherited-features.md), [설정 도구](docs/setup.md), [작업 요청문](templates/prompts.md)을 공유합니다.

## 작업은 어떻게 진행되나요?

**오케스트레이션**은 작업을 나누고 순서를 정해 결과를 모으는 과정입니다. 이 일을 맡는 AI를 **코디네이터**라고 부릅니다.

```mermaid
flowchart TD
    A(["완료 조건 확인과 작업 배정"]) --> B["구현과 테스트"]
    B --> C["별도 세션의 독립 리뷰"]
    C -->|수정 요청| B
    C -->|통과| D(["코디네이터의 최종 확인"])
```

Codex, Claude Code, Antigravity 중 사용할 도구를 고르세요. **한 도구에서 세션을 나누거나 여러 도구에 역할을 나눌 수 있습니다.** 리뷰는 구현에 참여하지 않은 세션에 맡깁니다.

## 설치해서 사용하기

**준비물** · macOS, zsh, Git, Python 3.9 이상, Orca와 사용할 에이전트 CLI

> **설치 전 확인** · 설치 명령 `apply`는 다른 프로젝트에도 적용되는 사용자 지침을 바꿉니다. `ai` 명령 설치와 `~/.zshrc` 변경을 건너뛰려면 처음부터 `--skip-ai`를 붙이세요. [변경 경로](docs/setup.md#변경되는-경로) · [해제 방법](docs/setup.md#해제)

1. [Orca와 CLI를 준비](docs/setup.md)하고 사용할 도구에 로그인하세요.
2. [도구별 설치 명령](docs/setup.md#도구별-설정-미리-보기)으로 변경 내용을 미리 보고 적용하세요. 이미 설치했다면 [업데이트 절차](docs/setup.md#가이드-자체-업데이트)를 따르세요.
3. [첫 실습](examples/task-list/README.md)에서 [시작 요청문](docs/orca.md#코디네이터에게-처음-전달할-요청)을 전달해 실제 배정과 리뷰까지 확인하세요.

## 첫 실습에서 확인한 것

**할 일 목록**을 만들고 리뷰하는 과정을 두 가지 구성으로 확인했습니다.

- **Codex**의 두 세션이 구현과 리뷰를 나눠 맡았습니다. 브라우저에서 완료 조건 6개를 모두 확인했습니다.
- 실습용으로 필터에 오류를 넣었습니다. **Claude Code**가 원인을 찾아내고 원래 구현 담당인 **Codex**가 고쳤습니다.

이 실습에서 Antigravity 실행과 단일 도구를 이용한 재작업은 미확인입니다. [수정 전후 화면과 검증 범위](examples/task-list/results.md)

## 더 알아보기

| 궁금한 점 | 가이드 |
|---|---|
| 언제 작업을 나눌까? | [역할과 책임](docs/concepts.md) · [순차·병렬 구성](docs/multi-agent.md) |
| 새 모델이 나오거나 한도에 걸리면? | [모델 선택과 재평가](docs/model-selection.md) · [담당자 인계](docs/fallback.md) |
| 구현과 리뷰를 어떻게 지시할까? | [지시문 템플릿](templates/prompts.md) · [진행과 실패 관리](docs/workflow.md) |
| 어떤 설정을 가져올 수 있을까? | [공통 지침](instructions/common.md) · [팀 스킬](skills/agent-team-guide/SKILL.md) · [제공 기능](docs/inherited-features.md) |

## 라이선스

코드와 운영 설정은 [MIT](LICENSES/MIT.txt), 교육 자료는 [CC BY 4.0](LICENSES/CC-BY-4.0.txt)을 따릅니다. [파일별 범위](LICENSE) · [출처 표기 예시](docs/sharing.md)
