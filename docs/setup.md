# Set up GitHub Actions

Use one controller repository and two GitHub Apps that you own. Start with one organization if you want to test access first. No access token or private key belongs in this repository, a pull request, a chat or a public run log.

## 1. Protect the workflow

1. Review the code and merge it into `main`. Limit who can edit or merge into that branch, especially the workflows and Python files. Use branch rules and reviews appropriate to your team.
2. In the controller's **Settings → Environments**, create `profile-updates`. Under **Deployment branches and tags**, choose **Selected branches and tags** and allow only the **branch** `main`. Do this before adding any secrets. Leave the schedule off.
3. The refresh job uses that environment and a read-only checkout. Pull request checks use a separate workflow with synthetic data and no environment secrets. Avoid adding any trigger that runs unreviewed code with credentials.

## 2. Register the Apps once

Open [GitHub App settings](https://github.com/settings/apps) under an account you control. Create two uniquely named GitHub Apps. Use your controller repository URL as the homepage. Disable **Active** under Webhook. This job polls GitHub and needs no webhook server, OAuth callback or user login.

For organizations under different accounts, select **Any account** when choosing where each app can be installed. This makes the app registration installable by other accounts. Only organizations on your private allowlist are processed. Do not publish the keys or list the apps on a marketplace.

| App | Repository permissions | Install in each participating organization |
| --- | --- | --- |
| Reader | Contents **Read-only**, Metadata **Read-only**. Pull requests **Read-only** for the events layout. | **All repositories** for automatic discovery. For a restricted set, see below. |
| Writer | Contents **Read and write**, Metadata **Read-only** | **Only select repositories** and check just the public `.github` repository. |

Leave other permissions unset. The reader can access source code by virtue of GitHub's Contents permission. The collector requests commit metadata and, for certain layouts, tree metadata or closed pull requests. It does not download project source files. The writer can change contents throughout the selected repository, so verify its installation scope yourself. The program further limits the writer token to the profile repository ID and the changes to fixed profile paths. The updater needs no permission to change workflows.

For each app, copy the **Client ID** from its settings, generate a private key there, and install it via **Install App**. Keep the downloaded PEM file in secure storage. Never paste it into a message or commit it. Add all five values below as **environment secrets** in `profile-updates`.

| Environment secret | Value |
| --- | --- |
| `READER_CLIENT_ID` | Reader client ID |
| `READER_PRIVATE_KEY` | Entire reader PEM, including the first and last lines |
| `WRITER_CLIENT_ID` | Writer client ID |
| `WRITER_PRIVATE_KEY` | Entire writer PEM |
| `PROFILE_TARGETS` | Private JSON array of the approved organization entries |

The reader and target list suffice for a preview. The two writer secrets are needed before publishing. When rotating keys, replace the corresponding environment secret, validate access and revoke the superseded key.

## 3. Add or pause an organization

Keep an editable private copy of the target list outside Git. The secret editor cannot show you the old value. Here is an illustrative list with a standard organization and another waiting to launch.

```json
[
  {"org": "example-studio", "id": 123456, "minimum": 2},
  {"org": "example-lab", "id": 234567, "enabled": false}
]
```

Find the numeric `id` in `https://api.github.com/orgs/ORG`. To enable a standard profile, add these standalone lines to its public `.github/profile/README.md` and leave only generated text between them.

```html
<!-- org-stats:start -->
<!-- org-stats:end -->
```

Install the reader and writer on that organization, add its entry or set `enabled` to `true`, replace the target secret and run a preview. No change to the controller code or cron schedule is needed. Disabled entries require no installations. Missing standard profiles, unmarked READMEs and new projects without completed history wait for a later run.

| Optional field | Purpose |
| --- | --- |
| `enabled` | Defaults to true. False leaves the profile untouched. |
| `minimum` | Minimum number of projects with qualifying history. Defaults to one. Raise this as coverage grows to detect missing projects. |
| `require_all` | Defaults to true. For a reader installed on selected repositories, set false and include the public `.github` plus all intended projects in its selection. New projects will need to be added manually. |
| `profile_id` | Pin the public `.github` repository by numeric ID. Required for custom designs. A missing pinned profile is treated as an error. |
| `layout` | Defaults to `standard`. Existing designs use `studio-text`, `research`, `waves`, `events`, `records`, `ledger`, `property`, `studio` or `contact-sheet`. |
| `template` | Full 40-character commit SHA containing the original SVGs in that same profile repository. Required for all graphic layouts. |

If you change a managed design, update its renderer and pinned reference together. A previous fingerprint mismatch blocks the refresh. Review the new design before re-establishing its baseline. Unrelated edits to the surrounding README remain intact.

## 4. Preview, then enable

1. From **Actions → Refresh profiles → Run workflow**, choose `main` and leave **Publish changes** unchecked. Run logs show counts and, if blocked, the one-based index of the affected entry in your target list. No writer key is passed to the preview.
2. Check the counts. A failure in one organization leaves the others independent. Resolve blocked entries by checking the selected repositories, layout markers, minimum coverage and branch rules. A changed branch head rejects the commit. Check the target's latest commit before retrying an uncertain write.
3. Stop any previous updater for these profiles. Under **Settings → Secrets and variables → Actions → Variables**, create the **repository variable** `PROFILES_ENABLED` with value `true`. This enables scheduled publication. It must be a repository variable because GitHub evaluates the job condition before entering the environment.
4. To publish immediately, run the workflow manually and check **Publish changes**. Otherwise wait for the next scheduled run. Each changed organization receives one direct commit on its profile default branch. If that branch requires a pull request, the update may be blocked. The updater does not bypass protection.

Remove the variable or change it to `false` to prevent new publications. Cancel an already-running job separately. Preview remains available. GitHub can disable scheduled workflows in a public controller repository after [60 days without activity](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). Updates in other repositories do not count as controller activity. Re-enable it from the controller's Actions tab if needed.

## What becomes public

The target profiles show aggregate activity, which can reveal work volume and timing, especially when an organization has one private project. Some layouts include totals by visibility, language or merged pull requests. Source size shares deduplicate identical blobs and exclude common generated or vendored paths. They may differ from GitHub's language cards.

A public controller exposes its code, workflow history, timing and run summaries. The runner logs totals and entry numbers. It does not print raw errors, repository names, file paths, commit messages, contributor identities or credentials from private projects. No project records are uploaded as artifacts or cached. It may add a one-way change fingerprint to the target commit message to skip unchanged inventories. A manual preview always scans the full history.

Anyone who can land modified workflow or application code on a trusted branch could misuse the environment secrets. Protect that branch, review changes, keep the app scopes narrow and revoke keys if exposed. The license covers the code. GitHub app installations and environment controls govern actual access.

[GitHub App authentication](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/making-authenticated-api-requests-with-a-github-app-in-a-github-actions-workflow) · [Deployment environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) · [GitHub Actions security](https://docs.github.com/en/actions/reference/security/secure-use)
