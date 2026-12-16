# Publishing the demonstration on one AWS Lightsail machine

What this sets up (prototype decisions D39 to D42): one machine of 2 GB that
runs the four services and PostgreSQL in containers, with a proxy in front
that gives each service its public name over HTTPS. Documents and the
database live on the machine's disk.

| Public name | Service |
|---|---|
| `casefile.dpi-a.com` | the manager and the guided tour |
| `casefile-node.dpi-a.com` | the exchange node and the person's desk |
| `casefile-sign.dpi-a.com` | the signing service |
| `casefile-b.dpi-a.com` | the second system |

**What was tried and what was not.** On 2026-12-15 the files of this folder
were run on one computer with local names (`*.localhost`) and the proxy's own
certificates: the eleven browser tests passed through the proxy over HTTPS,
cookies carried `Secure`, plain HTTP was redirected, and the optional page of
step 7 was served. On 2026-12-16 steps 1 to 5 and 7 were done on Lightsail
(the machine and its firewall through the console) with the real names: the
four certificates came from Let's Encrypt and the manager, the node, the
second system and the page of step 7 answered over HTTPS. Not tried: the
browser tests against the public address, and the assistant connector from
claude.ai. The `aws lightsail` commands of step 1 were written from memory of
the AWS documentation and not run: check the two identifiers they name, or do
step 1 in the Lightsail console, where HTTPS (443) has to be added to the
instance's firewall by hand.

Commands marked **laptop** run on your computer, from the root of the
repository; those marked **server** run on the machine, over SSH.

## 1. The machine (laptop, or the Lightsail console)

In the console: create an instance, Linux, *OS only*, Ubuntu 24.04, the plan
of 2 GB; create a static IP and attach it; in *Networking*, open ports 80 and
443 (IPv4 and IPv6) next to 22.

The same with the AWS command line:

```sh
aws lightsail get-bundles    --query 'bundles[?ramSizeInGb==`2.0`].[bundleId,price]' --output table
aws lightsail get-blueprints --query 'blueprints[?group==`ubuntu`].blueprintId'      --output table

aws lightsail create-instances --instance-names casefile \
  --availability-zone us-east-1a --blueprint-id ubuntu_24_04 --bundle-id small_3_0
aws lightsail allocate-static-ip --static-ip-name casefile-ip
aws lightsail attach-static-ip   --static-ip-name casefile-ip --instance-name casefile
aws lightsail open-instance-public-ports --instance-name casefile \
  --port-info fromPort=80,toPort=80,protocol=TCP
aws lightsail open-instance-public-ports --instance-name casefile \
  --port-info fromPort=443,toPort=443,protocol=TCP
aws lightsail get-static-ip --static-ip-name casefile-ip --query staticIp.ipAddress --output text
```

Download the instance's SSH key from the console (*Account, SSH keys*) and
keep the address the last command prints. Below it is `IP` and the key is
`KEY.pem`.

## 2. The names (where the DNS of dpi-a.com is managed)

Four `A` records pointing to `IP`: `casefile`, `casefile-node`,
`casefile-sign`, `casefile-b`. Wait until they answer before step 5, or the
certificates fail:

```sh
for n in casefile casefile-node casefile-sign casefile-b; do dig +short $n.dpi-a.com; done
```

## 3. Docker on the machine (server)

```sh
ssh -i KEY.pem ubuntu@IP
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
# room to build the image on 2 GB
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
exit
```

## 4. The code (laptop)

Copied from this computer, so nothing needs to be public yet. `var/` (keys
and data) is never copied in either direction.

```sh
rsync -az --delete -e "ssh -i KEY.pem" \
  --exclude .venv --exclude node_modules --exclude var --exclude __pycache__ \
  --exclude web/test-results --exclude manager/static/app --exclude manager/staticfiles \
  project/ ubuntu@IP:casefile/
```

## 5. Configuration and start (server)

The configuration is written once, on the machine: new keys and secrets for
each service, in `var/deploy`. Running it again is refused, because new keys
would orphan the data. `YOUR-EMAIL` is where Let's Encrypt writes if a
certificate is about to expire.

```sh
ssh -i KEY.pem ubuntu@IP
cd casefile
alias dc='docker compose -p casefile -f compose.services.yaml -f compose.public.yaml'

dc build
mkdir -p var/deploy var/data/manager var/data/second var/www
docker run --rm -v "$PWD/var/deploy:/out" --entrypoint python casefile-prototype \
  scripts/deploy_config.py /out --tls YOUR-EMAIL \
  --manager https://casefile.dpi-a.com      http://manager:8080 \
  --node    https://casefile-node.dpi-a.com http://node:8080 \
  --signing https://casefile-sign.dpi-a.com http://signing:8080 \
  --second  https://casefile-b.dpi-a.com    http://second:8080

dc up -d
dc ps
dc logs proxy | grep -i -E "certificate obtained|error"
```

## 6. Check (laptop)

```sh
for n in casefile casefile-node casefile-b; do curl -s -o /dev/null -w "$n %{http_code}\n" https://$n.dpi-a.com/; done
curl -s https://casefile.dpi-a.com/.well-known/oauth-authorization-server/o | head -c 200
```

Then in a browser: `https://casefile.dpi-a.com`, the sample users of the
README. And the one thing never tried: in claude.ai, *Connectors, Add custom
connector*, with `https://casefile.dpi-a.com/mcp`.

The browser tests can run against the public address, but they write data
and one of them deletes a legal source: run them once, then reset the data
(step 8).

```sh
cd project/web
E2E_MANAGER_URL=https://casefile.dpi-a.com E2E_NODE_URL=https://casefile-node.dpi-a.com \
E2E_SECOND_URL=https://casefile-b.dpi-a.com PLAYWRIGHT_BROWSERS_PATH=0 npx playwright test
```

## 7. Optional: a page for dpi-a.com on the same machine

Two more `A` records to `IP`: `dpi-a.com` and `www`. Then, on the server:

```sh
cd casefile
cp deploy/www.caddy.example var/deploy/sites/www.caddy
# put the page in var/www/ (index.html and what it needs), then:
dc restart proxy
```

## 8. Afterwards (server, in `casefile/`, with the alias of step 5)

```sh
# a new version of the code: step 4 from the laptop, then
dc up -d --build

# start the demonstration again from empty (keeps the keys and the certificates)
dc down
docker volume rm casefile_pg-data
rm -rf var/data/manager/* var/data/second/*
dc up -d

# what is happening
dc ps
dc logs --tail 100 manager
```

Backup: a Lightsail snapshot of the instance copies the database and the
documents together (`aws lightsail create-instance-snapshot
--instance-name casefile --instance-snapshot-name casefile-AAAA-MM-DD`).

## What to know

- Only the proxy is reachable from outside (ports 80 and 443). PostgreSQL and
  the services' own ports are not published; the database passwords in
  `compose.services.yaml` are the same fixed ones of the local run and protect
  nothing by themselves.
- `var/deploy` on the machine holds every private key of the demonstration.
  It exists only there.
- The volume `casefile_proxy-data` holds the certificates. Removing it makes
  the proxy ask for new ones, and Let's Encrypt limits how many it gives per
  week.
- The data folders are written by the containers' user, number 1000, which is
  the `ubuntu` user of the machine. On a machine with another first user, run
  `sudo chown -R 1000 var/data`.
- Everything in the demonstration is invented and says so. It is not a place
  for real documents.
