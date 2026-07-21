#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIRECTORY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/environment.sh
source "$SCRIPT_DIRECTORY/lib/environment.sh"

load_deep_liquidity_environment
deep_liquidity_compose down --volumes
"$SCRIPT_DIRECTORY/dev-up.sh"

printf 'Local PostgreSQL and Redis volumes were recreated.\n'

