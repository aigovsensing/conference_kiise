#!/usr/bin/env bash
# 자동 생성된 파일만 커밋하고, 그사이 main 이 바뀌었으면 다시 맞춰서(rebase) 푸시한다.
# 모든 데이터 워크플로가 함께 쓴다. 바뀐 내용이 없으면 아무것도 하지 않고 성공으로 끝난다.
#
#   bash .github/scripts/commit-push.sh "커밋 메시지" 경로...
#
# PUSH_BRANCH: 푸시할 브랜치 (기본: GITHUB_REF_NAME) · PUSH_TRIES / PUSH_WAIT: 재시도 횟수 / 간격(초)
set -euo pipefail

MESSAGE="$1"; shift
BRANCH="${PUSH_BRANCH:-${GITHUB_REF_NAME:?}}"
TRIES="${PUSH_TRIES:-6}"
WAIT="${PUSH_WAIT:-5}"

git add -- "$@"
if git diff --cached --quiet; then
  echo "No changes to commit."
  exit 0
fi
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git commit -q -m "$MESSAGE"

for ((i = 1; i <= TRIES; i++)); do
  # --autostash: 커밋 대상이 아닌 변경이 남아 있어도 rebase 가 막히지 않게 한다
  if git pull -q --rebase --autostash origin "$BRANCH"; then
    if git push -q origin "HEAD:$BRANCH"; then
      echo "Pushed to $BRANCH: $MESSAGE"
      exit 0
    fi
  elif [ -d "$(git rev-parse --git-path rebase-merge)" ] || [ -d "$(git rev-parse --git-path rebase-apply)" ]; then
    git rebase --abort
    echo "::error::$BRANCH 의 새 커밋과 충돌해 푸시하지 않았습니다. 워크플로를 다시 실행하면 최신 내용으로 다시 만듭니다."
    exit 1
  fi
  echo "Push attempt $i/$TRIES failed."
  if ((i < TRIES)); then sleep $((i * WAIT)); fi
done
echo "::error::$TRIES 번 시도했지만 $BRANCH 에 푸시하지 못했습니다."
exit 1
