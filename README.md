# FLOP Testnet Telegram monitor

A self-hosted, single-operator bot for a FLOP Testnet validator. The inline dashboard has 17 buttons in English, Russian and German. It monitors the node without signing transactions or changing validator settings.

- Compare local finality with the public Testnet RPC at a common height. Track peers, validator status, stake, Aleph membership and DA log errors.
- Compare Docker image references with the FLOP installer manifest and a pinned validator recommendation in `versions.py`. A mismatch calls for manual review. The bot never upgrades the node.
- Count finalized blocks over 1, 6 and 24 hours. Compare observed proposals with canonical blocks and estimate BABE secondary slot outcomes.
- Reconcile the 24-hour free balance change with block fees, consensus payouts, inference claims, transfers and fees paid. Vouchers are shown separately in raw units.

## Requirements

Linux with systemd user services, Python 3.11+, Node.js 22+ with npm and Docker CLI. Use one private bot from @BotFather per installation. Never provide a validator seed, signer key or wallet password.

This targets the archive configuration of FLOP Testnet. It expects Compose containers named `<project>-validator-1`, `<project>-da-validator-1` and `<project>-da-ingress-1`. The node must publish 9944/tcp once on 127.0.0.1 with HTTP and WebSocket RPC. Do not expose RPC publicly. The operator account must already be trusted with Docker access, which can grant root-equivalent privileges. Review the code before running it.

## Install

Use the operator account, without sudo. Choose a permanent directory with no spaces. Clone the project into that directory.

```bash
git clone https://github.com/BeeHiveTeam/Flop_tg_bot.git
cd Flop_tg_bot
npm ci --ignore-scripts
python3 -m unittest -v
node test_babe.cjs
docker compose ls
python3 config.py
python3 history.py
python3 monitor.py
```

Enter the public validator account (SS58 prefix 42), Compose project name without a trailing separator, an existing host path on the validator data disk, a display name and a sponsored stake floor in whole FLOP. Zero disables the extra sponsorship floor. The chain minimum is still checked.

First sync queries about 42,000 finalized blocks in small batches and can take several minutes. It resumes from SQLite. Check for a recent block number and review any issues before pairing. If history is pruned or coverage does not span 24 hours, statistics may be unavailable. Do not reset your validator database for this bot.

```bash
python3 connect.py
./install.sh
systemctl --user status flop-tg-bot.service
systemctl --user list-timers 'flop-tg-*'
```

Enter the BotFather token only at the hidden terminal prompt. Open the one-time link in your own private chat, press Start and wait for confirmation. After installation send /start. Use /lang to cycle languages. Only the paired user and chat can request data. If user services stop on logout, ask your administrator to enable lingering for this account.

## Operations

Runtime files live under `~/.config/flop-tg-bot` (override with FLOP_HOME before all setup commands). Keep this directory private. It includes telegram.json with the token, config.json and a per-address state directory. To enable a daily report at 06:00 UTC, create an empty file named daily.enabled alongside config.json. Delete that file to disable it.

Watch and history timers run every two minutes. Image checks use the public flop-labs/network release on GitHub every six hours. The public RPC receives block queries. Telegram receives dashboard messages and alerts, including operator name, balances and disk usage. No webhook or inbound Telegram port is required.

```bash
journalctl --user -u flop-tg-watch -u flop-tg-history -u flop-tg-bot -n 40
```

The bot resolves BABE keys in epoch order using Session.KeyOwner at the finalized block. Only a subset of active validators may produce blocks in a session. The first run after upgrading rebuilds unverified rosters from the local archive and keeps indexed blocks and income. If a key cannot be resolved, the bot keeps the last complete report and retries on the next run.

Use `/rotation` to see the current assignment and the next one when available. The one-hour proposal alert requires continuous observation while assigned.

Block records from logs cover only periods observed by the bot. Missing secondary slots do not establish a validator fault. Balance classification uses events at blocks where free balance changes. Net-zero activity can be missed. Unclassified differences remain visible. Figures are for monitoring, not a complete transaction ledger. A quiet DA log does not prove successful reads.

## Optional HTTP monitoring

The /da dashboard separates network-wide audit counters from validator sanctions. HTTP monitoring is off by default. Enable it only if your DA ingress already emits the following format to Docker logs or you have reviewed a suitable Nginx change. The installer does not reconfigure DA, Nginx or any network.

Example for the Nginx http context, replacing an existing access_log off directive for the DA service:

```nginx
map $request_method $operation {
    default other;
    GET read;
    HEAD read;
    PUT write;
    POST write;
}
log_format da_status 'da_http $operation $status $upstream_status';
access_log /dev/stdout da_status;
```

This access log omits IP addresses, URLs, headers and bodies. Review log rotation separately. Standard Nginx error logs can still contain sensitive details. The bot keeps only aggregate counts from matching lines.

Create an empty http.enabled file next to config.json. Remove it to disable the feature. The dashboard splits reads and writes over the last five minutes. For each operation, at least five HTTP 429 responses or five server errors at a rate of 5% or higher trigger an alert. A 429 with upstream status 429 is attributed to DA. Other 429s are attributed to the ingress. The parser expects a single upstream status. Missing samples and truncated windows are flagged. A 404 alone does not prove lost data, and 429s do not establish a penalty.

## Stop or uninstall

```bash
systemctl --user disable --now flop-tg-{history.timer,watch.timer,bot.service}
systemctl --user stop flop-tg-{history,watch}.service
rm -- ~/.config/systemd/user/flop-tg-{bot.service,history.service,history.timer,watch.service,watch.timer}
systemctl --user daemon-reload
```

These commands leave operator data and the validator untouched. Revoke the token through BotFather when retiring the bot. To re-pair, stop the services first, run connect.py and install.sh again.

## License

MIT. Independent community software by BeeHive.
