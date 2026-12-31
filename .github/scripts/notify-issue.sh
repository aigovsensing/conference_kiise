#!/usr/bin/env bash
# 사람이 볼 내용을 GitHub 이슈로 알린다. 저장소의 Issues 가 꺼져 있거나 이슈를 만들지 못하면
# 실행 요약(Summary)에 같은 내용을 남기고 경고만 표시한다 — 알림 때문에 데이터 작업이 실패하지 않게 한다.
#
#   bash .github/scripts/notify-issue.sh --label L --color HEX --desc 설명 --title 제목 --body 파일
#        [--reuse-open]     같은 라벨의 열린 이슈가 있으면 새로 만들지 않고 댓글을 단다
#        [--key 문자열]     제목에 이 문자열이 든 이슈가 있으면(닫힘 포함) 만들지 않고, 나머지 열린 이슈는 닫는다
#        [--must-deliver]   이슈로 알리지 못하면 실패로 끝낸다(GitHub 가 실패 메일을 보내므로 놓치지 않는다)
set -uo pipefail

LABEL="" COLOR="" DESC="" TITLE="" BODY="" KEY="" REUSE=0 MUST=0
while [ $# -gt 0 ]; do
  case "$1" in
    --label) LABEL="$2"; shift 2 ;;
    --color) COLOR="$2"; shift 2 ;;
    --desc) DESC="$2"; shift 2 ;;
    --title) TITLE="$2"; shift 2 ;;
    --body) BODY="$2"; shift 2 ;;
    --key) KEY="$2"; shift 2 ;;
    --reuse-open) REUSE=1; shift ;;
    --must-deliver) MUST=1; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
if [ -z "$LABEL" ] || [ -z "$TITLE" ] || [ ! -f "$BODY" ]; then
  echo "--label, --title and an existing --body file are required" >&2
  exit 2
fi

fallback() {
  { echo "## $TITLE"; echo; cat "$BODY"; } >> "${GITHUB_STEP_SUMMARY:-/dev/stdout}"
  if [ "$MUST" = 1 ]; then
    echo "::error::$1 내용은 이 실행의 Summary 에 있습니다."
    exit 1
  fi
  echo "::warning::$1 내용은 이 실행의 Summary 에 있습니다."
  exit 0
}

ENABLED="$(gh api "repos/$GITHUB_REPOSITORY" --jq .has_issues)" || fallback "저장소 정보를 읽지 못해 이슈를 만들지 못했습니다."
[ "$ENABLED" = true ] || fallback "저장소의 Issues 가 꺼져 있어(Settings → General → Features) 이슈를 만들지 못했습니다."

list() {  # list <state> <jq 필터>
  gh issue list --label "$LABEL" --state "$1" --limit 100 --json number,title --jq "$2"
}

gh label create "$LABEL" --color "$COLOR" --description "$DESC" --force || fallback "라벨을 만들지 못했습니다."

if [ -n "$KEY" ]; then
  FOUND="$(list all ".[] | select(.title | contains(\"$KEY\")) | .number")" || fallback "이슈 목록을 읽지 못했습니다."
  if [ -n "$FOUND" ]; then
    echo "Issue #${FOUND%%$'\n'*} already exists for: $KEY"
  else
    gh issue create --title "$TITLE" --label "$LABEL" --body-file "$BODY" || fallback "이슈를 만들지 못했습니다."
  fi
  for N in $(list open ".[] | select(.title | contains(\"$KEY\") | not) | .number"); do
    gh issue close "$N" --comment "다음 회차($KEY) 이슈가 있어 자동으로 닫습니다." || true
  done
  exit 0
fi

if [ "$REUSE" = 1 ]; then
  OPEN="$(list open '.[0].number // empty')" || fallback "이슈 목록을 읽지 못했습니다."
  if [ -n "$OPEN" ]; then
    gh issue comment "$OPEN" --body-file "$BODY" || fallback "이슈에 댓글을 달지 못했습니다."
    echo "Commented on open issue #$OPEN"
    exit 0
  fi
fi
gh issue create --title "$TITLE" --label "$LABEL" --body-file "$BODY" || fallback "이슈를 만들지 못했습니다."
