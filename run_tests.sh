#!/usr/bin/env bash
# All offline tests at the same time (fake Gemini: no key, no quota, no recordings touched).  ~15 s.
#   ./run_tests.sh [path to python]
cd "$(dirname "$0")"; PY="${1:-.venv/bin/python}"; D="$(mktemp -d)"; fail=0
run(){ local n="$1"; shift; ( env "$@" >"$D/$n" 2>&1; echo $? >"$D/$n.code" ) & }
run "baseline, flags off"   -u CHATBOT_LOCATION -u CHATBOT_CUSTOM "$PY" -W ignore -m interview.test_baseline
run "baseline, flags on"    CHATBOT_LOCATION=1 CHATBOT_CUSTOM=1 "$PY" -W ignore -m interview.test_baseline
run "location"              "$PY" -W ignore -m interview.test_location
run "custom mode"           "$PY" -W ignore -m interview.test_custom
run "questions from a file" "$PY" -W ignore -m interview.test_questions_file
run "voice switch"          "$PY" -W ignore -m interview.test_voice
run "places"                "$PY" -W ignore -m interview.test_places
run "location in the ZIP"   "$PY" -W ignore -m interview.test_location_zip
run "custom live, rules"    "$PY" -W ignore -m unittest interview.test_custom_live.Manager interview.test_custom_live.Prepare
run "custom live, talk"     "$PY" -W ignore -m unittest interview.test_custom_live.Live
run "fixed questions, rules" "$PY" -W ignore -m unittest interview.test_fixed.File interview.test_fixed.Rules
run "fixed questions, talk" "$PY" -W ignore -m unittest interview.test_fixed.Talk
run "safe saving"           "$PY" -W ignore -m interview.test_saving
run "location required"     "$PY" -W ignore -m interview.test_location_required
run "admin, login"          "$PY" -W ignore -m unittest interview.test_admin.Login
run "admin, questions"      "$PY" -W ignore -m unittest interview.test_admin.Sets
run "admin, interviews"     "$PY" -W ignore -m unittest interview.test_admin.Interviews
run "backup model (old)"    "$PY" -W ignore -m interview.hedge_test
wait
for f in "$D"/*.code; do n="$(basename "$f" .code)"; c="$(cat "$f")"
  if [ "$c" = 0 ]; then echo "PASS  $n  ($(grep -Eo '^Ran [0-9]+ tests|[0-9]+/[0-9]+ passed' "$D/$n" | tail -1))"
  else echo "FAIL  $n"; grep -E "^(FAIL|ERROR):|Error" "$D/$n" | head -20; echo "  full output: $D/$n"; fail=1; fi; done
exit $fail
