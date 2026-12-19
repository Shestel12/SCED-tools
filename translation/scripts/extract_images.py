#!/usr/bin/env python3
"""
Script to extract card images from English campaign JSON files.

This script:
1. Scans all JSON files in a campaign folder
2. Extracts FaceURL and BackURL values from CustomDeck entries
3. Downloads images from Steam CDN URLs
4. Extracts individual cards from grid images (based on NumWidth/NumHeight)
5. Saves to "Original Images/" folder with CardID in filename

Card ID format: The last 2 digits are the position in the grid (0-indexed).
The CustomDeck key in the JSON may differ from the CardID prefix.
Example: CardID 266408 with CustomDeck key 2664 -> position 08
"""

import os
import sys
import json
import requests
from pathlib import Path
from PIL import Image
from io import BytesIO

# Fix console encoding for Windows
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

# Configuration - UPDATE THESE PATHS
CAMPAIGN_SOURCE = Path(os.environ.get("SCED_EXTRACT_SOURCE", "__set_SCED_EXTRACT_SOURCE__"))
OUTPUT_DIR = Path(os.environ.get("SCED_EXTRACT_OUTPUT", "__set_SCED_EXTRACT_OUTPUT__"))

# Standard card dimensions (for reference)
CARD_WIDTH = 750
CARD_HEIGHT = 1050


def get_grid_index(card_id: int) -> int:
    """
    Extract grid index from CardID.

    The last 2 digits of CardID represent the position in the grid (0-indexed).
    Example: CardID 266408 -> index 8

    Args:
        card_id: The CardID value from JSON

    Returns:
        Grid index as int
    """
    card_id_str = str(card_id)
    return int(card_id_str[-2:])  # Last 2 digits


def calculate_grid_position(index: int, num_width: int) -> tuple[int, int]:
    """
    Calculate row and column from grid index.

    Args:
        index: 0-based index in the grid
        num_width: Number of columns in the grid

    Returns:
        Tuple of (row, column)
    """
    row = index // num_width
    col = index % num_width
    return row, col


def extract_card_from_grid(image: Image.Image, row: int, col: int,
                           num_width: int, num_height: int) -> Image.Image:
    """
    Extract a single card from a grid image.

    Args:
        image: The full grid image
        row: Row index (0-based)
        col: Column index (0-based)
        num_width: Total columns in grid
        num_height: Total rows in grid

    Returns:
        Cropped image of the single card
    """
    img_width, img_height = image.size
    card_width = img_width // num_width
    card_height = img_height // num_height

    left = col * card_width
    top = row * card_height
    right = left + card_width
    bottom = top + card_height

    return image.crop((left, top, right, bottom))


def download_image(url: str) -> Image.Image | None:
    """
    Download an image from URL.

    Args:
        url: The image URL

    Returns:
        PIL Image object or None on failure
    """
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        return Image.open(BytesIO(response.content))
    except Exception as e:
        print(f"  ERROR downloading {url}: {e}")
        return None


def scan_campaign_files(campaign_path: Path) -> dict:
    """
    Scan all JSON files and collect card information.

    Returns dict with structure:
    {
        'cards': [
            {
                'card_id': int,
                'deck_key': str,
                'index': int,
                'face_url': str,
                'back_url': str,
                'num_width': int,
                'num_height': int,
                'nickname': str,
                'guid': str,
                'file_path': str
            },
            ...
        ],
        'deck_urls': {
            face_url: {
                'back_url': str,
                'num_width': int,
                'num_height': int,
                'deck_key': str
            },
            ...
        }
    }
    """
    result = {
        'cards': [],
        'deck_urls': {}  # face_url -> deck info
    }

    json_files = list(campaign_path.rglob('*.json'))
    print(f"Found {len(json_files)} JSON files")

    for json_file in json_files:
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            print(f"  Error reading {json_file}: {e}")
            continue

        # Skip files without CardID or CustomDeck
        if 'CardID' not in data or 'CustomDeck' not in data:
            continue

        card_id = data['CardID']
        index = get_grid_index(card_id)

        # Get the CustomDeck entry - use the actual key from the dict
        # (there's typically only one entry per card)
        if not data['CustomDeck']:
            print(f"  Warning: empty CustomDeck for {json_file}")
            continue

        # Use the first (and typically only) key in CustomDeck
        deck_key = list(data['CustomDeck'].keys())[0]
        deck_info = data['CustomDeck'][deck_key]
        face_url = deck_info.get('FaceURL', '')
        back_url = deck_info.get('BackURL', '')
        num_width = deck_info.get('NumWidth', 1)
        num_height = deck_info.get('NumHeight', 1)

        card_entry = {
            'card_id': card_id,
            'deck_key': deck_key,
            'index': index,
            'face_url': face_url,
            'back_url': back_url,
            'num_width': num_width,
            'num_height': num_height,
            'nickname': data.get('Nickname', ''),
            'guid': data.get('GUID', ''),
            'file_path': str(json_file)
        }
        result['cards'].append(card_entry)

        # Track unique deck URLs
        if face_url and face_url not in result['deck_urls']:
            result['deck_urls'][face_url] = {
                'back_url': back_url,
                'num_width': num_width,
                'num_height': num_height,
                'deck_key': deck_key
            }

    return result


