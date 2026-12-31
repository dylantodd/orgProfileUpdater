# orgProfileUpdater

Give each GitHub organization its own activity display. One GitHub Actions job reads project activity, draws the numbers into the existing design and publishes only changed profile files.

![Fictional two-week example of 48 commits, 18 public and 30 private.](docs/example.svg)

*Illustrative artwork with fictional data. Each block represents one commit. The default layout produces the Markdown summary below.*

**48 commits** · **13 active days** · **6 repositories**  
<sub>Public and private project activity through March 14, 2026.</sub>

## Add a profile

Put these two lines where the summary belongs in the organization's public `.github/profile/README.md`.

```html
<!-- org-stats:start -->
<!-- org-stats:end -->
```

Keep the space between them reserved for generated text. Authorize the two GitHub Apps for that organization and add its login and numeric GitHub ID to the private target list. You can onboard organizations one at a time. New project repositories join automatically when the reader has access to all repositories.

[Set up GitHub Actions](docs/setup.md) · [Review permissions and data handling](docs/setup.md#what-becomes-public) · [Add or pause an organization](docs/setup.md#add-or-pause-an-organization)

## From activity to artwork

| Stage | Behavior |
| --- | --- |
| Read | Scan project default branches through the previous complete day in Central time. Count each commit SHA once per organization. |
| Render | Update Markdown or refill an approved SVG design. Keep links, editorial copy, hero art and other files in place. |
| Check | Validate the scope, SVG structure and accessibility labels. Render twice to catch unstable output. |
| Publish | Use a short-lived token limited to the target profile repository. Commit all changed files together only if the branch head is still the one we read. |

The reader includes private work, merged commits and automated project commits. It excludes `.github` and `.github-private`, so profile refreshes never count themselves. Empty repositories have no contribution until their first qualifying commit. This measures project activity across contributors, which differs from an individual's GitHub contribution calendar.

The schedule runs Monday, Wednesday and Friday at 6:17 a.m. in America/Chicago after activation. Manual runs default to read-only. The schedule can skip history scans using an inventory fingerprint in the last published commit. Reporting period changes, deferred activity and manual runs trigger fresh checks. A quiet day leaves the previous snapshot visible.

## Design support

The standard layout works with any opted-in Markdown profile. The other nine layouts support particular existing templates, including a film contact sheet, language dot charts, a wave strip, quarterly bars and compact mobile variants. Their original artwork stays in each organization's own repository. A custom design needs matching rendering code and, for graphics, a pinned original commit. Selecting an arbitrary layout will not generate a new brand identity.

## Test locally

On Linux with Python 3.12, OpenSSL and the system time zone database, run the offline suite without credentials or package installation.

```sh
python3 -B -m unittest discover -v
```

The optional full-design test uses an external `TEST_TEMPLATES` directory with a folder per layout containing its README and original assets. Public CI uses synthetic fixtures. Profile credentials are confined to the separate refresh workflow.

Code is licensed under [MIT](LICENSE). Converted glyph outlines retain their [original licenses](GLYPH-LICENSES.txt). Each profile owner retains their own content and artwork.
