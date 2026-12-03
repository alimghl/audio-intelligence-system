#!/usr/bin/env bash
# Check which ports are in use (WSL, Docker, Windows) and whether this project's ports are free.
# Usage: ./scripts/check_ports.sh            -> check the project's ports + list everything in use
#        ./scripts/check_ports.sh 3000 9000  -> also check extra ports

PROJECT="audio-intelligence-system"
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

load_port() {
  local name="$1" default="$2" value="${!1:-}"
  if [[ -z "$value" && -f "$ROOT_DIR/.env" ]]; then
    value=$(sed -n "s/^${name}=//p" "$ROOT_DIR/.env" | tail -n 1)
  fi
  value="${value:-$default}"
  if [[ ! "$value" =~ ^[0-9]+$ ]] || (( value < 1 || value > 65535 )); then
    printf 'Invalid %s: expected a port from 1 to 65535, got "%s"\n' "$name" "$value" >&2
    exit 2
  fi
  printf '%s' "$value"
}

API_PORT="$(load_port API_PORT 8000)"
UI_PORT="$(load_port UI_PORT 8501)"
PG_PORT="$(load_port PG_PORT 5432)"
REDIS_PORT="$(load_port REDIS_PORT 6379)"
declare -A WANT=(["$API_PORT"]="api" ["$UI_PORT"]="frontend" ["$PG_PORT"]="postgres" ["$REDIS_PORT"]="redis")
for p in "$@"; do WANT[$p]="${WANT[$p]:-extra}"; done

declare -A WSL DOCKER WIN   # port -> who uses it

# --- WSL (Linux) listeners -------------------------------------------------
if command -v ss >/dev/null; then
  while read -r addr proc; do
    port="${addr##*:}"
    name=$(sed -nE 's/.*\(\("([^"]+)".*/\1/p' <<<"$proc")
    WSL[$port]="${name:-unknown process}"
  done < <(ss -Hltnp 2>/dev/null | awk '{print $4, $6}')
else  # fallback: read the kernel's TCP table (state 0A = LISTEN), no process names
  while read -r hexport; do
    WSL[$((16#$hexport))]="listening"
  done < <(awk 'NR>1 && $4=="0A"{split($2,a,":"); print a[2]}' /proc/net/tcp /proc/net/tcp6 2>/dev/null)
fi

# --- Docker published ports ------------------------------------------------
if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
  while IFS=$'\t' read -r cname ports; do
    for port in $(grep -oE ':[0-9]+->' <<<"$ports" | tr -d ':->' | sort -u); do
      DOCKER[$port]="$cname"
    done
  done < <(docker ps --format '{{.Names}}\t{{.Ports}}')
else
  echo "(Docker not running: skipping container check)"
fi

# --- Windows host listeners (WSL can run Windows .exe files) ---------------
if command -v netstat.exe >/dev/null; then
  declare -A PIDNAME
  while IFS=, read -r name pid _; do
    PIDNAME[${pid//\"/}]="${name//\"/}"
  done < <(tasklist.exe /FO CSV /NH 2>/dev/null | tr -d '\r')
  while read -r addr pid; do
    port="${addr##*:}"
    WIN[$port]="${PIDNAME[$pid]:-pid $pid}"
  done < <(netstat.exe -ano -p TCP 2>/dev/null | tr -d '\r' | awk '$4=="LISTENING"{print $2, $5}')
else
  echo "(Windows tools not found: skipping Windows check)"
fi

used() { [[ -n "${WSL[$1]}${DOCKER[$1]}${WIN[$1]}" ]]; }
ours() { [[ "${DOCKER[$1]}" == "$PROJECT"* ]]; }
next_free() { local p=$(($1 + 1)); while used "$p"; do p=$((p + 1)); done; echo "$p"; }

# --- 1. Project ports -------------------------------------------------------
printf "\n== Project ports ==\n"
printf "%-7s %-10s %-8s %s\n" PORT SERVICE STATUS "USED BY"
conflicts=0
for port in $(printf "%s\n" "${!WANT[@]}" | sort -n); do
  who=$(printf "%s " ${WSL[$port]:+"wsl:${WSL[$port]}"} ${DOCKER[$port]:+"docker:${DOCKER[$port]}"} ${WIN[$port]:+"windows:${WIN[$port]}"})
  if ! used "$port"; then
    printf "%-7s %-10s \e[32m%-8s\e[0m %s\n" "$port" "${WANT[$port]}" FREE "-"
  elif ours "$port"; then
    printf "%-7s %-10s \e[36m%-8s\e[0m %s\n" "$port" "${WANT[$port]}" OURS "$who"
  else
    printf "%-7s %-10s \e[31m%-8s\e[0m %s -> try %s\n" "$port" "${WANT[$port]}" USED "$who" "$(next_free "$port")"
    conflicts=$((conflicts + 1))
  fi
done

# --- 2. Everything that is listening ----------------------------------------
printf "\n== All ports in use ==\n"
printf "%-7s %-28s %-36s %s\n" PORT WSL DOCKER WINDOWS
for port in $(printf "%s\n" "${!WSL[@]}" "${!DOCKER[@]}" "${!WIN[@]}" | sort -nu); do
  [[ $port -lt 1024 ]] && continue   # skip system ports
  printf "%-7s %-28s %-36s %s\n" "$port" "${WSL[$port]:--}" "${DOCKER[$port]:--}" "${WIN[$port]:--}"
done

printf "\n%s\n" "$([[ $conflicts -eq 0 ]] && echo "OK: all project ports are free or used by this project." \
  || echo "$conflicts conflict(s). Set new host ports in .env (see API_PORT etc.)")"
exit "$conflicts"
