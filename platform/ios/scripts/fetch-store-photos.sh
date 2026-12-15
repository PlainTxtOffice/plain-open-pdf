#!/usr/bin/env bash
# Downloads the two photos that make-store-sample.swift puts in the sample
# report, into /tmp/pop-store-sample/photos/. Both are free to use:
#   harvest.jpg   "Healthy Harvest (Unsplash)", CC0
#                 https://commons.wikimedia.org/wiki/File:Healthy_Harvest_(Unsplash).jpg
#   tomatoes.jpg  "Basket of tomatoes and peppers", public domain
#                 https://commons.wikimedia.org/wiki/File:Basket_of_tomatoes_and_peppers_(556d293c-c060-43ee-bc99-636b82fa3969).jpg
# The owner approved these two downloads on 2026-12-11. Run on the Mac.
set -euo pipefail
folder=/tmp/pop-store-sample/photos
mkdir -p "$folder"
fetch() {
  local name="$1" title="$2" url
  [[ -s "$folder/$name" ]] && return 0
  url="$(curl -fsS -G https://commons.wikimedia.org/w/api.php -A "pto-store-sample/1.0" \
    --data-urlencode action=query --data-urlencode format=json --data-urlencode prop=imageinfo \
    --data-urlencode iiprop=url --data-urlencode iiurlwidth=1600 --data-urlencode "titles=$title" |
    python3 -c 'import json,sys; d=json.load(sys.stdin); print(next(iter(d["query"]["pages"].values()))["imageinfo"][0]["thumburl"])')"
  curl -fsSL -A "pto-store-sample/1.0" -o "$folder/$name" "$url"
  echo "Downloaded $folder/$name"
}
fetch harvest.jpg "File:Healthy Harvest (Unsplash).jpg"
fetch tomatoes.jpg "File:Basket of tomatoes and peppers (556d293c-c060-43ee-bc99-636b82fa3969).jpg"
