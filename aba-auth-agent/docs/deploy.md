# Putting Lumen on AWS

```
Browser ──https──> nginx ──> Lumen (one process) ──https──> Claude API
                               │
                             SQLite on an encrypted disk ──nightly──> encrypted S3 bucket
```

One small EC2 server. Expect roughly $20 a month from AWS (server about $12, public address about $4, disk about $2.50, backups and stored secrets under $1), plus Claude usage. Check the current prices for your region.

**Do not use Lightsail.** An earlier version of this guide did. Lightsail is not on [AWS's list of HIPAA-eligible services](https://aws.amazon.com/compliance/hipaa-eligible-services-reference/), so the AWS agreement doesn't cover client data there. The services that hold client data here (EC2, EBS, S3) are on it, and so are Systems Manager, CloudFormation and KMS.

## 1. Agreements, before any real client data

1. **AWS.** Secure the account first: turn on MFA for the root user. Then open [AWS Artifact](https://console.aws.amazon.com/artifact/) → **Agreements** → **Account agreements**, select the Business Associate Addendum, download and read it, and choose **Accept agreement**.
2. **Anthropic.** Make a separate organization in the Claude Console for Lumen. HIPAA readiness covers a whole organization and [can't be turned off](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention#hipaa-readiness). An admin opens [Data privacy](https://platform.claude.com/data-controls/privacy) and follows the **HIPAA compliance** card; without the card, contact [sales](https://claude.com/contact-sales). It can take an hour to apply. Then create an API key **in that organization**.

What Lumen sends (Messages API, inline PDFs, prompt caching, thinking, effort) is all marked HIPAA eligible there. Check that table again before adding another API feature. Client data must not go through the Claude Console, claude.ai or Claude Code under this agreement.

## 2. Create everything, once (about 10 minutes, the owner does this)

1. Sign in to the [AWS console](https://console.aws.amazon.com/) as yourself and pick **US West (Oregon)** at the top right. The template also works in N. California, Ohio and N. Virginia.
2. Open **CloudFormation** → **Create stack** → **With new resources**, and upload [`deploy/aws.yaml`](../deploy/aws.yaml).
3. Name the stack `lumen`. Paste the Anthropic API key, and make up a password for `lumen-operator` in your password manager. Neither is shown again. Leave the rest.
4. Tick the box about IAM resources and create it. It uses the region's default VPC.
5. When it says **CREATE_COMPLETE**, open **Outputs**. At your domain provider, add an **A record** (for example `app.yourpractice.com`) pointing to `ServerAddress`.

The template makes an encrypted server with only ports 80 and 443 open, a private encrypted backup bucket the server can add to but not delete from, and `lumen-operator`, the limited sign-in Claude works through.

### What `lumen-operator` can do

| Can | Can't |
|---|---|
| See the state of the server and this stack, including why a deployment failed | Open a terminal on the server |
| Run five fixed commands: `lumen-install`, `lumen-update`, `lumen-status`, `lumen-errors`, `lumen-users` | Run anything else on the server |
| Read errors with the client data left out (below) | Read the raw logs |
| Restart the server | Read client data, backups, the API key or temporary passwords |
| Prepare a change to this stack | Carry it out. The owner reviews it and chooses **Execute change set** |

The commands run what is on the repository's `main` branch, so merging a pull request is the owner's approval of code that will run on the server. Anyone who can change `main` can change what runs, so protect that GitHub account with two-step sign-in too.

These limits matter because Claude Code isn't covered by Anthropic's agreement: client data must never appear in its output. Don't widen them, and don't paste raw server logs into a chat.

### What Claude sees when something fails

- **Deployments:** the stack's events, and the end of the output of `lumen-install` and `lumen-update`, as they are. Neither handles client data. If the very first stack creation fails, `lumen-operator` doesn't exist yet, so the owner copies the reason from the **Events** tab.
- **Running errors** (`lumen-errors`): when it happened, the kind of error, the files and line numbers it passed through, and which step was running, such as `import: read`. For Claude API errors, also the status, error type and request ID. For a few other kinds, a detail that can't hold client data, such as `database is locked`.
- **Never:** the error's message, since it can quote a report, or names, record ids, file names, addresses, or anything typed or uploaded.

Lines are kept only if they match a known safe form; everything else is dropped. `api/errors.py` and `deploy/safe_errors.py` do this on the server, before anything leaves it. Now and then an error will need its message to be understood. Then the owner reads it (see below) and describes it without client details.

## 3. Install Lumen (Claude does this)

On the owner's Mac, with [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) 2.32 or newer:

```bash
aws login --profile lumen --region us-west-2
```

A browser opens. The owner signs in there as an **IAM user**: the `Account` number from Outputs, `lumen-operator`, and its password. If the browser is already signed in to AWS as the owner, don't pick that session. No keys are created, and the sign-in ends within 12 hours. `aws sts get-caller-identity --profile lumen` must end in `user/lumen-operator`.

```bash
aws ssm send-command --profile lumen --instance-ids <ServerId> --document-name lumen-install \
    --parameters Domain=app.yourpractice.com,Email=you@yourpractice.com
aws ssm get-command-invocation --profile lumen --instance-id <ServerId> --command-id <id>
```

The first run stops and prints a key. Add it to the GitHub repository under **Settings → Deploy keys**, without write access, and run it again. The domain must point at the server by then. Running it again after any failure is safe.

Then add the first person with `lumen-users` (`Action=add-user,Username=…,Name=…,Role=admin`). The owner picks up the temporary password from the `TemporaryPassword` link in Outputs, signed in as themselves, and chooses their own password and links a phone at the first sign-in.

## 4. Check before using real data

- [ ] Both agreements are accepted, and the API key is from the HIPAA-ready organization
- [ ] Signing in asks for a phone code, and **Activity log** shows it
- [ ] A sample report from `samples/files/` imports, generates and exports
- [ ] `lumen-status` with `BackUpNow=yes` says the last backup was a `success`
- [ ] A restore works (below). Do this once now, while the data is only samples
- [ ] CloudTrail has a trail (CloudTrail → **Create trail**), which keeps a record of actions in the AWS account
- [ ] The repository is private
- [ ] You have a written risk assessment and policies (who gets access, what to do in a breach, how often the activity log is reviewed). HIPAA requires these, and no hosting setup provides them

## Running it

| To | Send |
|---|---|
| Check health | `lumen-status` |
| Back up now, then check health | `lumen-status` with `BackUpNow=yes` |
| See recent errors, without client data | `lumen-errors`, with `Hours` (24 unless given) |
| Install the latest version (backs up first) | `lumen-update` |
| Add, remove or reset people | `lumen-users` with `Action`, `Username`, `Name`, `Role` |
| Change the server itself | Edit `deploy/aws.yaml` in a pull request, then `aws cloudformation create-change-set`; the owner executes it |
| Replace the API key | The owner edits the secret in Secrets Manager (`ApiKey` in Outputs), then `lumen-update` |

The owner can also open a terminal with the `Connect` link in Outputs. `journalctl -u lumen -n 50` shows the full errors, which can quote client data, so read them there and don't paste them elsewhere.

Updates are sent on purpose rather than deployed on every push, because an update stops any import that is running.

Ubuntu's security updates install themselves, restarting the server at 10:00 UTC when needed. Nothing sends an alert if a backup fails or the site goes down, so check `lumen-status` weekly.

### Restoring

The owner does this from the `Connect` terminal, with `sudo`:

```bash
/opt/lumen/aba-auth-agent/deploy/restore.sh                               # list the newest backups
/opt/lumen/aba-auth-agent/deploy/restore.sh lumen-20270101T090000Z.tar.gz # put one back
```

Backups run nightly at 09:00 UTC and are kept for 90 days, so at worst a day of work is lost. The data that was replaced stays in `/var/lib/lumen/before-restore-…`.

If the whole server is lost, the owner turns off termination protection and terminates it in EC2 (its disk stays), and deletes the `lumen` stack (the backup bucket stays). Then repeat steps 2 and 3, copy the old backup into the new bucket's `backups/` folder in the S3 console, and restore it.

## Growing

This suits one practice with a few BCBAs. Everyone signed in sees every client. More than one practice, or limiting staff to their own clients, needs changes in the app first, as does more than one server (SQLite and the in-memory jobs assume one).
