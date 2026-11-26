# 사용량 제한과 모델 인계

기본 코디네이터는 Codex 선택 시 Astra high, Claude Code 선택 시 Opus high입니다(확인일 기준 Opus 5.5). Antigravity 단독은 Hydrogen high로 시작하되 코디네이터 적합성을 실습으로 확인합니다. Antigravity 코디네이터로 Neon을 고를 수 있지만 Hydrogen과 같은 한도를 쓰므로 워커 작업량과 함께 판단합니다.

## 대체 후보를 미리 허용하기

Claude 단독 사용자가 Opus 한도에 도달했을 때 Sonnet 인계를 허용하려면 다음처럼 설치합니다. 기존 구성 변경 시 dry-run으로 선택 전체를 확인하세요.

```bash
python3 manage.py apply --agents claude --allow-fallback --dry-run
python3 manage.py apply --agents claude --allow-fallback
python3 manage.py profile
```

`--allow-fallback`이 없으면 각 역할의 첫 모델만 등록하며 한도 소진 시 대기합니다. 이 옵션은 같은 도구 안에서 Fable → Opus → Sonnet, Opus → Sonnet, Astra → Sol, Neon → Hydrogen 순서를 등록합니다. 기본 Sonnet·Sol·Hydrogen에는 다음 후보가 없습니다. 다른 구독이나 공급자까지 자동 허용하지 않습니다. 구독 한도를 공유하면 대체 모델도 사용할 수 없을 수 있습니다.

선택적으로 Fable을 코디네이터로 쓰려면 `--agents claude --coordinator-model fable --allow-fallback`을 지정합니다. 모델 이름은 이 가이드의 정책 식별자이며 모델 계열을 뜻합니다(예전 이름 `fable-5.2`도 받습니다). 실제 CLI 모델 ID·접근 가능 여부·effort 지원은 실행 전에 확인해야 합니다.

로컬 `~/.agents/state/agent-orchestration-guide/profile.json`은 사용자가 선택한 도구·역할별 후보를 저장합니다. 토큰·계정·프로젝트 기록은 넣지 않습니다.

- 도구 선택은 `apply --agents ...`로만 바꿉니다. 이 명령이 선택한 도구의 지침 연결과 제외한 도구의 정리를 함께 처리합니다. profile.json의 agents를 직접 편집하지 마세요.
- roles 후보는 agents 안의 도구와 그 도구의 지원 정책 모델만 쓸 수 있습니다. agents 밖의 도구를 후보로 넣으면 `profile`과 `route`가 프로필 전체를 거부합니다. 다른 도구를 쓰려면 `apply --agents ...`로 그 도구를 선택하세요.
- 같은 도구 안의 후보를 직접 편집하는 일은 사용자가 결정합니다. 에이전트는 사용자의 명시 지시 없이 profile을 편집하거나 후보·도구를 늘리지 않습니다.
- `apply --agents ...`는 후보를 다시 생성하고, 인자 없는 `apply`는 저장된 선택을 유지합니다.

기본 허용 목록에 없는 Fable·Neon·Astra 상향, 현재 검증기가 지원하지 않는 Terra·Luna·Haiku·Carbon·low·xhigh의 조건, 2026-11-30 제거되는 Argon의 처리는 [실사용 재현 기본 프로필](../skills/agent-team-guide/references/runtime-profile.md)에 정리했습니다.

## 제한을 확인한 뒤 다음 후보 계산

```bash
ai profile
ai route --role coordinator
ai route --role coordinator --blocked-model claude:opus
ai route --role coordinator --blocked-agent claude
```

역할은 coordinator(조율), implementation(일반 구현), design(어려운 구현·설계), review(독립 리뷰), analysis(조사·분석)입니다. Claude 단독에서 일반 구현은 Sonnet, 설계·리뷰·분석은 Opus를 사용합니다. 혼합 구성에서는 Antigravity를 선택했다면 일반 구현에 Hydrogen, Claude Code를 선택했다면 어려운 구현·설계에 Opus를 먼저 등록합니다. `handoff_required`는 대체 후보가 선택됐을 때만 true입니다. 다른 모델의 제한을 함께 전달해도 해당 역할의 첫 후보가 그대로 선택되면 인계가 필요하지 않습니다.

