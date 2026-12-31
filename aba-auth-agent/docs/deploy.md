# Putting Lumen on AWS

```
Browser ──https──> nginx ──> Lumen (one process) ──https──> Claude API
                               │
                             SQLite on an encrypted disk ──nightly──> encrypted S3 bucket
```

One small EC2 server. Expect roughly $20 a month from AWS (server about $12, public address about $4, disk about $2.50, backups cents), plus Claude usage. Check the current prices for your region.

**Do not use Lightsail.** An earlier version of this guide did. Lightsail is not on [AWS's list of HIPAA-eligible services](https://aws.amazon.com/compliance/hipaa-eligible-services-reference/), so the AWS agreement doesn't cover client data there. Everything below (EC2, EBS, S3, Systems Manager, CloudFormation, KMS) is on it.

## 1. Agreements, before any real client data

1. **AWS.** Secure the account first: turn on MFA for the root user. Then open [AWS Artifact](https://console.aws.amazon.com/artifact/) → **Agreements** → **Account agreements**, select the Business Associate Addendum, download and read it, and choose **Accept agreement**.
2. **Anthropic.** Make a separate organization in the Claude Console for Lumen. HIPAA readiness covers a whole organization and [can't be turned off](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention#hipaa-readiness). An admin opens [Data privacy](https://platform.claude.com/data-controls/privacy) and follows the **HIPAA compliance** card; without the card, contact [sales](https://claude.com/contact-sales). It can take an hour to apply. Then create an API key **in that organization**.

What Lumen sends (Messages API, inline PDFs, prompt caching, thinking, effort) is all marked HIPAA eligible there. Check that table again before adding another API feature. Client data must not go through the Claude Console, claude.ai or Claude Code under this agreement.

## 2. Make the server (about 10 minutes)

1. Sign in to the [AWS console](https://console.aws.amazon.com/) and pick a region at the top right, such as **US West (Oregon)**.
2. Open **CloudFormation** → **Create stack** → **With new resources**. Choose **Upload a template file** and pick [`deploy/aws.yaml`](../deploy/aws.yaml).
3. Name the stack `lumen`, leave the settings as they are, tick the box about IAM resources, and create it. It uses the region's default VPC.
4. When it says **CREATE_COMPLETE**, open the **Outputs** tab. At your domain provider, add an **A record** (for example `app.yourpractice.com`) pointing to `ServerAddress`.

The template gives you an encrypted disk, a fixed address, only ports 80 and 443 open, and a private encrypted backup bucket the server can add to but not delete from. There is no SSH; you connect through your AWS sign-in.

Don't update this stack to change the server later. A new Ubuntu image would mean a new server; the template blocks that from deleting the old one, but the update will fail.

## 3. Install Lumen (about 10 minutes)

Open the `Connect` link from the Outputs tab (Session Manager; allow a few minutes after the server starts). Then:

```bash
sudo -i
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 && cat ~/.ssh/id_ed25519.pub
```

Copy the line it prints into the GitHub repository under **Settings → Deploy keys → Add deploy key**. Leave write access off. Then:

```bash
git clone git@github.com:calanzer/Lumen_II.git /opt/lumen
/opt/lumen/aba-auth-agent/deploy/install.sh app.yourpractice.com you@yourpractice.com
```

GitHub's key fingerprints are [published here](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints); compare before answering `yes`. The script asks for the Anthropic API key. The domain must already point at the server, because the certificate is issued at the end. If a step fails, fix it and run the script again.

Add yourself, then sign in at your domain with the temporary password. You'll choose your own password and link your phone.

```bash
lumen-users add-user yourname --name "Your Name" --role admin
```

## 4. Check before using real data

- [ ] Both agreements are accepted, and the API key is from the HIPAA-ready organization
- [ ] Signing in asks for a phone code, and **Activity log** shows it
- [ ] A sample report from `samples/files/` imports, generates and exports
- [ ] `systemctl start lumen-backup && journalctl -u lumen-backup -n 3` says "Backed up to s3://…"
- [ ] A restore works (below). Do this once now, while the data is only samples
- [ ] CloudTrail has a trail (CloudTrail → **Create trail**), which keeps a record of actions in the AWS account
- [ ] The repository is private
- [ ] You have a written risk assessment and policies (who gets access, what to do in a breach, how often the activity log is reviewed). HIPAA requires these, and no hosting setup provides them

## Running it

Connect as in step 3 and run these with `sudo`.

| To | Run |
|---|---|
| Install the latest version (backs up first) | `/opt/lumen/aba-auth-agent/deploy/update.sh` |
| Add someone, each person with their own account | `lumen-users add-user jane --name "Jane Doe"` |
| Handle a lost phone or forgotten password | `lumen-users reset-phone jane`, `lumen-users reset-password jane` |
| Remove someone, the day they leave | `lumen-users remove-user jane` |
| See why something failed | `journalctl -u lumen -n 50` |
| Check that backups ran | `systemctl status lumen-backup`, or `restore.sh` below |
| Replace the API key | edit `/etc/lumen/lumen.env`, then `systemctl restart lumen` |

Updates are a command rather than an automatic deploy on every push. Automatic deploys would put a key to a server with client data inside GitHub, and would restart Lumen in the middle of someone's import.

Ubuntu's security updates install themselves, restarting the server at 10:00 UTC when needed. Nothing sends an alert if a backup fails or the site goes down, so check weekly.

### Restoring

```bash
/opt/lumen/aba-auth-agent/deploy/restore.sh                               # list the newest backups
/opt/lumen/aba-auth-agent/deploy/restore.sh lumen-20270101T090000Z.tar.gz # put one back
```

Backups run nightly at 09:00 UTC and are kept for 90 days, so at worst a day of work is lost. The data that was replaced stays in `/var/lib/lumen/before-restore-…`.

If the whole server is lost, do steps 2 and 3 again under a new stack name, copy the old backup into the new bucket's `backups/` folder in the S3 console, and restore it.

## Growing

This suits one practice with a few BCBAs. Everyone signed in sees every client. More than one practice, or limiting staff to their own clients, needs changes in the app first, as does more than one server (SQLite and the in-memory jobs assume one).
