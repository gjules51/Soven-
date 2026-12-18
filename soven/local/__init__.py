"""
SOVEN local-first publishing (runs on your own Mac).

    python -m soven.local status                       which credentials are in Keychain
    python -m soven.local set NAME                     store an API key (hidden prompt)
    python -m soven.local connect youtube --channel lost-sheep --access publishing
    python -m soven.local connect tiktok
    python -m soven.local preflight                    every credential each channel needs is in Keychain
    python -m soven.local verify                       sign in to every destination, post nothing
    python -m soven.local test-publish youtube --channel averageklips
    python -m soven.local test-publish tiktok
    python -m soven.local run daily-content [--build]  the same steps the GitHub workflow ran
    python -m soven.local launchd install|uninstall|status

Credentials live only in the macOS Keychain (service "SOVEN"). Each job
gets exactly the credentials its old GitHub workflow step got, for that
run only; nothing secret is written to disk, logs or GitHub.
See docs/local-publishing.md.
"""
