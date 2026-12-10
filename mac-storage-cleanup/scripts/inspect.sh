#!/bin/bash
# macOS, read only. Expand one component at a time after checking its parent.
set -eu
shopt -s nullglob
codex=${CODEX_HOME:-"$HOME/.codex"}
support="$HOME/Library/Application Support"

walk() {
  local dir=$1 rest=$2 part child
  case "${dir##*/}" in 04_Private|..|.) return 0 ;; esac
  [[ ! -L "$dir" && -e "$dir" ]] || return 0
  if [[ -z "$rest" ]]; then
    du -x -I 04_Private -sk "$dir" || printf '未完整统计 %s\n' "$dir" >&2
    return 0
  fi
  if [[ ! -r "$dir" || ! -x "$dir" ]]; then
    printf '无法访问 %s\n' "$dir" >&2
    return 0
  fi
  part=${rest%%/*}
  if [[ "$rest" == */* ]]; then rest=${rest#*/}; else rest=; fi
  if [[ "$part" == *'*'* ]]; then
    for child in "${dir%/}"/*; do
      if [[ "${child##*/}" == $part ]]; then walk "$child" "$rest"; fi
    done
  else
    walk "${dir%/}/$part" "$rest"
  fi
}

sizes() {
  local p
  for p in "$@"; do
    [[ "$p" == /* ]] || { echo '请提供绝对路径' >&2; exit 2; }
    walk / "${p#/}"
  done
}

case "${1:-space}" in
  3|releases)
    for root in "${@:2}"; do
      if [[ "$root" != /* || "$root" == *'*'* || -z "${root//\//}" ]]; then
        echo '请提供具体目录的绝对路径，不使用通配符或文件系统根目录' >&2
        exit 2
      fi
    done ;;
esac

df -kP "$HOME"
case "${1:-space}" in
  space) exit 0 ;;
  1) sizes "$HOME/.npm/_cacache" "$HOME/.cache/eden/*/emo_cache_dir" \
       "$HOME/Library/Caches/"{go-build,Yarn,pip} ;;
  2) sizes "$support/LarkShell/sdk_storage/log" "$support/Trae/logs" \
       "$support/LarkShell/"{aha,iron}"/users/*/profile_*/Service Worker/CacheStorage" \
       "$support/Citro Labs/ego lite/*/Service Worker/CacheStorage" \
       "$support/Arc/User Data/*/Service Worker/CacheStorage" \
       "$support/微信开发者工具/Partitions/"{appservice,simulator}"_*/Cache" \
       "$HOME/Library/Caches/"{LarkShell,"Citro Labs/ego lite",Arc} ;;
  3) sizes "$codex/worktrees" "$HOME/Library/pnpm/store/v[0-9]*" "$HOME/Library/Caches/pnpm"
     for root in "${@:2}"; do
       sizes "${root%/}/"{releases,.releases,deploy/releases,".local/*release*"}
     done ;;
  releases)
     [[ $# -gt 1 ]] || { echo '请指定发布目录' >&2; exit 2; }
     sizes "${@:2}" ;;
  codex) sizes "$codex/worktrees" "$codex/sessions" "$codex/archived_sessions" \
           "$codex/generated_images" "$codex/*.sqlite*" "$HOME/Library/Caches/Codex" ;;
  *) echo 'Usage: bash scripts/inspect.sh [space|1|2|3|releases|codex] [absolute-path ...]' >&2; exit 2 ;;
esac
