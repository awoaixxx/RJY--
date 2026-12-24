#!/usr/bin/env bash
set -euo pipefail

# RJY IPA 软件源管理器 v2 一键安装/更新脚本（Ubuntu / Debian）
# 用法：
#   sudo bash install.sh
# 或带环境变量免交互：
#   sudo PORT=8899 HOST=127.0.0.1 ADMIN_PASSWORD='你的强密码' bash install.sh

REPO_URL="${REPO_URL:-https://github.com/awoaixxx/RJY--.git}"
INSTALL_DIR="${INSTALL_DIR:-/opt/ipa-source-manager}"
SERVICE_NAME="${SERVICE_NAME:-ipa-source-manager}"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8899}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
DEFAULT_UPSTREAM_UDID="${DEFAULT_UPSTREAM_UDID:-}"
TZ_VAL="${TZ:-Asia/Shanghai}"

if [[ "${EUID}" -ne 0 ]]; then
  SUDO="sudo"
else
  SUDO=""
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "[*] 未检测到 python3，正在安装..."
  ${SUDO} apt-get update -qq
  ${SUDO} apt-get install -y -qq python3
fi

PY_VER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' || {
  echo "[!] 需要 Python 3.8+，当前版本：${PY_VER}"
  exit 1
}
echo "[✓] Python ${PY_VER}"

if ! command -v git >/dev/null 2>&1; then
  echo "[*] 未检测到 git，正在安装..."
  ${SUDO} apt-get update -qq
  ${SUDO} apt-get install -y -qq git
fi

RUN_USER="${SUDO_USER:-${USER:-root}}"
if [[ "${RUN_USER}" == "root" ]] && id -u ubuntu >/dev/null 2>&1; then
  RUN_USER="ubuntu"
fi

if [[ -d "${INSTALL_DIR}/.git" ]]; then
  echo "[*] 检测到已有安装目录 ${INSTALL_DIR}，正在备份数据库并拉取更新..."
  if [[ -f "${INSTALL_DIR}/data/app.db" ]]; then
    mkdir -p "${INSTALL_DIR}/data/backups"
    cp -f "${INSTALL_DIR}/data/app.db" "${INSTALL_DIR}/data/backups/app.db.$(date +%Y%m%d_%H%M%S).bak"
  fi
  ${SUDO} -u "${RUN_USER}" git -C "${INSTALL_DIR}" pull --ff-only
elif [[ -d "${INSTALL_DIR}" ]]; then
  echo "[!] ${INSTALL_DIR} 已存在但不是 Git 仓库，请先备份或指定 INSTALL_DIR。"
  exit 1
else
  echo "[*] 克隆仓库到 ${INSTALL_DIR}..."
  ${SUDO} mkdir -p "${INSTALL_DIR}"
  ${SUDO} chown -R "${RUN_USER}:${RUN_USER}" "${INSTALL_DIR}"
  ${SUDO} -u "${RUN_USER}" git clone --depth 1 "${REPO_URL}" "${INSTALL_DIR}"
fi

${SUDO} mkdir -p "${INSTALL_DIR}/data/files" "${INSTALL_DIR}/data/work" "${INSTALL_DIR}/data/cache"
${SUDO} chown -R "${RUN_USER}:${RUN_USER}" "${INSTALL_DIR}/data"

# 写入 .env（仅首次生成；已有则保留）
ENV_FILE="${INSTALL_DIR}/.env"
if [[ ! -f "${ENV_FILE}" ]]; then
  if [[ -z "${ADMIN_PASSWORD}" && -t 0 ]]; then
    read -r -p "请设置首次管理员密码（留空则默认 admin123，登录后务必修改）: " ADMIN_PASSWORD || true
  fi
  {
    echo "HOST=${HOST}"
    echo "PORT=${PORT}"
    echo "TZ=${TZ_VAL}"
    [[ -n "${ADMIN_PASSWORD}" ]] && echo "ADMIN_PASSWORD=${ADMIN_PASSWORD}"
    [[ -n "${DEFAULT_UPSTREAM_UDID}" ]] && echo "DEFAULT_UPSTREAM_UDID=${DEFAULT_UPSTREAM_UDID}"
  } | ${SUDO} tee "${ENV_FILE}" >/dev/null
  ${SUDO} chmod 600 "${ENV_FILE}"
  ${SUDO} chown "${RUN_USER}:${RUN_USER}" "${ENV_FILE}"
  echo "[✓] 已生成 ${ENV_FILE}"
else
  echo "[✓] 保留已有 ${ENV_FILE}"
fi

UNIT_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
${SUDO} tee "${UNIT_FILE}" >/dev/null <<EOF
[Unit]
Description=RJY IPA Source Manager v2
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${INSTALL_DIR}
EnvironmentFile=-${ENV_FILE}
ExecStart=/usr/bin/python3 ${INSTALL_DIR}/app.py
Restart=always
RestartSec=5
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
EOF

${SUDO} systemctl daemon-reload
${SUDO} systemctl enable --now "${SERVICE_NAME}.service"
sleep 1
${SUDO} systemctl --no-pager -l status "${SERVICE_NAME}.service" | head -n 12 || true

echo ""
echo "========================================"
echo "安装完成！服务已启动：${SERVICE_NAME}.service"
echo "本地监听：http://${HOST}:${PORT}"
echo "如使用域名反代，可参考：${INSTALL_DIR}/deploy/Caddyfile.example"
echo ""
echo "首次登录 3 步走："
echo "  1. 登录后台 → 设置 → 账号：修改管理员密码"
echo "  2. 设置 → OpenList：填地址/Token → 点「读取挂载目录」选盘 → 点「全链路自检」"
echo "  3. 上游源 → 新增上游源：直接粘贴链接 → 点「测试解锁与拉取」→ 保存并同步"
echo "日常更新：bash ${INSTALL_DIR}/scripts/update.sh"
echo "========================================"
