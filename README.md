# Computer Help

AI-powered UI automation tool with multi-method element detection.

## Features

- **Multi-method Detection**: Combines UIA, OmniParser, OCR, font icons, and template matching
- **Fallback Mechanism**: Automatically falls back to user teaching when automatic detection fails
- **DPI-aware**: Properly handles different DPI settings on Windows
- **JSON Export**: Exports captured UI tree to JSON for further processing

## Installation

```bash
uv sync
```

Or with pip:

```bash
pip install -e .
```

## Usage

### Command Line

```bash
# Capture UI elements from a window by title keyword
computer-help "Window Title"

# Specify output file
computer-help "Window Title" -o output.json
```

### Python API

```python
from computer_help.ui_capture import capture

# Capture UI elements
tree = capture("Window Title", "output.json")
```

## Detection Methods

1. **Template Matching**: Uses previously saved templates for known icons
2. **OmniParser**: AI-based UI element detection (optional)
3. **Font Icons**: Detects Font Awesome icons by template matching
4. **OCR Anchors**: Uses text recognition to find button positions
5. **User Teaching**: Manual click teaching for missing elements

## Project Structure

```
computer_help/
├── src/computer_help/
│   ├── __init__.py      # Package initialization
│   ├── ui_capture.py    # Core UI capture functionality
│   └── cli.py           # Command-line interface
├── templates/           # Saved icon templates
├── pyproject.toml       # Project configuration
└── README.md           # This file
```

## License

MIT
