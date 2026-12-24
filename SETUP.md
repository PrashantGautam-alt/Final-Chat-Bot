# Put the chatbot on your website: complete setup guide

This guide is for a person who has never done this before. Follow the steps in order and copy the commands.
You need about one hour.

**What you get:** a web page such as `https://chat.example.com`. People open it on a phone or computer, talk with the bot in Bengali or
Hindi, and their voice is saved on your server.

**Contents**

1. [What you need](#1-what-you-need)
2. [Database: you do not need one](#2-database-you-do-not-need-one)
3. [Get the Gemini key](#3-get-the-gemini-key)
4. [Point your web address to the server](#4-point-your-web-address-to-the-server)
5. [Install the app on the server](#5-install-the-app-on-the-server)
6. [Create the admin username and password](#6-create-the-admin-username-and-password)
7. [Make it run all the time](#7-make-it-run-all-the-time)
8. [Put it on the internet with https](#8-put-it-on-the-internet-with-https)
9. [Check that everything works](#9-check-that-everything-works)
10. [Add it to your existing website](#10-add-it-to-your-existing-website)
11. [Change the questions](#11-change-the-questions)
12. [Settings](#12-settings)
13. [Everyday commands](#13-everyday-commands)
14. [Backup](#14-backup)
15. [Update to a new version, or go back](#15-update-to-a-new-version-or-go-back)
16. [If something does not work](#16-if-something-does-not-work)
17. [Before real people use it](#17-before-real-people-use-it)

**Only want to try it on your own laptop?** You do not need this guide. See "Start here" in [README.md](README.md).

---

## 1. What you need

| What | Details |
|---|---|
| A server | A Linux computer that is always on, with **Ubuntu 24.04**. 2 CPUs and 2 GB memory are a sensible start. No graphics card is needed: the AI runs at Google |
| A login to the server | A user that may use `sudo` (the administrator's rights) |
| A web address (domain) | For example `chat.example.com`. A subdomain of your existing website is best |
| Open ports 80 and 443 | In the firewall of your server and of your hosting company |
| A Gemini API key | From Google, see step 3 |
| Disk space | About 2 MB for each minute of a person's voice. 20 GB is enough for a long time |

**Important:** normal "shared web hosting" (only PHP, FTP or WordPress) is not enough. The app must keep running and needs a live
connection. You need a real or virtual server (often called VPS).

**Words used here**

- **Terminal:** the window where you type commands.
- **SSH:** the way to open a terminal on the server: `ssh your-name@your-server`. Your hosting company tells you the name and address.
- **https:** the safe form of a web address. Phones allow the microphone and the location **only** on https pages.

In this guide, replace `chat.example.com` with your own address everywhere.

## 2. Database: you do not need one

There is **no database** to install: no MySQL, no MongoDB, nothing. The app saves everything as normal files in one folder:

```
/opt/chatbot/app/interview/out/
    sessions/<id>/          Bengali conversations
    sessions_hindi/<id>/    Hindi conversations
        person_16k.wav            the person's voice
        session.json              times, text and summary
        questions_and_answers.txt only in custom mode
        location.json             the location, or why it is missing
    admin/                  the admin account and the uploaded questions
```

The folder is created by itself. You only have to **back it up** (step 14) and **never delete it**.

## 3. Get the Gemini key

The key lets the app use Google's AI.

1. Open https://aistudio.google.com/apikey and log in with a Google account.
2. Choose **Create API key** and copy the key.
3. Keep it secret, like a password. Do not send it in a chat or an e-mail, and never put it in the code.

The free plan has low limits that Google can change. For many people at once, use a paid plan. Also read Google's current terms: on the
free plan Google may use the data to improve its products.

## 4. Point your web address to the server

Do this where you bought your domain (the "DNS settings"). Add one entry:

| Type | Name | Value |
|---|---|---|
| A | `chat` | the IP address of your server, for example `203.0.113.10` |

It can take from a few minutes to some hours. To check, run `ping chat.example.com`: it must show your server's IP address.

## 5. Install the app on the server

Open a terminal on the server (SSH). Copy the commands one block at a time.

**5.1 Install the programs it needs**

```bash
sudo apt update
sudo apt install -y git ffmpeg python3.12 python3.12-venv caddy nano
```

**5.2 Make a separate user for the app.** This is safer than running it as the administrator.

```bash
sudo adduser --system --group --home /opt/chatbot --shell /bin/bash chatbot
```

**5.3 Download the app**

```bash
sudo -u chatbot git clone https://github.com/PrashantGautam-alt/Final-Chat-Bot.git /opt/chatbot/app
```

**5.4 Install its Python packages**

```bash
sudo -u chatbot python3.12 -m venv /opt/chatbot/app/.venv
sudo -u chatbot /opt/chatbot/app/.venv/bin/pip install -r /opt/chatbot/app/interview/requirements.txt
```

**5.5 Save the Gemini key**

```bash
sudo -u chatbot cp /opt/chatbot/app/.env.example /opt/chatbot/app/.env
sudo chmod 600 /opt/chatbot/app/.env
sudo nano /opt/chatbot/app/.env
```

In the editor, replace `your-key-here` with your key. Save with **Ctrl+O**, **Enter**, and close with **Ctrl+X**.

## 6. Create the admin username and password

The admin can change the questions of custom mode. There is **no default password**: you choose it now.

```bash
sudo -u chatbot -i bash -c 'cd /opt/chatbot/app && .venv/bin/python -m interview.admin_account'
```

1. `Username:` 3 to 50 characters.
2. `Password:` at least 12 characters. **Nothing shows while you type. That is normal.**
3. Type the same password again. You see "Done."

Keep the password in a password manager. Nobody can read it back later. **Forgot it?** Run the same command again and type `yes`.

> This login protects **only the questions**. It does not protect the recordings.

## 7. Make it run all the time

A "service" starts the app by itself, also after a restart of the server.

**7.1 Create the service file**

```bash
sudo nano /etc/systemd/system/chatbot.service
```

Paste this, then save and close:

```ini
[Unit]
Description=Voice chatbot
After=network-online.target
Wants=network-online.target

[Service]
User=chatbot
Group=chatbot
WorkingDirectory=/opt/chatbot/app
Environment=PYTHONUNBUFFERED=1
Environment=PORT=7861
Environment=CHATBOT_FIXED_QUESTIONS=1
Environment=CHATBOT_ADMIN_QUESTIONS=1
Environment=CHATBOT_VOICE_SWITCH=1
Environment=CHATBOT_LOCATION_REQUIRED=1
Environment=CHATBOT_SAVE_CONVERSATION=0
Environment=CHATBOT_SILENCE_MS=2000
ExecStart=/opt/chatbot/app/.venv/bin/python -m interview.web
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

**7.2 Start it**

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now chatbot
```

**7.3 Check it**

```bash
curl http://127.0.0.1:7861/api/load
```

You should see something like `{"live":0,"max":4,"keys":1,"per_key":[]}`. This means that the app runs. (`"keys":1` only means that there is a key in
`.env`. Whether the key is right, you see in the first conversation.) If you see an error, go to
[step 16](#16-if-something-does-not-work).

The app listens only inside the server. That is on purpose. Do **not** open port 7861 in the firewall.

## 8. Put it on the internet with https

**Caddy** (installed in 5.1) receives the visitors and gets the free https certificate by itself.

```bash
sudo nano /etc/caddy/Caddyfile
```

Delete everything in the file and paste this, with **your** address in the first line:

```
chat.example.com {
    reverse_proxy 127.0.0.1:7861 {
        header_up CF-Connecting-IP {remote_host}
    }
}
```

The `header_up` line is for safety: the app counts wrong admin passwords for each visitor, and this line gives it the visitor's true address.

```bash
sudo systemctl restart caddy
```

If your server uses the `ufw` firewall, open the two web ports:

```bash
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
```

Now open `https://chat.example.com` in Chrome.

## 9. Check that everything works

- [ ] The page opens with **https** and without a warning.
- [ ] Generic mode: tap Start, allow location and microphone. The bot greets you and answers.
- [ ] Custom mode: choose a language. The bot asks the questions one by one.
- [ ] Location: say no. The page explains that location is needed, and nothing is recorded. Allow it, and it goes on.
- [ ] Admin: top-right button → **Custom questions** → log in.
- [ ] Try it on a real Android phone and a real iPhone.
- [ ] The recording is on the server:

```bash
sudo ls -lt /opt/chatbot/app/interview/out/sessions /opt/chatbot/app/interview/out/sessions_hindi
```

## 10. Add it to your existing website

The easiest and safest way is a normal link or button on your website:

```html
<a href="https://chat.example.com" target="_blank" rel="noopener">Talk to our voice assistant</a>
```

- Give the chatbot its **own address** (`chat.example.com`). It does not work inside a folder such as `example.com/chat`.
- Do not put it inside another page (iframe). Browsers often block the microphone, the location and the admin login there.

## 11. Change the questions

**Without code (recommended)**

1. Write a `.txt` file with one question on each line, at most 20. English or Hindi both work.
2. Page → top-right button → **Custom questions** → log in → **Upload questions (.txt)**.
3. Read the Hindi and Bengali versions that the app wrote. Ask a native speaker if you can.
4. Tap **Make active**. Every new custom interview, for every user, now asks these questions.
5. **Use default questions** brings the built-in questions back.

**The built-in questions** are in `interview/fixed_questions.json`. `how_many_to_ask` sets how many are asked (now 5 of 20).

## 12. Settings

Settings are the `Environment=` lines in the service file of step 7. After a change, when nobody is talking:

```bash
sudo systemctl daemon-reload
sudo systemctl restart chatbot
```

| Setting | Meaning |
|---|---|
| `CHATBOT_FIXED_QUESTIONS=1` | Custom mode |
| `CHATBOT_ADMIN_QUESTIONS=1` | The admin can change the questions |
| `CHATBOT_VOICE_SWITCH=1` | Male / Female voice |
| `CHATBOT_LOCATION_REQUIRED=1` | Nobody can record without allowing location |
| `CHATBOT_LOCATION=1` | Softer rule: ask for the location, but people may say no. Use it **instead of** the line above |
| `CHATBOT_LOCATION_ZIP=1` | Puts the location into the downloads. **Leave it out:** downloads have no login |
| `CHATBOT_SAVE_CONVERSATION=0` | Save only the person's voice. `1` also saves person and bot together (more disk space) |
| `CHATBOT_SILENCE_MS=2000` | The bot answers after 2 seconds of silence |
| `CHATBOT_HARD_CAP_S=1200` | A conversation ends after 20 minutes |
| `CHATBOT_MAX_PER_KEY=4` | People at the same time for each Gemini key |

To switch a feature off, delete its line. All other settings: `docs/Chatbot_Engineering_Guide.tex`.

**More people at the same time:** add more keys to `.env`, each from a **different Google project**:

```
GEMINI_API_KEY=first-key
GEMINI_API_KEY_2=second-key
```

## 13. Everyday commands

| I want to | Command |
|---|---|
| see if it runs | `sudo systemctl status chatbot` |
| see how many people talk now | `curl http://127.0.0.1:7861/api/load` (`"live"`) |
| restart it (ends conversations that are running) | `sudo systemctl restart chatbot` |
| stop it | `sudo systemctl stop chatbot` |
| read its messages | `sudo journalctl -u chatbot -n 50` |
| see the free disk space | `df -h` |

## 14. Backup

Two things cannot be replaced: the folder `interview/out/` (recordings, admin account, questions) and the file `.env` (the key).

```bash
sudo tar czf /root/chatbot-backup-$(date +%F).tar.gz -C /opt/chatbot/app interview/out .env
```

Copy the backup to another safe computer. It holds people's voices and your key, so protect it. Do this regularly, and always before an update.

**Bring a backup back** (replace the date; this overwrites files with the same name):

```bash
sudo systemctl stop chatbot
sudo tar xzf /root/chatbot-backup-2026-12-24.tar.gz -C /opt/chatbot/app
sudo systemctl start chatbot
```

## 15. Update to a new version, or go back

1. Make a backup (step 14).
2. Write down the version you have now:

   ```bash
   sudo -u chatbot git -C /opt/chatbot/app log -1 --format=%h
   ```

3. When nobody is talking:

   ```bash
   sudo -u chatbot git -C /opt/chatbot/app pull
   sudo -u chatbot /opt/chatbot/app/.venv/bin/pip install -r /opt/chatbot/app/interview/requirements.txt
   sudo systemctl restart chatbot
   ```

4. Make one short test conversation.

Recordings, the admin account and the active questions stay.

**Go back:** replace `abc1234` with the version you wrote down.

```bash
sudo -u chatbot git -C /opt/chatbot/app checkout abc1234
sudo systemctl restart chatbot
```

Before the next update, run `sudo -u chatbot git -C /opt/chatbot/app checkout main`.

> **Never** delete `interview/out/` or `.env`, and **never** run `git clean -x`. That would delete the recordings, the key and the admin account.

## 16. If something does not work

First read the messages: `sudo journalctl -u chatbot -n 50`

| Problem | What to do |
|---|---|
| The page does not open | Is the app running (step 13)? Are ports 80 and 443 open? Does `ping chat.example.com` show your server? Then read `sudo journalctl -u caddy -n 50` |
| Page says "502" | The app is not running: `sudo systemctl restart chatbot`, then read its messages |
| Certificate warning | The web address does not point to the server yet, or port 80 is closed. Wait, then `sudo systemctl restart caddy` |
| The microphone does not work | The address must begin with `https://`. Allow the microphone in the browser |
| "Could not connect" at Start | The key in `.env` is wrong or missing, or Google's limit is reached. Try again later or use a paid plan |
| "All lines are busy" | Too many people at once: wait, or add a key (step 12) |
| "To proceed, you need to allow location" again and again | Location is blocked in the browser. Follow the steps on the page, then reload it. Also switch on the phone's own location |
| The admin tab is missing | Both `CHATBOT_FIXED_QUESTIONS=1` and `CHATBOT_ADMIN_QUESTIONS=1` must be in the service file. Restart |
| The admin login fails | Create the account again (step 6). The login works only over https |
| `ffmpeg` not found | `sudo apt install ffmpeg` |
| Permission denied in `interview/out` | `sudo chown -R chatbot:chatbot /opt/chatbot/app` |

## 17. Before real people use it

- [ ] **Permission.** Voices, words and locations are personal data. Tell people what you save and why, and get their consent. Check the rules
      of your organisation and your country.
- [ ] **Downloads have no login.** Anyone who has the ID of a recording can download it. Leave `CHATBOT_LOCATION_ZIP` off.
- [ ] **Sharing.** Before you give a recording folder to somebody, delete `location.json` from the copy.
- [ ] **Backup** works (step 14), and you tried to open one.
- [ ] **Real test** with a few people and phones. Not tested yet: real phones, Safari, noisy places, many people at once, and interviews over
      15 minutes.
- [ ] **Language.** A native speaker has read the Hindi and Bengali questions and messages.
