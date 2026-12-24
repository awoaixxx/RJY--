#!/usr/bin/env bash
set -euo pipefail

# 备份 SQLite 数据库（保留最近 7 份）、拉取最新代码并重启 systemd 服务
INSTALL_DIR="${INSTALL_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
SERVICE_NAME="${SERVICE_NAME:-ipa-source-manager}"

if [[ "${EUID}" -ne 0 ]]; then
  SUDO="sudo"
else
  SUDO=""
fi

if [[ -f "${INSTALL_DIR}/data/app.db" ]]; then
  BACKUP_DIR="${INSTALL_DIR}/data/backups"
  mkdir -p "${BACKUP_DIR}"
  BACKUP_FILE="${BACKUP_DIR}/app.db.$(date +%Y%m%d_%H%M%S).bak"
  cp -f "${INSTALL_DIR}/data/app.db" "${BACKUP_FILE}"
  echo "[✓] 已备份数据库：${BACKUP_FILE}"
  # 仅保留最近 7 份备份
  ls -1t "${BACKUP_DIR}"/app.db.*.bak 2>/dev/null | tail -n +8 | xargs -r rm -f
fi

if [[ ! -d "${INSTALL_DIR}/.git" ]]; then
  echo "[!] ${INSTALL_DIR} 不是 Git 仓库，跳过 git pull。"
  exit 1
fi

git -C "${INSTALL_DIR}" pull --ff-only
${SUDO} systemctl restart "${SERVICE_NAME}.service"
${SUDO} systemctl is-active --quiet "${SERVICE_NAME}.service" && echo "[✓] ${SERVICE_NAME}.service 已重启并运行中" || {
  echo "[!] 服务重启异常，请查看：journalctl -u ${SERVICE_NAME}.service -n 40"
  exit 1
}