def main():
    if not os.environ.get("SCED_EXTRACT_SOURCE") or not os.environ.get("SCED_EXTRACT_OUTPUT"):
        raise SystemExit("Set SCED_EXTRACT_SOURCE and SCED_EXTRACT_OUTPUT before extracting images.")
    if not CAMPAIGN_SOURCE.is_dir():
        raise SystemExit(f"Source directory does not exist: {CAMPAIGN_SOURCE}")
    print("=" * 60)
    print("Card Image Extractor")
    print("=" * 60)
    print(f"Source: {CAMPAIGN_SOURCE}")
    print(f"Output: {OUTPUT_DIR}")
    print()

    # Create output directory
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Scan campaign files
    print("Scanning campaign files...")
    campaign_data = scan_campaign_files(CAMPAIGN_SOURCE)

    cards = campaign_data['cards']
    deck_urls = campaign_data['deck_urls']

    print(f"Found {len(cards)} cards")
    print(f"Found {len(deck_urls)} unique deck images")
    print()

    # Download and cache grid images
    print("Downloading deck images...")
    image_cache = {}  # url -> PIL Image

    for i, (face_url, deck_info) in enumerate(deck_urls.items(), 1):
        print(f"  [{i}/{len(deck_urls)}] Downloading face image...")
        face_img = download_image(face_url)
        if face_img:
            image_cache[face_url] = face_img

        back_url = deck_info['back_url']
        if back_url and back_url not in image_cache:
            print(f"  [{i}/{len(deck_urls)}] Downloading back image...")
            back_img = download_image(back_url)
            if back_img:
                image_cache[back_url] = back_img

    print(f"Successfully downloaded {len(image_cache)} images")
    print()

    # Extract individual card images
    print("Extracting card images...")
    extracted_count = 0
    error_count = 0

    # Group cards by deck URL to avoid duplicate extractions
    processed_cards = set()  # (face_url, index) to avoid duplicates

    for card in cards:
        face_url = card['face_url']
        back_url = card['back_url']
        index = card['index']
        card_id = card['card_id']
        num_width = card['num_width']
        num_height = card['num_height']
        nickname = card['nickname']

        # Skip if already processed this card position from this deck
        card_key = (face_url, index)
        if card_key in processed_cards:
            continue
        processed_cards.add(card_key)

        row, col = calculate_grid_position(index, num_width)

        # Extract face image
        if face_url in image_cache:
            face_img = image_cache[face_url]

            if num_width == 1 and num_height == 1:
                # Single card, save whole image
                card_face = face_img.copy()
            else:
                # Grid, extract specific card
                try:
                    card_face = extract_card_from_grid(
                        face_img, row, col, num_width, num_height
                    )
                except Exception as e:
                    print(f"  Error extracting face for CardID {card_id}: {e}")
                    error_count += 1
                    continue

            # Save face image
            safe_nickname = "".join(c for c in nickname if c.isalnum() or c in ' -_').strip()
            face_filename = f"{card_id}_face_{safe_nickname}.png"
            face_path = OUTPUT_DIR / face_filename
            card_face.save(face_path, 'PNG')
            extracted_count += 1

        # Extract back image
        if back_url in image_cache:
            back_img = image_cache[back_url]

            if num_width == 1 and num_height == 1:
                card_back = back_img.copy()
            else:
                # Check if the back image is actually a single image (not a grid)
                # by comparing its dimensions to expected grid dimensions
                back_w, back_h = back_img.size
                face_img = image_cache.get(face_url)
                if face_img:
                    face_w, face_h = face_img.size
                    expected_card_w = face_w // num_width
                    expected_card_h = face_h // num_height

                    # If back image is roughly the size of a single card, it's not a grid
                    # Allow some tolerance (within 50% of expected single card size)
                    is_single_card = (
                        back_w <= expected_card_w * 1.5 and
                        back_h <= expected_card_h * 1.5
                    )

                    if is_single_card:
                        # Back is a single image, not a grid - skip extraction
                        continue

                try:
                    card_back = extract_card_from_grid(
                        back_img, row, col, num_width, num_height
                    )
                except Exception as e:
                    print(f"  Error extracting back for CardID {card_id}: {e}")
                    error_count += 1
                    continue

            back_filename = f"{card_id}_back_{safe_nickname}.png"
            back_path = OUTPUT_DIR / back_filename
            card_back.save(back_path, 'PNG')
            extracted_count += 1

        if extracted_count % 50 == 0:
            print(f"  Extracted {extracted_count} images...")

    print()
    print("=" * 60)
    print("Complete!")
    print(f"  Extracted: {extracted_count} images")
    print(f"  Errors: {error_count}")
    print(f"  Output directory: {OUTPUT_DIR}")
    print("=" * 60)

    # Save extraction log
    log_path = OUTPUT_DIR / "extraction_log.json"
    log_data = {
        'source': str(CAMPAIGN_SOURCE),
        'total_cards': len(cards),
        'unique_decks': len(deck_urls),
        'extracted_images': extracted_count,
        'errors': error_count,
        'cards': cards
    }
    with open(log_path, 'w', encoding='utf-8') as f:
        json.dump(log_data, f, ensure_ascii=False, indent=2)
    print(f"  Extraction log saved to: {log_path}")


if __name__ == "__main__":
    main()
