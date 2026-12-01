#!/usr/bin/env bash
set -euo pipefail

no_seeds=false
for arg in "$@"; do
    case "$arg" in
        --no-seeds) no_seeds=true ;;
        -h|--help)
            printf 'Usage: %s [--no-seeds]\n' "$0"
            printf '  --no-seeds  Search Instagram for starting points instead of using the seed list.\n'
            exit 0
            ;;
        *)
            printf 'Unknown option: %s\n' "$arg" >&2
            exit 2
            ;;
    esac
done

prompt='Find promotions from merchants in the Greater Toronto Area offering free gifts, gifts with purchase, or new merchandise.
Merchandise means items excluding regular product launches and new collections.
Exclude food-only offers. Include the merchant name, promotion details, and deadline.'

#cd -- "$HOME/crawl-me-maybe"
source .venv/bin/activate

seeds=(
    'https://www.instagram.com/cocobubbletea.ontario/'
    'https://www.instagram.com/mollytea_canada/'
    'https://www.instagram.com/popupperksgta/'
    'https://www.instagram.com/dontyellatme.on/'
    'https://www.instagram.com/mrsurprisetoys/'
    'https://www.instagram.com/thealley.ca/'
    'https://www.instagram.com/chatimecanada/'
    'https://www.instagram.com/heytea.ca/'
    'https://www.instagram.com/vittocup/'
    'https://www.instagram.com/uniqlocanada/'
    'https://www.instagram.com/funthingstoronto/'
    'https://www.instagram.com/torontogotdeals/'
    'https://www.instagram.com/torontodiscounts/'
)
seeds_csv="$(IFS=,; printf '%s' "${seeds[*]}")"

if "$no_seeds"; then
    source_args=(--platform instagram)
else
    source_args=(--seeds "$seeds_csv")
fi

crawl run "$prompt" \
    "${source_args[@]}" \
    --session ./ig-session.json \
    --since '1 weeks' \
    --depth-limit 1 \
    --ignore-robots \
    --expand-seeds \
    --draining

exec python dashboard/serve.py
