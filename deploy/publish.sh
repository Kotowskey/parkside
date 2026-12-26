#!/bin/bash
# Upload public/* to dhosting. Tries FTPS, then plain FTP (lftp).
# Optional: set repo variable USE_SFTP=true and SSH_* secrets (see README).

set -euo pipefail

SERVER="${FTP_SERVER#ftp://}"
SERVER="${SERVER#ftps://}"
REMOTE="${FTP_SERVER_DIR:-}"
REMOTE="${REMOTE#/}"
if [ -n "$REMOTE" ] && [ "${REMOTE: -1}" != "/" ]; then
  REMOTE="${REMOTE}/"
fi

FILES="index.html styles.css app.js icon.png og.png data.json"

publish_lftp() {
  scheme="$1"
  ssl_force="false"
  if [ "$scheme" = "ftps" ]; then
    ssl_force="true"
  fi

  echo "=== lftp ${scheme}://${SERVER} (remote: ${REMOTE:-/}) ==="

  cd_cmd=""
  if [ -n "$REMOTE" ]; then
    cd_cmd="cd ${REMOTE};"
  fi

  put_cmds=""
  for f in $FILES; do
    put_cmds="${put_cmds}put public/${f} -o ${f};"
  done

  export LFTP_PASSWORD="${FTP_PASSWORD}"
  lftp -e "
set cmd:fail-exit yes;
set net:timeout 30;
set net:max-retries 1;
set ftp:passive-mode on;
set ftp:prefer-epsv no;
set ftp:use-feat no;
set ftp:ssl-force ${ssl_force};
set ssl:verify-certificate no;
open --env-password -u ${FTP_USERNAME} ${scheme}://${SERVER};
${cd_cmd}
${put_cmds}
bye
"
}

if [ "${USE_SFTP:-}" = "true" ]; then
  echo "=== SFTP/SCP (SSH) ==="
  key="${SSH_KEY_FILE:-$HOME/.ssh/id_ed25519}"
  if [ ! -f "$key" ]; then
    echo "Brak klucza SSH ($key). Dodaj secret SSH_PRIVATE_KEY."
    exit 1
  fi
  target="${SSH_TARGET_DIR%/}/"
  for f in $FILES; do
    scp -i "$key" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=30 \
      "public/${f}" "${SSH_USERNAME}@${SSH_HOST}:${target}${f}"
  done
  echo "Deploy OK via SFTP"
  exit 0
fi

sudo apt-get install -y -qq lftp openssh-client >/dev/null

for scheme in ftps ftp; do
  if publish_lftp "$scheme"; then
    echo "Deploy OK via ${scheme}"
    exit 0
  fi
  echo "${scheme} failed."
done

echo "All FTP methods failed."
exit 1
