#!/usr/bin/env bash
# Tunnel watchdog for the Bengali voice chatbot (~/Navneet/chatbot_store). Runs as chatbot-store-tunnel-watchdog.
# Adapted from the Ucharan Combined watchdog. Every 90 s it probes the local page (:7870) and the PUBLIC
# trycloudflare address (this also keeps the tunnel from sitting idle). A quick tunnel can lose its Cloudflare
# registration while cloudflared keeps running; after 2 failed public probes it restarts chatbot-store-tunnel,
# which gives a NEW address (quick tunnels always rotate). The current address is always in logs/tunnel-status.txt.
# Touches only chatbot-store-web and chatbot-store-tunnel; heals at most 12 times a day, 5 min apart.
set -uo pipefail

PREFIX="chatbot-store-"
LOGDIR="/home/llm/Navneet/chatbot_store/field_tools/logs"; mkdir -p "$LOGDIR"
LOG="$LOGDIR/watchdog.log"
STATUS="$LOGDIR/tunnel-status.txt"
TUNNEL_LOG="$LOGDIR/tunnel.log"
TUNNEL_UNIT="${PREFIX}tunnel.service"
WEB_UNIT="${PREFIX}web.service"
WEB_PORT=7870
LOCAL_WEB="http://127.0.0.1:$WEB_PORT/"
SC="${UCHARAN_SYSTEMCTL:-systemctl --user}"
case "$TUNNEL_UNIT$WEB_UNIT" in *bdcs-*|*ucharan-*) exit 78 ;; esac   # can never be another installation's service

CHECK_INTERVAL=90       # seconds between probes
FAIL_THRESHOLD=2        # consecutive public failures before healing (~3 min)
MIN_RESTART_GAP=300     # never heal more than once per 5 min
MAX_RESTARTS_PER_DAY=12 # safety cap per UTC day (the counter resets at midnight)
LOCALFAIL_THRESHOLD=2   # consecutive local failures before the website is restarted

ts(){ date -u +%FT%TZ; }
log(){ echo "$(ts) $*" >> "$LOG"; }
# the address of the CURRENT tunnel run: the first one printed after the last "tunnel start" marker (cloudflared's
# own service address api.trycloudflare.com, which appears in its error lines, is not it)
cur_url(){ awk '/^---- tunnel start /{u=""} { if (u == "" && match($0, /https:\/\/[a-z0-9-]+\.trycloudflare\.com/)) { c = substr($0, RSTART, RLENGTH); if (c != "https://api.trycloudflare.com") u = c } } END { print u }' "$TUNNEL_LOG" 2>/dev/null; }
probe(){ local c; c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$1" 2>/dev/null); echo "${c:-000}"; }
# 14 Dec: is THIS machine on the internet at all?  On 14 Dec its connection to Cloudflare dropped for ~40 min and the
# watchdog replaced the address 4 times (even "post-heal url=" empty): restarting while offline only throws away an
# address that would have come back.  While offline: wait, do not heal.
online(){ local c; for u in https://www.cloudflare.com/cdn-cgi/trace https://www.google.com/generate_204 https://1.1.1.1/; do
            c=$(probe "$u"); case "$c" in 2*|3*) return 0 ;; esac; done; return 1; }
URL_HISTORY="$LOGDIR/url-history.txt"   # every address the chatbot has had, with the time it started (UTC)

record_url(){   # add the address to url-history.txt if it is not the last one recorded there
  local u="$1"
  [ -n "$u" ] || return 0
  tail -n 1 "$URL_HISTORY" 2>/dev/null | grep -qF "$u" && return 0
  echo "$(ts) $u" >> "$URL_HISTORY"
}

write_status(){
  local url="$1" state="$2"
  {
    echo "installation:       Bengali voice chatbot ($TUNNEL_UNIT -> 127.0.0.1:$WEB_PORT)"
    echo "current_url:        ${url:-<none>}"
    echo "state:              $state"
    echo "checked_utc:        $(ts)"
    echo "heals_today:        $restarts (cap $MAX_RESTARTS_PER_DAY/day)"
  } > "$STATUS.new" && mv "$STATUS.new" "$STATUS"
}

