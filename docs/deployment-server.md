# Putting CF Coach on a server of your own

This way costs money, and it is the only one with the visualizer. The free way is [deployment.md](deployment.md).

For any server with Ubuntu 22.04 or newer. You need about one hour.

**What you need**

- A server with **4 GB of memory**, 2 processors and 40 GB of disk space. A normal virtual server, not "serverless".
  Use it for nothing else: it runs strangers' code.
- A domain, or a free subdomain, whose DNS records you can change.
- Your computer, with collected data and `ml/build_recommender.py` done.

Replace `your-domain.example` and `SERVER_ADDRESS` everywhere.

## 1. Server and domain

1. Create the server with an SSH key, not with a password. If the provider has a firewall, open TCP 22, 80 and 443
   and UDP 443, and nothing else.
2. In the DNS settings of the domain, add one **A record** to the IPv4 address of the server. Do not add an AAAA record.
3. Wait until your computer finds the server: `nslookup your-domain.example` shows its address.

## 2. Prepare the server

Connect, with the user name that your provider gives you (often `ubuntu` or `root`):

```bash
ssh ubuntu@SERVER_ADDRESS
```

```bash
sudo git clone https://github.com/Manaswimishr/cf-coach.git /opt/cf-coach
```

```bash
cd /opt/cf-coach
```

```bash
sudo bash deploy/setup_server.sh https://your-domain.example
```

This installs Docker and gVisor, writes `.env` with a new database password, and starts a backup every night. The
visualizer is still switched off.

## 3. Keys

Create the apps at Google, GitHub and Codeforces with the addresses in
["Values for the public site"](oauth-setup.md#values-for-the-public-site). Type the keys on the server only:

```bash
sudo nano .env
```

Save with Ctrl+O and Enter, leave with Ctrl+X.

## 4. Start

```bash
sudo bash deploy/deploy.sh
```

Wait for the line **"OK: code runs inside gVisor, and GDB can record it."** Then open `https://your-domain.example`.
Caddy gets the certificate by itself, which can take a minute.

## 5. Bring the recommendations to the server

On your computer, in the repo root. This writes the IDs and handles of the sampled users and the two prepared files
into `data/server_data.zip`. It contains no accounts and no submissions.

If the whole app runs in Docker:

```bash
docker compose run --rm tools python scripts/transfer_data.py export
```

Or, with the virtual environment of the setup guide:

```bash
python scripts/transfer_data.py export
```

Copy it to the server. This command is the same in PowerShell:

```bash
scp data/server_data.zip ubuntu@SERVER_ADDRESS:/tmp/
```

On the server, in `/opt/cf-coach`:

```bash
sudo mkdir -p data && sudo mv /tmp/server_data.zip data/
```

```bash
sudo docker compose run --rm tools python scripts/transfer_data.py import
```

Database IDs differ between two databases, so the import looks up every user by handle and every problem by contest and
index. Safe to repeat.

## 6. Switch the visualizer on

Read "The risk" below first. Only if `deploy.sh` ended with "OK": run `sudo nano .env`, change the line to
`VISUALIZER_ENABLED=true`, and then:

```bash
sudo docker compose up -d --wait
```

To switch it off again, set `false` and run the same command.

## 7. Last checks

- [ ] `http://your-domain.example` leads to `https://`, and the browser shows no warning.
- [ ] A private window shows the public profile, and no recommendations.
- [ ] Sign-in with each provider and "Verify with Codeforces" work, and your recommendations appear.
- [ ] A program runs in the visualizer.
- [ ] `sudo bash deploy/nightly.sh` ends without an error, and `sudo ls /var/backups/cf-coach` shows a file.
- [ ] The link is in the README and in "About" of the GitHub page.

## Later

**Update to the newest code:** `sudo bash deploy/deploy.sh`

**Refresh the recommendations,** every month or two, because they come from the last 90 days before the collection. On your
computer: `python scripts/collect_data.py --refresh` (about 5 hours, Ctrl+C and the same command continue it), then
`python ml/build_recommender.py`, then step 5. The evaluation is not repeated: its result belongs to December 2026.

**Backups** stay 7 days in `/var/backups/cf-coach`. They are on the same server, so copy one to your computer now and
then, first to a place that your user can read:

```bash
sudo sh -c 'install -m 600 -o ubuntu "$(ls -t /var/backups/cf-coach/*.dump | head -n 1)" /home/ubuntu/backup.dump'
```

On your computer, and then delete the copy on the server:

```bash
scp ubuntu@SERVER_ADDRESS:backup.dump .
```

A backup contains accounts. Keep it private.

**Restore:** `sudo bash deploy/restore.sh /var/backups/cf-coach/FILE.dump`. It saves the current database first.

**Look for problems:** `sudo docker compose ps`, `sudo docker compose logs --tail 100 backend`, and
`/var/log/cf-coach-nightly.log`.

## The risk of running strangers' code

What protects the server, from the inside to the outside:

1. The container has no network, no rights, a read-only disk, 512 MB, 1 processor and 25 seconds.
2. gVisor: the program talks to a second kernel written for this purpose, and not to the kernel of the server.
3. Only the small runner can use Docker. The public backend cannot, and the runner has no secrets.
4. One run at a time, 60 per hour for each address and each account, and a switch.

What remains:

- A hole in gVisor itself would let a program out. That is rare, but possible. It would then control the server, with the
  database and the keys on it. So: use the server for nothing else, run `deploy.sh` once a month for updates, and
  switch the visualizer off if a serious gVisor problem becomes known.
- The runner can control Docker, which is as powerful as root. Nobody can reach it from outside, but a hole in it would be
  serious. That is why it is so small.
- Many visitors with different addresses can keep the visualizer busy. Then others see "try again". The rest of the app
  still works.
