# Community

Prismarium's community lives on GitHub and uses its free features. This page says where to go, and which of those
features are switched on for the repository.

## Where to go

| I want to… | Go to |
|---|---|
| Ask a question or get help | [Discussions](https://github.com/Prismarium/prismarium-server/discussions), category **Q&A** |
| Suggest an idea | Discussions, category **Ideas** |
| Show something I built with Prismarium | Discussions, category **Show and tell** |
| Report a bug or request a feature | [Issues](https://github.com/Prismarium/prismarium-server/issues) |
| Report a security problem | [Report a vulnerability](https://github.com/Prismarium/prismarium-server/security/advisories/new). Do not open a public issue |
| Contribute code or documentation | [CONTRIBUTING.md](../../CONTRIBUTING.md) |
| Bring Prismarium to another platform | the [platform table](setup/README.md#platforms), then open a discussion |

Prismarium publishes no email address. All communication, including private reports, goes through GitHub.

## What is enabled on the repository

| Feature | State | What it gives the community |
|---|---|---|
| Issues | on | Bug reports and feature requests. Labels: `bug`, `enhancement`, `documentation`, `question`, `good first issue`, `help wanted`, `duplicate`, `invalid`, `wontfix` |
| Discussions | on | Six categories: Announcements (maintainer updates), General, Ideas, Polls, Q&A (answers can be marked), Show and tell |
| Private vulnerability reporting | on | A private channel to the maintainer for security reports, with no email address needed |
| Secret scanning and push protection | on | GitHub alerts on, and blocks pushes of, known credential patterns |
| Sponsor button | on | Links to the maintainer's GitHub Sponsors page, from `.github/FUNDING.yml` |
| Projects | on | Available for a roadmap board; none has been created yet |
| Repository description and topics | set | Makes the repository findable: `zotero`, `knowledge-graph`, `llm`, `rag`, `ollama`, `markdown`, `research-tools` |
| Ruleset on `main` | on | Every change goes through a pull request; commits must be signed and verified; history stays linear; force-pushes and deletion are blocked. No approving review or status check is required, and there are no bypass actors |
| Community profile files | present | Code of Conduct, contributing guide, license, README and security policy are all recognized by GitHub |

## What is not enabled

- Issue forms and a pull request template. GitHub's community checklist lists these as missing.
- Dependabot security updates, Dependabot version updates, and code scanning (CodeQL).
- Automated checks on pull requests. The only workflow builds the container image after a merge to `main`.
- GitHub's built-in Wiki tab, which is switched off: the documentation lives in the repository, under `docs/`.
- A GitHub Pages site.
- Releases and tags. There are none yet.

## Checking these settings

The state above was read through the GitHub API. To see it again:

```bash
gh repo view Prismarium/prismarium-server --json hasDiscussionsEnabled,hasWikiEnabled,hasProjectsEnabled,description,repositoryTopics
gh api repos/Prismarium/prismarium-server/private-vulnerability-reporting
gh api repos/Prismarium/prismarium-server --jq '.security_and_analysis | map_values(.status)'
gh api repos/Prismarium/prismarium-server/community/profile --jq '{health: .health_percentage, files: .files | map_values(. != null)}'
```
