// PM2 process file for the Ad Club Madras API (FastAPI under uvicorn) and website (Next.js).
//
//   sudo -u adclub -H pm2 start /srv/adclub/current/backend/deploy/pm2/ecosystem.config.js
//   sudo -u adclub -H pm2 save
//
// Both apps listen on 127.0.0.1 only; nginx is the only way in (deploy/nginx/).
//
// The settings are read from /etc/adclub/api.env and /etc/adclub/web.env each time this file
// is loaded, so a changed value needs `pm2 startOrReload <this file> --update-env`. This file
// holds no secret. It refuses to start while a template placeholder such as <site-domain>
// is still in either file.
//
// Optional overrides, for example for a staging copy on the same server:
//   ADCLUB_NAME      process name prefix            (default adclub)
//   ADCLUB_ROOT      folder with backend/ and frontend/ (default /srv/adclub/current)
//   ADCLUB_ENV_DIR   folder with api.env and web.env (default /etc/adclub)
//   ADCLUB_API_PORT  (default 8000)   ADCLUB_WEB_PORT  (default 3000)
//   ADCLUB_VENV_BIN  the virtual environment's bin folder, relative to backend/ (default .venv/bin)
// A different port must also be changed in the env files (BACKEND_API_URL,
// FRONTEND_INTERNAL_URL) and in the nginx upstreams.

const fs = require('fs');
const path = require('path');

const NAME = process.env.ADCLUB_NAME || 'adclub';
const ROOT = process.env.ADCLUB_ROOT || '/srv/adclub/current';
const ENV_DIR = process.env.ADCLUB_ENV_DIR || '/etc/adclub';
const API_PORT = process.env.ADCLUB_API_PORT || '8000';
const WEB_PORT = process.env.ADCLUB_WEB_PORT || '3000';
const VENV_BIN = process.env.ADCLUB_VENV_BIN || '.venv/bin';

// KEY=VALUE lines, as in deploy/env/*.example. Values are taken literally (no shell
// expansion), so commas and spaces need no quoting; surrounding quotes are removed.
function readEnv(file) {
  const env = {};
  for (const raw of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const at = line.indexOf('=');
    if (at < 1) throw new Error(`${file}: not KEY=VALUE: ${line.slice(0, 40)}`);
    const key = line.slice(0, at).trim();
    let value = line.slice(at + 1).trim();
    if (value.length > 1 && (value[0] === '"' || value[0] === "'") && value.endsWith(value[0])) {
      value = value.slice(1, -1);
    }
    if (/^<.*>$/.test(value)) {
      throw new Error(`${file}: ${key} is still the template placeholder; fill it in or leave it empty`);
    }
    env[key] = value;
  }
  return env;
}

const common = {
  exec_mode: 'fork',
  instances: 1,
  autorestart: true,
  restart_delay: 3000,
  max_restarts: 20,
  min_uptime: '20s',
  kill_timeout: 15000,
  time: true,
  merge_logs: true,
};

module.exports = {
  apps: [
    {
      ...common,
      name: `${NAME}-api`,
      cwd: path.join(ROOT, 'backend'),
      // `python -m uvicorn`, not the bin/uvicorn launcher, so the run does not depend on the
      // launcher's first line naming the right interpreter.
      script: path.join(ROOT, 'backend', VENV_BIN, 'python'),
      interpreter: 'none',
      // Private: only nginx and the website reach it. --timeout-keep-alive must stay above
      // nginx's upstream keepalive_timeout (60s). The forwarded client address is trusted from
      // the local proxy only, and nginx overwrites it with the real one.
      args: [
        '-m', 'uvicorn', 'app.main:app',
        '--host', '127.0.0.1', '--port', API_PORT,
        '--workers', '2',
        '--timeout-keep-alive', '75',
        '--proxy-headers', '--forwarded-allow-ips', '127.0.0.1',
      ],
      env: readEnv(path.join(ENV_DIR, 'api.env')),
    },
    {
      // Every 15 minutes: tries again the staff emails about enquiries that could not be sent
      // (scripts/retry_notifications.py). Runs, exits, and waits for the next quarter hour.
      name: `${NAME}-notify-retry`,
      cwd: path.join(ROOT, 'backend'),
      script: path.join(ROOT, 'backend', VENV_BIN, 'python'),
      interpreter: 'none',
      args: ['-m', 'scripts.retry_notifications'],
      exec_mode: 'fork',
      instances: 1,
      autorestart: false,
      cron_restart: '*/15 * * * *',
      time: true,
      env: readEnv(path.join(ENV_DIR, 'api.env')),
    },
    {
      // Every 3 hours: copies the Meta Ads results (scripts/meta_sync.py), read-only towards
      // Meta. Exits at once while META_ACCESS_TOKEN or META_AD_ACCOUNT_ID is empty.
      name: `${NAME}-meta-sync`,
      cwd: path.join(ROOT, 'backend'),
      script: path.join(ROOT, 'backend', VENV_BIN, 'python'),
      interpreter: 'none',
      args: ['-m', 'scripts.meta_sync'],
      exec_mode: 'fork',
      instances: 1,
      autorestart: false,
      cron_restart: '15 */3 * * *',
      time: true,
      env: readEnv(path.join(ENV_DIR, 'api.env')),
    },
    {
      ...common,
      name: `${NAME}-web`,
      cwd: path.join(ROOT, 'frontend'),
      script: path.join(ROOT, 'frontend', 'node_modules', 'next', 'dist', 'bin', 'next'),
      // --keepAliveTimeout must stay above nginx's upstream keepalive_timeout (60s); Next.js's
      // own default is 5s, which lets nginx reuse a connection the website has just closed.
      args: ['start', '--hostname', '127.0.0.1', '--port', WEB_PORT, '--keepAliveTimeout', '75000'],
      env: readEnv(path.join(ENV_DIR, 'web.env')),
    },
  ],
};
