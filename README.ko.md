<p align="center">
  <img src="./assets/banner.png" alt="Antigravity Codex Subagent 프로젝트 배너" width="960">
</p>

<h1 align="center">Antigravity Codex Subagent</h1>

<p align="center"><strong>Antigravity에서 로컬 OpenAI Codex CLI를 실행합니다.</strong> Antigravity가 작업을 정의하고 결과를 검증합니다.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Antigravity-Plugin-7357D8?style=flat-square" alt="Antigravity 플러그인">
  <img src="https://img.shields.io/badge/Codex-CLI-242B3D?style=flat-square" alt="Codex CLI">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Zero%20Dependencies-0F766E?style=flat-square" alt="추가 의존성 없음">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-238636?style=flat-square" alt="MIT 라이선스"></a>
</p>

<p align="center">
  <a href="./README.md">English</a> · <a href="./README.zh-CN.md">简体中文</a> · <a href="./README.ja.md">日本語</a> · <strong>한국어</strong>
</p>

<p align="center">
  <a href="#빠른-설치">빠른 설치</a> · <a href="#아키텍처와-워크플로">워크플로</a> · <a href="#모델-등급-라우팅">모델 라우팅</a> · <a href="#모델-등급과-자동-정리-설정">모델 등급 설정</a>
</p>

## 역할 분담과 병렬 실행

Antigravity는 사용자의 의도를 파악하고 요청을 명확한 작업 단위로 나눈 뒤, 실행 결과와 Git diff를 완료 기준에 맞춰 검증합니다. 코드 작성, 자료 조사, 이미지 생성, 브라우저 자동화는 하나 이상의 로컬 OpenAI Codex CLI 프로세스에 맡깁니다. 독립적인 작업은 병렬로 실행할 수 있으며, 래퍼는 실행 로그를 임시 파일에 저장하고 관리 대상 세션을 자동으로 정리합니다.

Antigravity는 포괄적인 요청을 작업 디렉터리, 변경 범위, 완료 기준이 명확한 실행 명세로 구체화합니다. Codex가 바로 작업에 착수할 수 있어 범위나 예상 결과를 반복해서 확인하거나 불필요한 단서를 덧붙이는 일이 줄어듭니다.

## 아키텍처와 워크플로

![Antigravity의 요청 분석부터 Codex 실행과 Git 검증까지 이어지는 흐름](./assets/workflow.png)

```mermaid
flowchart LR
    Request["사용자 요청"] --> Plan["Antigravity<br/>의도 파악 · 명세 작성"]
    Plan --> Dispatch["run_codex.py<br/>모델 선택 · 로그를 줄여 실행"]
    Dispatch --> Execute["Codex CLI<br/>작업 실행 · 병렬 리뷰"]
    Execute --> Evidence["실행 결과 · Git diff"]
    Evidence --> Verify["Antigravity<br/>명세와 대조해 검증"]
    Verify -. 보완이 필요하면 세션 재개 .-> Dispatch
    Dispatch -.-> Sessions["핫 세션 풀<br/>재사용 · 자동 정리"]

    classDef agent fill:#F0EBFF,stroke:#7954C5,color:#331E60
    classDef runner fill:#E6F0FF,stroke:#4275BD,color:#1A3E6E
    classDef result fill:#E4F6EF,stroke:#36876F,color:#164F3D
    class Plan,Verify agent
    class Dispatch,Execute runner
    class Evidence,Sessions result
```

## Quiet Wrapper와 CLI 직접 실행 비교

| 기능 | `codex exec` 직접 실행 | Quiet Wrapper |
| --- | --- | --- |
| 실행 출력 | 실행 로그와 최종 응답을 그대로 출력 | 로그를 임시 파일에 저장하고 간단한 실행 요약과 최종 응답을 반환합니다. |
| Git 검증 | 작업 트리의 변경 사항을 별도로 확인 | 쓰기 작업에는 스테이징된 변경과 스테이징되지 않은 변경의 `git diff --stat` 출력 및 새 미추적 파일 목록이 포함됩니다. |
| 병렬 실행 | 각 실행을 개별적으로 시작하고 결과를 직접 취합 | Antigravity가 독립 작업을 병렬로 실행하고 각 작업의 요약을 수집할 수 있습니다. |

실행에 실패하면 원본 로그를 보존하고 원인 파악에 필요한 마지막 40줄을 반환합니다.

## 멀티 에이전트 오케스트레이션

