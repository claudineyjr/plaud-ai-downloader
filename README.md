# Plaud Downloader

A command-line tool to bulk-download all your transcripts, summaries, and meeting notes from [Plaud](https://web.plaud.ai).

Plaud doesn't offer a bulk export feature, so this tool calls the Plaud API directly to download everything in your account.

## What it downloads

For each meeting, the tool saves:

| File | Description |
|---|---|
| `transcript.txt` | Full transcript with timestamps and speaker labels |
| `outline.txt` | Topic outline with timestamps |
| `Summary.md` | AI-generated summary |
| `Meeting Minutes.md` | AI-generated meeting minutes |
| `Meeting Highlights.md` | AI-generated highlights |
| `_meta.json` | Metadata (ID, title, duration, etc.) |

Not all meetings have every file type — the tool downloads whatever is available.

## Requirements

- Python 3.10+
- `requests` library

```bash
pip install requests
```

## Usage

### 1. Get your Plaud API token

1. Open [web.plaud.ai](https://web.plaud.ai) in your browser and log in
2. Press **F12** to open DevTools
3. Go to the **Console** tab
4. Paste and run:
   ```js
   localStorage.getItem('tokenstr')
   ```
5. Copy the full output (it starts with `bearer eyJ...`)

### 2. Run the downloader

```bash
python downloader.py --token "bearer eyJ..."
```

That's it. All meetings will be saved to `./plaud_meetings/`.

### Options

```
python downloader.py --token "bearer eyJ..." --output ./my-meetings
```

| Flag | Description | Default |
|---|---|---|
| `--token`, `-t` | Your Plaud API token (required unless using `--cdp-url`) | — |
| `--output`, `-o` | Output directory | `./plaud_meetings` |
| `--cdp-url` | Chrome CDP URL to extract token automatically (see below) | — |

### Alternative: auto-extract token via Chrome

If you'd rather not copy the token manually, you can let the script extract it from a running Chrome session:

```bash
# 1. Install extra dependency
pip install playwright
python -m playwright install chromium

# 2. Quit Chrome completely, then relaunch with remote debugging
#    macOS:
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222 --user-data-dir=/tmp/chrome-debug-profile

#    Linux:
google-chrome --remote-debugging-port=9222 --user-data-dir=/tmp/chrome-debug-profile

#    Windows:
chrome.exe --remote-debugging-port=9222 --user-data-dir=%TEMP%\chrome-debug-profile

# 3. Log in to web.plaud.ai in that Chrome window

# 4. Run the downloader
python downloader.py --cdp-url http://localhost:9222
```

## Resumable downloads

The tool saves progress after each meeting. If interrupted, just run it again with the same command — it will skip already-downloaded meetings.

To re-download everything, delete `plaud_meetings/plaud_progress.json`.

## Output structure

```
plaud_meetings/
├── meetings_list.json            # Full file list from API
├── plaud_progress.json           # Download progress tracker
├── 04-07 Weekly Meeting .../
│   ├── _meta.json
│   ├── transcript.txt
│   ├── outline.txt
│   ├── Summary.md
│   ├── Meeting Minutes.md
│   └── Meeting Highlights.md
├── 04-06 Team Meeting .../
│   ├── _meta.json
│   ├── transcript.txt
│   └── Summary.md
└── ...
```

## Token expiration

Plaud tokens expire after some time. If you get an authentication error, just grab a fresh token from the browser console.

## License

MIT
