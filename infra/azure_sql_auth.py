"""Acquire an Azure SQL token from the locally signed-in Azure CLI."""

import json
import os
import subprocess

from azure.core.credentials import AccessToken


class CliCredential:
    def get_token(self, *scopes, **kwargs):
        portable = os.environ.get("FINBANK_AZ_PYTHON")
        cli = [portable, "-IBm", "azure.cli"] if portable else ["az.cmd" if os.name == "nt" else "az"]
        result = json.loads(subprocess.check_output(
            cli + ["account", "get-access-token", "--resource", "https://database.windows.net/",
                   "--output", "json", "--only-show-errors"], text=True,
        ))
        return AccessToken(result["accessToken"], int(result["expires_on"]))