- **단일 실행**은 범위가 명확한 수정이나 조사에 적합합니다.
- **병렬 실행**은 서로 다른 관점의 독립 리뷰에 적합합니다. 읽기 전용 검토에는 `--sandbox read-only`를 쓰고, 같은 저장소를 동시에 수정할 때는 `--worktree`로 작업 공간을 분리합니다.
- **단계별 실행**은 복잡한 변경에 적합합니다. 먼저 구현한 뒤 테스트와 독립 리뷰를 병렬로 진행하고, 보완이 필요하면 기존 개발 세션을 재개합니다.

## 모델 등급 라우팅

| 등급 | 모델 | 추론 강도 | AA 지능 (v5.1) | 예상 비용 | 평균 소요 시간 | 적합한 작업 |
| --- | --- | --- | ---: | ---: | ---: | --- |
| `astra-max` | `gpt-6.3-astra` | `max` | 61 | ~$8.06 | 15.7m | 최고 난도 작업 (**사용자 확인 필요**: `--confirm-astra-max`) |
| `astra-high` | `gpt-6.3-astra` | `high` | 58 | ~$2.39 | 4.9m | 복잡한 개발, 고난도 추론, 심층 분석 |
| `astra-medium` | `gpt-6.3-astra` | `medium` | 54 | ~$1.20 | 2.8m | 빠른 고성능 코딩 및 설계 |
| `sol-high` | `gpt-6.2-sol` | `high` | 51 | ~$0.65 | 5.8m | 균형 잡힌 **기본 등급** |
| `sol-low` | `gpt-6.2-sol` | `low` | 36 | ~$0.22 | 2.1m | 단순 작업, 일괄 처리, 반복 작업 |
| `terra-low` | `gpt-6.1-terra` | `low` | 25 | ~$0.08 | 1.6m | 최소한의 추출, 변환 또는 점검 |

`astra-max`를 제외한 5개 등급은 수동 확인 없이 자동으로 라우팅됩니다. `astra-max`는 비용과 소요 시간이 크므로(~$8.06 / 15.7m) `run_codex.py`가 기본적으로 실행을 차단하며, 사용자 확인 후 `--confirm-astra-max`(호환 플래그 `--confirm-astra` 지원)를 전달해야 실행됩니다. 선택 및 기존 별칭(`astra-xhigh`, `astra-ultra`, `sol-max`, `sol-xhigh`, `sol-medium`, `terra-max`)도 계속 지원합니다.

## 모델 등급과 자동 정리 설정

[`skills/codex-orchestration/scripts/run_codex.py`](./skills/codex-orchestration/scripts/run_codex.py)의 `TIERS` 딕셔너리를 수정하세요. 키는 `--tier`에 전달하는 값이고, 각 튜플은 모델 ID와 추론 강도를 지정합니다. 두 값은 각각 사용 중인 Codex CLI가 지원하는 값으로 바꿀 수 있습니다. 모델 ID의 예로는 `o3`, `gpt-5.4-codex`, `gpt-6.2-sol`이 있습니다.

```python
TIERS = {
    "astra-max": ("gpt-6.3-astra", "max"),
    "astra-high": ("gpt-6.3-astra", "high"),
    "astra-medium": ("gpt-6.3-astra", "medium"),
    "sol-high": ("gpt-6.2-sol", "high"),
    "sol-low": ("gpt-6.2-sol", "low"),
    "terra-low": ("gpt-6.1-terra", "low"),
}
```

[`rules/AGENTS.md`](./rules/AGENTS.md)의 라우팅 표도 수정해 Antigravity가 각 등급을 선택하는 조건을 지정하세요. 명령 예시는 [`skills/codex-orchestration/SKILL.md`](./skills/codex-orchestration/SKILL.md)에서 확인할 수 있습니다.

핫 세션 풀의 기본값은 [`skills/codex-orchestration/scripts/cleanup_codex_run.py`](./skills/codex-orchestration/scripts/cleanup_codex_run.py)에서 조정할 수 있습니다.

```python
DEFAULT_HOT_TTL_MIN = 45
DEFAULT_MAX_CONTEXT_TOKENS = 120_000
DEFAULT_MAX_TURNS = 5
```

## 핫 세션 풀과 자동 정리

같은 Antigravity 대화에서 같은 저장소, 프로젝트 또는 서버를 대상으로 개발, 디버깅, 실험, 코드 조사를 반복할 때는 첫 실행에 `--keep-session --label <target>`을 지정하세요. 후속 작업에서는 `--resume <UUID> --keep-session`으로 컨텍스트를 이어가고 사용 가능한 프롬프트 캐시를 재사용합니다. 독립 코드 리뷰, 병렬 조사, 일회성 이미지 생성, 간단한 검색에는 임시 세션을 사용합니다.

저장소에서 작업을 시작하기 전에 `cleanup_codex_run.py --suggest --cwd <dir>`을 실행하면 재사용할 수 있는 세션을 확인할 수 있습니다. 지정한 작업 디렉터리와 일치하는 세션부터 표시됩니다.

Codex 실행이 끝날 때와 재사용 후보를 표시하기 전에 자동 정리(GC)가 실행됩니다. **유휴 시간이 45분을 넘거나**, **입력 컨텍스트가 120K 토큰을 초과하거나**, **5번째 턴을 완료하거나**, 상위 Antigravity 대화의 디렉터리가 삭제되면 관리 세션을 영구적으로 삭제합니다. 풀에는 **최대 20개**를 유지하며, 상한을 넘으면 마지막 사용 시각이 오래된 세션부터 삭제합니다. 상위 대화 ID는 `ANTIGRAVITY_CONVERSATION_ID`에서 읽거나 `--conv-id <ID>`로 지정합니다.

## Codex Live 사이드카 패널

Codex Live([`sidecars/codex_monitor/`](./sidecars/codex_monitor/))는 v2.4.0에서 추가된 Antigravity Aux Pane의 읽기 전용 웹 UI입니다. 실행 중인 `run_codex.py` 프로세스를 자동으로 찾고, 해당 `/tmp/codex-raw-<pid>-*.log` 로그를 1.5초마다 갱신해 실시간으로 표시합니다. Follow 자동 스크롤, 키워드 필터, Copy 버튼, 핫 세션 풀(Hot Pool)의 45분 카운트다운을 제공합니다. 패널 로그가 모델 컨텍스트에 들어가지 않으므로 사용자는 모델 토큰을 추가로 소모하지 않고 실행 상황을 확인할 수 있습니다.

## 빠른 설치

**30초면 설치할 수 있습니다.** Antigravity, Git, Python 3.9 이상, 인증을 마친 Codex CLI를 준비하세요.

```bash
git clone https://github.com/luojin666/antigravity-codex-subagent.git ~/.gemini/config/plugins/codex-subagent
```

특정 CLI를 사용하려면 `CODEX_BIN`에 실행 파일 경로나 명령 이름을 지정하세요. 설정하지 않으면 macOS에서 ChatGPT Desktop과 Codex Desktop에 내장된 CLI를 차례로 확인한 뒤, `PATH`에서 독립 실행형 `codex`를 찾습니다.

Antigravity에 자연어로 작업을 요청할 수 있습니다.

- “목록에서 페이지를 넘길 때 요청이 중복되는 문제를 Codex로 고쳐 줘. 관련 테스트를 돌리고 Git diff 요약도 보여 줘.”
- “읽기 전용 Codex 리뷰 두 개를 병렬로 실행해 줘. 하나는 입력 경계 조건을, 다른 하나는 테스트 커버리지를 확인해 줘.”
- “이 저장소의 핫 세션을 재개해서 리뷰 지적 사항을 고치고, 관련 테스트를 다시 실행해 줘.”

## 저장소 구조

```text
antigravity-codex-subagent/
├── .gitignore
├── LICENSE
├── README.md
├── README.zh-CN.md
├── README.ja.md
├── README.ko.md
├── plugin.json
├── assets/
│   ├── banner.png
│   ├── logo.svg
│   └── workflow.png
├── rules/
│   └── AGENTS.md
├── sidecars/
│   └── codex_monitor/
└── skills/
    └── codex-orchestration/
        ├── SKILL.md
        └── scripts/
            ├── cleanup_codex_run.py
            └── run_codex.py
```

## 자주 묻는 질문

### Quiet Wrapper를 쓰면 무엇이 달라지나요?

Antigravity는 실행 요약, 최종 응답, Git 변경 내역을 받습니다. 전체 실행 로그는 임시 파일에 저장되며, 성공하면 기본적으로 삭제됩니다. 성공한 작업의 로그도 남기려면 `--keep-log`를 지정하세요.

### Codex가 바로 실행할 수 있는 작업 요청은 어떻게 작성하나요?

Codex에 작업을 맡기기 전에 작업 디렉터리, 변경 범위, 완료 기준을 명시하세요. 실행을 마치면 Codex는 산출물과 검증 결과를 보고하고, 진행을 막은 문제가 있었다면 그 내용도 함께 전달합니다. [오케스트레이션 가이드](./skills/codex-orchestration/SKILL.md)

### Codex Desktop에서 직접 시작한 세션도 자동으로 삭제되나요?

자동 정리는 플러그인 레지스트리 `.state/managed_sessions.json`에 등록된 세션 UUID만 처리합니다.