이 명령들은 조회·후보 계산만 합니다. 마지막 명령은 Claude 계정 전체가 제한된 경우이며 Claude만 선택했다면 target 없이 action=wait와 종료 코드 1을 반환합니다. 선택 가능한 후보는 종료 코드 0입니다. 모델별 제한은 `--blocked-model`, 계정 전체 제한·범위를 모르는 제한은 `--blocked-agent`로 전달합니다. 여러 제한은 옵션을 반복해 누적합니다. Antigravity의 Hydrogen·Neon은 같은 Gemini 한도를 쓰므로, 그 한도가 소진됐다면 `ai route --role coordinator --blocked-agent antigravity`처럼 Antigravity 전체를 차단합니다. `--blocked-model antigravity:neon`만 전달하면, Hydrogen이 그 역할의 다음 후보로 등록돼 있을 때 같은 한도의 Hydrogen이 반환됩니다. 다음 호출에도 확인된 제한 전체를 전달해야 하며 route 자체는 제한을 저장하거나 초기화 시각을 감시하지 않습니다.

`--skip-ai` 설치에서는 같은 체크아웃의 `python3 manage.py profile`과 `python3 manage.py route ...`를 사용합니다. 도구·네트워크·인증 오류를 모델별 사용량 제한으로 추정하지 않습니다. CLI 실행 파일의 존재도 계정 접근·잔여 한도의 증거가 아닙니다.

## 실제 전환은 Orca 상태를 확인한 뒤

1. 코디네이터가 공급자의 한도 응답이나 사용자의 확인을 근거로 제한 범위를 판단합니다. 자동 오류 문자열 분류기는 제공하지 않습니다.
2. route로 허용된 다음 후보를 계산합니다. 대안이 없으면 상태를 보존하고 대기합니다. 사용자가 허용하지 않은 공급자·API 과금 경로를 호출하지 않습니다.
3. 전환 이유와 새 후보를 알리고 이전 워커의 종료·파일 편집 소유권을 확인합니다. 타임아웃·침묵만으로 종료를 가정하거나 중복 실행하지 않습니다.
4. 현재 Orca 복구 가이드를 따라 같은 Task를 재배정합니다. 실제 모델 ID·effort·속도와 실행 결과를 확인합니다. 지원하지 않는 플래그를 만들거나 전역 설정을 바꾸지 않습니다.
5. 새 담당이 목표·완료 조건·결정 근거·변경 파일·검증 결과·남은 쟁점·기존 워커 소유권을 읽고 재개합니다. 인계는 Orca 작업 메시지나 해당 프로젝트의 기존 로컬 기록으로 전달하며 이 공유 레포에 수집하지 않습니다.

코디네이터 자신이 제한되어 응답할 수 없다면 사용자 개입이 필요합니다. 새 세션에서 같은 로컬 프로필과 기존 작업 상태를 읽고, 현재 Orca 가이드에 따라 조율 권한과 워커 소유권을 확인한 뒤 재개합니다. 이 도구가 실행 중인 코디네이터 모델이나 Run 소유권을 자동 이전하지는 않습니다. 회로 차단과 사람의 승인 게이트를 우회하지 않습니다.

낮은 후보로 전환한 뒤에는 명확한 구현·검증을 진행할 수 있지만 중요한 설계·보안 판단은 상위 후보 복구 또는 사용자 확인까지 보류합니다. 구현에 참여한 세션은 독립 리뷰 담당으로 다시 쓰지 않습니다.

## 검증 범위

임시 홈·가짜 CLI 테스트로 선택 밖 도구 미호출, 선택 저장·변경·복구, 기본 대기, 허용된 후보 순서, 전체 계정 제한과 후보 소진을 검증합니다. 실제 구독 한도 소진, 실행 중 코디네이터 인계, 새 계정에서의 전체 Orca 실습은 검증하지 않았습니다. 설치·후보 계산 성공과 실제 모델 전환 성공을 구분합니다.
