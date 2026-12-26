# Feather catalog converter

An unofficial, configurable converter for IPAUniverse's publicly served catalog, designed for Feather. It only includes apps you explicitly approve and have permission to distribute or link as a source. No IPA files are hosted or downloaded by this project.

## Set up

1. Create a **new public** GitHub repository named `feather-catalog` (or any name). Do not use an existing unrelated app project.
2. Extract this ZIP. Copy **all contents** from the `feather-catalog` folder, including hidden `.github` directory, into the repository root and commit to the `main` branch.
3. Edit `config.json`: set your source name and unique identifier, then add the bundle IDs you are authorized to distribute and the original publisher's approved direct IPA URL prefixes. Example (fictional data, replace it):

   ```json
   {
     "name": "My Feather Catalog",
     "identifier": "org.example.myfeathercatalog",
     "keep_versions": 1,
     "max_groups": 100,
     "approved_apps": {
       "org.example.myapp": {
         "name": "My App",
         "developerName": "Original Publisher",
         "description": "Publisher-approved app.",
         "download_prefixes": ["https://downloads.example.org/releases/"]
       }
     }
   }
   ```

   The prefix must be a specific HTTPS directory ending in a slash, e.g. the app's own official GitHub Releases download directory, not an entire generic hosting service. The default allowlist is empty, on purpose. The workflow will fail until you configure it. Use a valid bundle ID from the app and a matching authorized download prefix present in the catalog.
4. In your GitHub repository, open **Settings → Pages → Build and deployment → Source → GitHub Actions**.
5. Open **Actions → Publish Feather source → Run workflow → main**. Wait until it succeeds. It runs twice daily thereafter and on changes to main. GitHub may delay scheduled jobs; workflows in inactive public repositories may be disabled.
6. In Feather, open Sources, add the following URL (replace the username and repository with your own):

   `https://YOUR-USERNAME.github.io/feather-catalog/source.json`

   You can also find the deployed URL in the GitHub Actions deployment output. This project has not been deployed to your account.

## How duplicates are handled

- Group every catalog record by exact bundle ID, even across different groups.
- Collapse matching numeric versions (including 2.0 vs 2.0.0).
- Put the highest numeric version first, not the most recently posted record. For duplicates of a version, prefer newer dates and then build numbers; break remaining ties deterministically.
- Default `keep_versions: 1` publishes just one release per app. Change it to 3, 5 or any 1–50 to keep old versions nested under the single app entry. Different actual bundle IDs are kept separate.
- Skip unapproved publishers, malformed metadata, non-HTTPS and non-direct-IPA paths. Check the surviving links via HTTP HEAD; skip 404/410 and obvious HTML/JSON/text responses. When a newer version is unavailable, use an older approved release if available.
- Do not publish a new source if any approved bundle lacks a valid release, if the upstream catalog fails, or if a download host denies/limits verification. Previously deployed GitHub Pages content remains unchanged when a new workflow fails.

## Run locally

Requires Python 3.12 (no third-party dependencies).

```sh
python -m unittest discover -s tests -v
python generate.py --source-url https://YOUR-USERNAME.github.io/feather-catalog/source.json
```

Output: `public/source.json`. To test with a local catalog (not shipped), use `--input catalog.json --skip-link-check`. Don't use that flag in production.

## Limitations

- IPAUniverse uses paginated `split_groups/group_N.json` arrays. The program scans up to `max_groups` (100 by default), stopping at an empty group or a 404 after group one. Increase the bound if an older approved app is absent. Large scans may hit site limits; the program does not bypass them.
- No conversion of file-hosting landing pages via scraping, CAPTCHA, or download bypass. Some authorized apps won't be usable directly.
- A successful HEAD check is not proof of IPA integrity, originality, correct bundle ID, or installability; it does not inspect the binary. Only approve trusted original publisher URLs. Some otherwise valid hosts reject HEAD; the job fails safely rather than bypassing that.
- Size is estimated from catalog MB if HEAD does not provide Content-Length. Release dates come from catalog metadata; non-numeric versions are skipped. The legacy fields mirror the newest selected release; modern clients get the optional nested versions.
- The package is tested using synthetic catalog data, not a live Feather installation. GitHub Pages deployment and device installation must be verified after configuring your account.
- This is designed for Feather, not AltStore's additional binary permissions/marketplace validation. No Apple certificate, private key, or credentials belong in the repository.

References: https://faq.altstore.io/developers/make-a-source and https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages
