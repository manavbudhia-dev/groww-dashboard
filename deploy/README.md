# Oracle server + Cloudflare domain par hosting

```
Aap -> Cloudflare (login) -> Tunnel -> Oracle server 127.0.0.1:8321 -> Groww
```

Server par koi web port nahi khulta. Login do jagah check hota hai: Cloudflare Access par, aur app ke andar dobara. Login settings adhoori hon to app domain par chalu hi nahi hota.

## 1. Oracle: IP
Server ka public IP hi Groww me static IP ke roop me judega. Oracle ka **Ephemeral** IP bhi chalega: instance stop/start ya reboot karne par wahi rehta hai. Woh tab jaata hai jab instance delete (terminate) ho ya aap IP khud hatao. Chalte server par IP mat badlo: us IP par tiki baaki websites band ho jayengi. Bilkul naya server ho to shuru se **Reserved** IP lena behtar hai.

## 2. Code server par lao
```bash
git clone https://github.com/manavbudhia-dev/groww-dashboard.git ~/groww-dashboard
```
```bash
bash ~/groww-dashboard/deploy/install.sh
```
Repo public hai: keys sirf `/opt/groww-dashboard/.env` me daalo, repo ke folder me kabhi nahi. Repo ko private karo to server ko read-only [deploy key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys) deni hogi.

**Ek hi script se sab** (Cloudflare par app aur tunnel ban jane ke baad): `bash ~/groww-dashboard/deploy/go-live.sh DOMAIN TEAM.cloudflareaccess.com AUD EMAIL`

## 3. Cloudflare: login pehle, domain baad me
Zero Trust dashboard me (domain pehle se Cloudflare par hona chahiye):

1. **Access -> Applications -> Add -> Self-hosted.** Domain: `trade.aapkadomain.com`. Policy: Allow, Include -> Emails -> sirf aapka email. Banne ke baad **Application Audience (AUD) tag** copy karo.
2. Team domain (`xyz.cloudflareaccess.com`) Zero Trust Settings me milta hai.
3. **Networks -> Tunnels -> Create -> Cloudflared.** Jo install command dikhe use server par chalao. Us command me secret token hai, kisi chat me paste mat karo.
4. Tunnel me **Public hostname** jodo: `trade.aapkadomain.com` -> Service `HTTP` -> `127.0.0.1:8321`.

## 4. App ko login batao
Server par `nano /opt/groww-dashboard/.env`, `PUBLIC_HOST`, `CF_ACCESS_TEAM`, `CF_ACCESS_AUD`, `CF_ACCESS_EMAIL` bharo, phir:

```bash
bash ~/groww-dashboard/deploy/install.sh
```
Incognito window me domain kholo: Cloudflare ka login aana chahiye, dashboard seedha nahi.

## 5. Groww (API lene ke baad)
1. API Keys page par TOTP token banao aur server ka public IP "Add static IP" me jodo.
2. Server par `bash ~/groww-dashboard/deploy/set-groww-keys.sh` chalao: token aur secret poochega (chhupa kar), save karega aur login test karega. `LIVE_TRADING=off` hi rehta hai.
3. Site par Settings -> "Connection test karo".

## Kaam ke commands
- Update: `cd ~/groww-dashboard && git pull && bash deploy/install.sh` (`.env` aur `data/` bane rehte hain)
- Logs: `sudo journalctl -u groww-dashboard -n 50`
- Turant band karna: `sudo systemctl stop groww-dashboard`