restarts=0
restarts_day=$(date -u +%F)
last_restart=0
consec_fail=0
local_fail=0

log "watchdog START (pid $$); url=$(cur_url)"
write_status "$(cur_url)" "starting"

while :; do
  now=$(date +%s)
  today=$(date -u +%F)
  if [ "$today" != "$restarts_day" ]; then restarts=0; restarts_day=$today; fi

  # 1) the website on this machine. Restart it only when it is supposed to be running and does not answer;
  #    a website that was stopped on purpose (state "inactive") is left alone.
  lc=$(probe "$LOCAL_WEB")
  if [ "$lc" = "200" ]; then
    local_fail=0
  else
    web_state="$($SC is-active "$WEB_UNIT" 2>/dev/null)"
    if [ "$web_state" = "inactive" ]; then
      local_fail=0
      write_status "$(cur_url)" "website stopped on purpose - nothing to serve"
      sleep "$CHECK_INTERVAL"; continue
    fi
    local_fail=$((local_fail+1))
    log "local :$WEB_PORT HTTP $lc, $WEB_UNIT is $web_state (fail $local_fail/$LOCALFAIL_THRESHOLD)"
    if [ "$local_fail" -ge "$LOCALFAIL_THRESHOLD" ]; then
      log "restarting $WEB_UNIT (website not answering)"
      $SC restart "$WEB_UNIT" && log "web restart issued" || log "web restart FAILED"
      local_fail=0
      sleep 5
    fi
  fi

  # 2) the public address
  url=$(cur_url)
  code=000
  [ -n "$url" ] && code=$(probe "$url/")

  if [ "$code" = "200" ]; then
    consec_fail=0
    record_url "$url"                    # 17 Dec: any address change is recorded, however it happened
    write_status "$url" "healthy (HTTP 200)"
  else
    consec_fail=$((consec_fail+1))
    log "public FAIL #$consec_fail url=$url code=$code"
    write_status "$url" "degraded (HTTP $code, fail $consec_fail/$FAIL_THRESHOLD)"
    if [ "$consec_fail" -ge "$FAIL_THRESHOLD" ] && ! online; then
      log "this machine is OFFLINE (no internet): not healing, waiting for the connection to return"
      write_status "$url" "server offline - waiting (address kept)"
    elif [ "$consec_fail" -ge "$FAIL_THRESHOLD" ]; then
      gap=$((now - last_restart))
      if [ "$restarts" -ge "$MAX_RESTARTS_PER_DAY" ]; then
        log "daily heal cap ($MAX_RESTARTS_PER_DAY) reached - leaving it alone until tomorrow, someone must look"
      elif [ "$gap" -lt "$MIN_RESTART_GAP" ]; then
        log "within the minimum gap between heals (${gap}s < ${MIN_RESTART_GAP}s) - waiting"
      else
        log "HEAL: restarting $TUNNEL_UNIT"
        $SC restart "$TUNNEL_UNIT" && log "tunnel restart issued" || log "tunnel restart FAILED"
        last_restart=$now
        restarts=$((restarts+1))
        consec_fail=0
        # 17 Dec: a new quick tunnel can take 25 s+ (Cloudflare retries); wait for the NEW address, up to 90 s
        newurl=""
        for _ in $(seq 18); do
          sleep 5
          newurl=$(cur_url)
          [ -n "$newurl" ] && [ "$newurl" != "$url" ] && break
        done
        nc=000
        [ -n "$newurl" ] && nc=$(probe "$newurl/")
        log "post-heal url=$newurl code=$nc (heal #$restarts)"
        record_url "$newurl"
        write_status "$newurl" "healed -> NEW url (HTTP $nc)"
      fi
    fi
  fi

  sleep "$CHECK_INTERVAL"
done
