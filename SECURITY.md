# Security policy

## Supported versions

Security fixes come with the newest version, for PhotoCraft and for GIMP 3.
Roodini for PhotoCraft gets it with **Settings › Updates** (from 0.55 on). Only a new
download renews the Python and Pillow that Roodini brings along.


## Reporting a vulnerability

Please report security problems privately, with GitHub's
[form for that](https://github.com/Omegadarling/Roodini/security/advisories/new).
Do not open a public issue or pull request for it.

Include what you found, how to reproduce it, the affected Roodini version
or commit, your operating system and the PhotoCraft or GIMP version.
Keep API keys, tokens, `keys.json` and `config.json` out of the report.
If a key was exposed, revoke it with the provider first. For Hugging Face,
use [Access Tokens](https://huggingface.co/settings/tokens). **Forget** only
removes the saved copy from Roodini's key store.

For PhotoCraft, [docs/photocraft-design.md](docs/photocraft-design.md) says what
Roodini sends where, what it keeps and how its connection to PhotoCraft is
protected. How it checks a new version of itself is under
[Updates of Roodini for PhotoCraft](docs/security.md#updates-of-roodini-for-photocraft).

For GIMP, what the plug-in trusts, what it validates and where it stores data is
described in [docs/security.md](docs/security.md). That includes the live model
search (Hugging Face and Civitai, `hub-cache.json`, `hub-selected.json`) and the
checksum policy for models that publish no SHA-256.
