<p align="center">
  <img src="./assets/banner.png" alt="Antigravity Codex Subagent 프로젝트 배너" width="960">
</p>

<h1 align="center">Antigravity Codex Subagent</h1>

<p align="center"><strong>OpenAI Codex CLI를 Antigravity의 서브에이전트로 사용하세요.</strong> Antigravity가 작업을 설계하고, Codex가 로그 출력을 줄여 실행하며, Git diff로 변경 사항을 확인합니다.</p>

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
  <a href="#빠른-설치">빠른 설치</a> · <a href="#아키텍처와-워크플로">워크플로</a> · <a href="#모델-라우팅과-astra-승인">모델 라우팅</a>
</p>

## Antigravity / Gemini 사용 한도 절약

코드 작성, 저장소 검색, 테스트, 독립 리뷰는 로컬 Codex CLI에 맡깁니다. Antigravity의 사용 한도는 요청의 의도를 파악하고, 설계를 결정하고, 결과를 검증하는 데 쓸 수 있습니다.

**Anti-Hedging**은 작업을 넘기기 전에 모호한 요구사항을 구체화하는 방식입니다. Antigravity가 작업 디렉터리, 변경 범위, 완료 기준을 정하면 Codex가 실행합니다. 마지막으로 Antigravity가 실행 결과와 Git 변경 요약을 명세와 대조합니다.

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
    Dispatch -.-> Sessions["세션 레지스트리<br/>유지 · 보관 · 자동 정리"]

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
| 상위 에이전트 컨텍스트 | 실행 로그와 최종 응답을 그대로 출력 | 로그는 임시 파일에 쓰고 실행 요약과 최종 응답을 반환합니다. 프로젝트 측정에서 **컨텍스트 노이즈가 95% 이상 줄었습니다**. |
| Git 검증 | 작업 트리의 변경 사항을 별도로 확인 | 쓰기 작업에는 스테이징된 변경과 스테이징되지 않은 변경의 `git diff --stat` 출력 및 새 미추적 파일 목록이 포함됩니다. |
| 병렬 실행 | 실행을 개별로 시작하고 결과를 직접 취합 | 독립 작업을 병렬로 실행할 수 있습니다. 프로젝트 측정에서 **4개 작업을 동시에 실행했을 때 3.3배 빨랐습니다**. |

실행에 실패하면 원본 로그를 보존하고 원인 파악에 필요한 마지막 40줄을 반환합니다.

## 멀티 에이전트 오케스트레이션

- **단일 실행**은 범위가 명확한 수정이나 조사에 적합합니다.
- **병렬 실행**은 서로 다른 관점의 독립 리뷰에 적합합니다. 읽기 전용 검토에는 `--sandbox read-only`를 쓰고, 같은 저장소를 동시에 수정할 때는 `--worktree`로 작업 공간을 분리합니다.
- **단계별 실행**은 복잡한 변경에 적합합니다. 먼저 구현한 뒤 테스트와 독립 리뷰를 병렬로 진행하고, 보완이 필요하면 기존 개발 세션을 재개합니다.

## 모델 라우팅과 Astra 승인

| 등급 | `--tier` | 모델 및 추론 강도 | 적합한 작업 |
| --- | --- | --- | --- |
| 상 (기본값) | `sol-max` | `gpt-6.2-sol` · `max` | 여러 파일에 걸친 기능 개발, 복잡한 리팩터링, 심층 리뷰 |
| 중 | `sol-high` | `gpt-6.2-sol` · `high` | 범위가 명확한 모듈 수정, 테스트, 검증 |
| 하 | `terra-max` | `gpt-6.1-terra` · `max` | 소규모 수정, 자료 조사, 이미지 작업, 간단한 브라우저 조작 |
| 승인 필요 | `astra-*` | `gpt-6.2-astra` · `max` / `ultra` | `astra-max`와 `astra-ultra` 모두 `--confirm-astra` 필요 |

현재 턴에서 사용자의 명시적 승인을 받은 뒤 `--confirm-astra`를 전달합니다. 래퍼는 Codex를 시작하기 전에 이 플래그를 확인하며, 빠져 있으면 종료 코드 `2`를 반환합니다.

## 핫·웜·콜드 세션 관리와 자동 정리

| 단계 | 사용 시점 | 세션 관리 방식 |
| --- | --- | --- |
| **핫** | 개발 중이거나 리뷰 후 보완 중 | 작업당 개발 세션 하나를 `--keep-session`으로 유지합니다. 보완할 때는 `--resume <UUID> --keep-session`으로 컨텍스트를 이어가고 프롬프트 캐시를 재사용합니다. |
| **웜** | 검증을 마쳤고 조만간 후속 작업이 있을 때 | `cleanup_codex_run.py --archive-session <UUID>`로 보관합니다. 이후 `--resume <UUID>`로 실행하면 자동으로 보관 상태가 해제됩니다. |
| **콜드** | 몇 주 또는 몇 달 뒤에 작업을 재개할 때 | 인수인계 내용을 프로젝트 문서에 남겨 두고, 다음에는 이 내용과 최신 코드를 읽는 새 세션을 시작합니다. |

일회성 검색과 리뷰는 기본적으로 임시 세션을 사용합니다. 유지하거나 보관한 세션은 플러그인 전용 레지스트리인 `.state/managed_sessions.json`에서 관리합니다. Codex 실행이 끝날 때마다 자동 정리(Auto-GC)가 실행되어 **관리 세션을 합계 5개까지** 유지하고, **14일 동안 사용하지 않은 세션**을 삭제합니다. 정리 대상은 레지스트리에 등록된 UUID로 한정됩니다.

## 빠른 설치

**30초면 설치할 수 있습니다.** Antigravity, Git, Python 3.9 이상, 인증을 마친 Codex CLI를 준비하세요.

```bash
git clone https://github.com/luojin666/antigravity-codex-subagent.git ~/.gemini/config/plugins/codex-subagent
```

특정 CLI를 사용하려면 `CODEX_BIN`에 실행 파일 경로나 명령 이름을 지정하세요. 설정하지 않으면 macOS에서 ChatGPT Desktop과 Codex Desktop에 내장된 CLI를 차례로 확인한 뒤, `PATH`에서 독립 실행형 `codex`를 찾습니다.

Antigravity에 자연어로 작업을 요청할 수 있습니다.

- “목록에서 페이지를 넘길 때 요청이 중복되는 문제를 Codex로 고쳐 줘. 관련 테스트를 돌리고 Git diff 요약도 보여 줘.”
- “읽기 전용 Codex 리뷰 두 개를 병렬로 실행해 줘. 하나는 입력 경계 조건을, 다른 하나는 테스트 커버리지를 확인해 줘.”
- “이전 개발 세션을 재개해서 리뷰 지적 사항을 고치고, 검증을 통과하면 세션을 보관해 줘.”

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

### Anti-Hedging은 무슨 뜻인가요?

Codex에 작업을 맡기기 전에 작업 디렉터리, 변경 범위, 완료 기준을 정하는 방식입니다. 실행을 마치면 산출물, 검증 결과, 진행을 막은 문제가 있을 경우 그 이유를 보고합니다. [오케스트레이션 가이드](./skills/codex-orchestration/SKILL.md)

### Codex Desktop에서 직접 시작한 세션도 자동으로 삭제되나요?

자동 정리는 플러그인 레지스트리에 등록된 세션 UUID만 처리합니다. 일회성 리뷰는 기본적으로 임시 세션을 사용하고, 이어서 작업할 개발 세션은 `--keep-session`으로 유지할 수 있습니다.

### Astra 실행이 종료 코드 2로 끝나는 이유는 무엇인가요?

`astra-max`와 `astra-ultra`는 모두 사용자의 명시적 승인이 필요합니다. 현재 턴에서 승인을 받은 뒤 `--confirm-astra`를 지정해 실행하세요.
