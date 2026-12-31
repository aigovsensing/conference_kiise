#!/usr/bin/env bash
# 주간 스캔(scripts/scan_korea.py --propose)이 만든 후보 항목을 PR 로 제안하고 스캔 상태를 저장한다.
#   bash .github/scripts/propose-korea.sh <PR 본문 파일>
# 순서가 중요하다: 후보 브랜치 푸시 → 스캔 상태 저장 → PR(막히면 이슈). 브랜치를 먼저 올려야
# 상태만 저장되고 후보가 사라지는 일이 없다(상태에 적힌 신호는 다시 제안되지 않는다).
set -euo pipefail

PR_BODY="$1"
HERE="$(cd "$(dirname "$0")" && pwd)"
BASE="${GITHUB_REF_NAME:?}"
TODAY="$(date -u +%Y-%m-%d)"
DATA=(data/korea_conferences.json docs/assets/korea.js)
BRANCH=""

if git diff --quiet -- "${DATA[@]}"; then
  echo "No new candidate conferences."
else
  BRANCH="korea-auto/$(date -u +%Y%m%d%H%M%S)"
  git config user.name "github-actions[bot]"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
  START="$(git rev-parse HEAD)"
  git add -- "${DATA[@]}"
  git commit -q -m "data: add auto-detected Korea/Japan-hosted conference(s)"
  git push -q origin "HEAD:refs/heads/$BRANCH"
  git reset -q --soft "$START"            # 후보는 브랜치에만 두고, 기본 브랜치에는 상태 파일만 올린다
  git restore --staged --worktree -- "${DATA[@]}"
fi

PUSH_BRANCH="$BASE" bash "$HERE/commit-push.sh" "chore: update Korea/Japan-hosting scan state" data/korea_scan_state.json
[ -n "$BRANCH" ] || exit 0

TITLE="🌏 한국·일본 개최 학회 자동 감지 ($TODAY)"
gh label create korea-auto --color 1D76DB \
  --description "자동 감지된 한국·일본 개최 학회 (검토 후 머지)" --force || true
if gh pr create --base "$BASE" --head "$BRANCH" --label korea-auto --title "$TITLE" --body-file "$PR_BODY"; then
  echo "Opened PR from $BRANCH."
  exit 0
fi

echo "::warning::PR 자동 생성이 막혀 이슈로 알립니다."
COMPARE="${GITHUB_SERVER_URL:-https://github.com}/$GITHUB_REPOSITORY/compare/$BASE...$BRANCH?expand=1"
ISSUE="$(mktemp)"
{
  echo "주간 자동 스캔이 **한국·일본 개최 후보**를 감지했습니다."
  echo
  echo "GitHub Actions 가 PR 을 만들지 못해 대신 이 이슈로 알립니다."
  echo "**➡️ [여기를 눌러 PR 열기]($COMPARE)** → 초록색 **Create pull request** →"
  echo "내용 확인 후 **Merge** 하면 라이브 대시보드에 반영됩니다."
  echo "(후보 브랜치 \`$BRANCH\` 는 이미 푸시되어 있습니다.)"
  echo
  cat "$PR_BODY"
  echo
  echo "---"
  echo "완전 자동 PR 로 바꾸려면 Settings → Actions → General → Workflow permissions 에서"
  echo "**Allow GitHub Actions to create and approve pull requests** 를 켜세요."
} > "$ISSUE"
# 이슈로도 알리지 못하면 실패로 끝내 GitHub 의 실패 메일로 알린다.
bash "$HERE/notify-issue.sh" --label korea-auto --color 1D76DB \
  --desc "자동 감지된 한국·일본 개최 학회 (검토 후 머지)" \
  --title "$TITLE — 검토 필요" --body "$ISSUE" --must-deliver
