# GitHub Profile Studio

A self-contained GitHub profile dashboard with contribution history, customizable SVG graphics, and native light and dark mode. Designed in the Infinitum Form visual style without a logo or external image service.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/banner-dark.svg">
  <img src="./assets/banner-light.svg" alt="Example profile banner" width="100%">
</picture>

## Quick start

1. Create or open the public repository named after your personal GitHub username (`USERNAME/USERNAME`). See [GitHub's profile README setup](https://docs.github.com/en/account-and-profile/how-tos/profile-customization/managing-your-profile-readme).
2. From the project ZIP, copy `assets/`, `templates/`, `scripts/`, `tests/`, `config.json`, and `.github/workflows/profile-metrics.yml` to the same paths in your profile repository. Merge the copied files into existing directories and review any filename collisions. Copy `.github/workflows/tests.yml` if you want standalone CI. Include the project's [MIT notice](LICENSE) with the copied files. If your repository already has a license, keep the MIT notice in a separate file.
3. Edit `config.json` with your display text and three stack groups. Each group has a label and two lines. Use an empty string for an unused second line. Leave `include_private` set to `false` to use the built-in repository token.
4. Paste the sections you want from [PROFILE.md](PROFILE.md) into your existing root `README.md`. Keep the relative `./assets/` paths for both themes.
5. Commit and push your setup to the default branch. Enable GitHub Actions if needed, then select **Actions → Update profile metrics → Run workflow** and choose the default branch. Repository rules must allow the workflow's `GITHUB_TOKEN` to write its SVG commit to that branch.

The checked-in activity graphics display a pending message until the first successful run. The workflow is scheduled approximately every six hours on the default branch of the public profile repository. GitHub can delay scheduled runs or disable them after 60 days of repository inactivity. [GitHub Actions schedule reference](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

## Private contribution mode (optional)

To include private contributions GitHub makes available to your account, create a classic personal access token with **only `read:user`** selected and a short expiration. Save it as an Actions repository secret named `PROFILE_METRICS_TOKEN`, set `include_private` to `true` in `config.json` on your default branch, and rerun the workflow. The token must belong to the profile owner. GitHub must confirm the exact scope in its API response for the run to proceed.

Keep credentials in Actions secrets or in your local environment. The PAT authenticates GraphQL queries in private mode. The temporary repository `GITHUB_TOKEN` authenticates default-mode queries and pushes the generated SVGs in both modes. A missing, invalid, or unverifiable private token stops the run.

## What the metrics show

The activity card uses 365 UTC calendar dates including the current partial day. History is grouped by UTC calendar year from account creation, with the current year counted through the time of the run. The lifetime figure sums those yearly GitHub calendar totals. The public repository count includes public repositories owned by your account that the token can see.

GitHub's contribution rules, profile settings, token access, and organization restrictions determine which activity is available. Default mode can show anonymized restricted counts when the profile owner shares them. The separate restricted figure is informational and is never added to the calendar total. The generated activity cards contain aggregate numbers and dates. Daily and yearly history can reveal work patterns and earlier graphics remain in public Git history. [GitHub GraphQL user reference](https://docs.github.com/en/graphql/reference/users) · [Security notes](SECURITY.md)

## Local use

Python 3.10+ and the standard library are sufficient. Run `python scripts/update_metrics.py --static-only` to generate the banner and stack without credentials or network requests. For live metrics, set `GITHUB_TOKEN` for default mode or `PROFILE_METRICS_TOKEN` for private mode in your environment, then run `python scripts/update_metrics.py --login YOUR_USERNAME`. Keep secrets out of shell history.

Run `python -m unittest discover -s tests -v` for offline tests. The generator validates all SVGs before replacement. An API error or incomplete calendar stops the workflow before it commits new graphics. If the push fails, check the Actions log for repository rules or intervening commits on the default branch and rerun after resolving the cause.

## Design

The default design uses the original Infinitum Form palette (#07BAB9 and #203B4E), diagonal banner geometry, restrained typography, adaptive SVGs, an annual activity calendar and a year-by-year bar chart. Display content is configurable; the palette is intentionally fixed in this first version.

## Status

The v1.0.0 release candidate uses synthetic fixtures for offline tests. See the [release checklist](RELEASE.md) for the remaining live checks and [changelog](CHANGELOG.md) for release notes.
