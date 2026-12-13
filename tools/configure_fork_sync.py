"""Store a fine-grained GitHub token for automatic fork synchronization."""

from __future__ import annotations

import getpass

import requests
import win32cred

CREDENTIAL_TARGET = "ok-Onmyoji/forksync"


def main() -> None:
    print("Create a Fine-grained token for Diffelentor/ok-Onmyoji.")
    print("Required repository permission: Actions = Read and write.")
    print("The token is stored only in Windows Credential Manager.")
    token = getpass.getpass("GitHub token (input is hidden): ").strip()
    if not token:
        raise SystemExit("No token entered.")

    response = requests.get(
        "https://api.github.com/repos/Diffelentor/ok-Onmyoji/actions/workflows",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "ok-Onmyoji-fork-sync-setup",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=15,
    )
    if response.status_code != 200:
        raise SystemExit(
            f"Token validation failed with HTTP {response.status_code}: "
            f"{response.text[:300]}"
        )

    win32cred.CredWrite(
        {
            "TargetName": CREDENTIAL_TARGET,
            "Type": win32cred.CRED_TYPE_GENERIC,
            "UserName": "Diffelentor",
            "CredentialBlob": token.encode("utf-8"),
            "Comment": "ok-Onmyoji upstream synchronization",
            "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
        },
        0,
    )
    print("Saved. Restart ok-Onmyoji; automatic fork synchronization is now enabled.")


if __name__ == "__main__":
    main()
