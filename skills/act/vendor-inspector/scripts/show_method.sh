#!/usr/bin/env bash
# Show a specific method from a file with context (for large files)
# Usage: show_method.sh <file_path> <method_name>

set -euo pipefail

FILE="$1"
METHOD="$2"

if [[ ! -f "$FILE" ]]; then
    echo "Error: File not found: $FILE"
    exit 1
fi

# Detect language from extension
EXT="${FILE##*.}"

case "$EXT" in
    php)
        # Find PHP method and show it with 3 lines before and 20 after
        grep -B 3 -A 20 "function $METHOD" "$FILE" || echo "Method '$METHOD' not found in $FILE"
        ;;
    js|ts)
        # Find JS/TS method and show it with 3 lines before and 20 after
        grep -B 3 -A 20 "\b$METHOD\s*(" "$FILE" || echo "Method '$METHOD' not found in $FILE"
        ;;
    *)
        echo "Unsupported file type: $EXT"
        exit 1
        ;;
esac
