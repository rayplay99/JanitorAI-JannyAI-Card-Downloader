# Janitor AI / Janny AI Card Downloader

A lightweight GUI tool for downloading character cards from Janitor AI and Janny AI.

## Features

- **Batch Download**: Paste multiple character URLs (one per line)
- **Smart Format Detection**: Downloads PNG with embedded JSON, or JSON-only if no image available
- **Custom Download Location**: Choose where to save your cards
- **Async Processing**: Fast concurrent downloads
- **Simple GUI**: Basic Windows-style interface using tkinter

## Requirements

- Python 3.8+
- tkinter (usually included with Python)
- aiohttp
- Pillow (PIL) - optional but recommended for PNG metadata embedding

## Installation

```bash
pip install aiohttp pillow
```

On Debian/Ubuntu, if tkinter is missing:
```bash
sudo apt-get install python3-tk
```

## Usage

1. Run the script:
   ```bash
   python janitor_downloader.py
   ```

2. Paste character URLs (one per line) in the text area
3. Optionally change the download folder using "Browse..."
4. Click "Download"

## Supported URL Formats

- `https://janitorai.com/characters/{id}`
- `https://jannyai.com/characters/{id}`
- `https://janitorai.com/c/{id}`
- `https://jannyai.com/c/{id}`
- UUIDs in any format

## Output

For each character:
- `{name}_{id}.png` - Character image
- `{name}_{id}.json` - Character data (always saved separately for compatibility)

If no image is available, only the JSON file is saved.

## Notes

- The tool uses the public Janitor AI API
- Default download folder: `~/Downloads/janitor_cards`
- Filenames are sanitized to remove invalid characters