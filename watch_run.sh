#!/bin/bash
while systemctl --user is-active --quiet eprint-run; do sleep 20; done
sleep 5
cd /home/lym/ClaudeProjects/ePrintSummary
TAIL=$(tail -5 logs/autorun.log | tr "\n" " ")
git log -1 --oneline > /tmp/eprint_last_commit.txt 2>/dev/null
/home/lym/.local/bin/openclaw system event --text "Done: ePrint autorun 完成 -> $TAIL" --mode now >/tmp/eprint_notify.log 2>&1