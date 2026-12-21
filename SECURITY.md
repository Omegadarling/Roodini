# Security policy

## Supported versions

Security fixes apply to the current Roodini source for PhotoCraft and GIMP 3.


## Reporting a vulnerability

Please report security problems privately through GitHub's private
vulnerability reporting: open the repository's **Security** tab and choose
**Report a vulnerability**. Do not open a public issue or pull request for it.

Include what you found, how to reproduce it, the affected Roodini version
or commit, your operating system and the PhotoCraft or GIMP version.
Keep API keys, tokens, `keys.json` and `config.json` out of the report.
If a key was exposed, revoke it with the provider first. For Hugging Face,
use [Access Tokens](https://huggingface.co/settings/tokens). **Forget** only
removes the saved copy from Roodini's key store.

What the plug-in trusts, what it validates and where it stores data is
described in [docs/security.md](docs/security.md). That includes the live model
search (Hugging Face and Civitai, `hub-cache.json`, `hub-selected.json`) and the
checksum policy for models that publish no SHA-256.
