# chief

`/chief <업무>`(`/intake`, `/route`)로 업무를 접수하면 담당을 정해 Kanban 카드를 만듭니다.
`/chief status`는 현황판을 보여 줍니다.

기본으로 꺼져 있습니다. `hermes plugins enable chief`로 켜고 게이트웨이를 다시 시작하세요.

## 필요한 스크립트

이 저장소에는 없습니다. `~/.hermes/scripts/`에 실행 권한과 함께 있어야 합니다.

| 파일 | 호출 방식 | 출력 |
|---|---|---|
| `hermes_chief_intake.py` | `<제목> --body <본문> --record-required --dry-run` | JSON: `assignee`, `body`, `priority`, `route_evidence` |
| `hermes_orchestra_status.py` | `[--title <제목>] --from-kanban` | 현황판 텍스트 |

## 설정 (`config.yaml`)

```yaml
plugins:
  entries:
    chief:
      settings:
        scripts_dir: ~/.hermes/scripts   # 기본값
        triage_assignee: default         # 담당을 못 정한 카드의 담당 프로필
        auto_intake:                     # "담당 붙여서 진행해" 같은 일반 문장도 접수
          enabled: true
          platforms: [telegram]
        status_board:                    # 최종 답변 아래에 현황판 붙이기
          enabled: true
          platforms: [telegram]
          only_when_active: true
          title: 현재 진행상황
          max_chars: 1600
          timeout_seconds: 2
```

v0.15.2 포크의 `chief_auto_intake`는 `auto_intake`로, `display.orchestra_status`는
`status_board`로 옮겨 적으세요. 예전 키는 읽지 않습니다.
