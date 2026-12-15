#!/usr/bin/env bash
# Find a class, interface, or function in vendor/ or node_modules/
# Usage: find_class.sh <name> <php|js> [directory]

set -euo pipefail

NAME="$1"
LANG="${2:-php}"
BASE_DIR="${3:-.}"

case "$LANG" in
    php)
        # Search in vendor directory for PHP classes/interfaces/traits
        find "$BASE_DIR/vendor" -type f -name "*.php" -print0 2>/dev/null \
            | xargs -0 grep -l "\(class\|interface\|trait\) $NAME" 2>/dev/null \
            || echo "No PHP class/interface/trait named '$NAME' found in vendor/"
        ;;
    js|ts)
        # Search in node_modules for JS/TS exports
        find "$BASE_DIR/node_modules" -type f \( -name "*.js" -o -name "*.ts" \) -print0 2>/dev/null \
            | xargs -0 grep -l "export.*\(class\|function\|const\) $NAME" 2>/dev/null \
            || echo "No JS/TS export named '$NAME' found in node_modules/"
        ;;
    *)
        echo "Unsupported language: $LANG (use 'php' or 'js')"
        exit 1
        ;;
esac
