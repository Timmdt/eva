#!/bin/sh
case "$1" in
  'Username for '*github.com*) printf '%s\n' 'x-access-token' ;;
  'Password for '*github.com*) cat "$CODING_AGENT_TOKEN_FILE" ;;
  *) exit 1 ;;
esac
