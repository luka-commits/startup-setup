#!/bin/bash
# Export a local offer HTML to PDF using installed Chrome. No downloading.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 ]]; then
  echo "Usage: $0 <input.html> [output.pdf]" >&2
  exit 1
fi
INPUT="$1"
OUTPUT="${2:-${INPUT%.html}.pdf}"
CHROME="${CHROME_BIN:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
[[ -f "$INPUT" ]] || { echo "Error: input not found: $INPUT" >&2; exit 1; }
[[ -x "$CHROME" ]] || { echo "Error: Chrome not found; set CHROME_BIN" >&2; exit 1; }
INPUT_ABS="$(cd "$(dirname "$INPUT")" && pwd)/$(basename "$INPUT")"
OUTPUT_ABS="$(cd "$(dirname "$OUTPUT")" && pwd)/$(basename "$OUTPUT")"
PROFILE="$(mktemp -d "$(dirname "$OUTPUT_ABS")/.offer-chrome.XXXXXX")"
TEMP_PDF="$PROFILE/output.pdf"
trap 'rm -rf "$PROFILE"' EXIT
"$CHROME" --headless --disable-gpu --disable-background-networking \
  --host-resolver-rules="MAP * ~NOTFOUND" --user-data-dir="$PROFILE" \
  --print-to-pdf="$TEMP_PDF" --no-pdf-header-footer \
  --run-all-compositor-stages-before-draw "file://$INPUT_ABS"
[[ -s "$TEMP_PDF" ]] || { echo "Error: PDF was not created" >&2; exit 1; }
[[ "$(head -c 5 "$TEMP_PDF")" == "%PDF-" ]] || { echo "Error: invalid PDF" >&2; exit 1; }
mv "$TEMP_PDF" "$OUTPUT_ABS"
echo "PDF saved: $OUTPUT_ABS"
