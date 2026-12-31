#!/usr/bin/env bash
# 발송 전날, 다음 마감 알림 메일을 실제로 보낼 수 있는지(수신자·Gmail 로그인) 미리 확인한다. 메일은 보내지 않는다.
# 문제가 있으면 이슈를 만들고 실패로 끝낸다 — Issues 가 꺼져 있어도 GitHub 의 실행 실패 메일로 알게 된다.
#
#   bash .github/scripts/check-mail-login.sh <precheck_deadlines.py 의 --out-dir>
set -uo pipefail

DIR="$1"
if [ ! -f "$DIR/due.txt" ]; then
  echo "No email is due soon."
  exit 0
fi
DUE="$(cat "$DIR/due.txt")"
REPORT="$DIR/login.md"
python3 scripts/send_upcoming_email.py --check-login --report "$REPORT" && exit 0

[ -f "$REPORT" ] || echo "점검 스크립트가 결과를 남기지 못했습니다. 실행 로그를 확인하세요." > "$REPORT"
bash .github/scripts/notify-issue.sh --label email-login --color D73A4A \
  --desc "마감 알림 메일 발송 전 점검 실패" \
  --title "📧 메일 발송 전 점검 실패 — $DUE 발송분" --body "$REPORT" \
  --key "발송 전 점검 실패 — $DUE"
exit 1
