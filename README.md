# DevMem

A persistent memory layer for local development. DevMem captures terminal sessions, extracts insights using local LLMs, and serves them to AI agents via MCP.

## Features

- **Wrap & Capture**: Wrap any terminal command to capture I/O without interference
- **Local LLM Processing**: Use Ollama to extract decisions, preferences, and error fixes
- **MCP Server**: Expose memories to AI agents like Claude Desktop or Cursor
- **100% Offline**: No cloud dependencies, works entirely locally

---

## 🚀 Quick Start Guide (From Git Clone)

### Prerequisites

Before you begin, ensure you have:

- **Python 3.12+** installed ([Download Python](https://www.python.org/downloads/))
- **Ollama** installed and running ([Download Ollama](https://ollama.ai/))
- **Git** installed

### Step 1: Clone the Repository

```bash
git clone https://github.com/yourusername/devmem.git
cd devmem
```

### Step 2: Create a Virtual Environment (Recommended)

```bash
# Create virtual environment
python3 -m venv .venv

# Activate it
# On macOS/Linux:
source .venv/bin/activate

# On Windows:
.venv\Scripts\activate
```

### Step 3: Install DevMem

```bash
# Install with all dependencies (recommended)
pip install -e ".[all]"

# Or minimal install (no AI features):
pip install -e .

# Or just with AI dependencies:
pip install -e ".[ai]"
```

### Step 4: Set Up Ollama

```bash
# Start Ollama (if not already running)
ollama serve

# In another terminal, pull a model (Llama 3 recommended)
ollama pull llama3
```

### Step 5: Initialize DevMem

```bash
# Initialize the database
devmem init

# Verify installation
devmem status
```

### Step 6: Start Using DevMem!

```bash
# Wrap any command to capture it
devmem run "ls -la"
devmem run "npm install"
devmem run "python my_script.py"

# Process captured sessions with AI
devmem sync

# Search your memories
devmem search "database configuration"

# Start MCP server for AI agents
devmem serve
```

---

## � How DevMem Works

DevMem is a **global CLI tool** - install it once and use it in any project. It tracks which directory you ran each command from, so your memories are automatically organized.

### Usage Across Projects

```bash
# DevMem works from ANY project directory
cd ~/projects/my-web-app
devmem run "npm run dev"          # Captured with project context

cd ~/projects/my-python-api  
devmem run "pytest -v"            # Captured separately

cd ~/work/infrastructure
devmem run "terraform plan"       # Also captured

# Search across all projects
devmem search "database"

# Or filter by specific project
devmem search "database" --project ~/projects/my-web-app
```

### Shell Alias (Optional)

Add to `~/.zshrc` or `~/.bashrc` for convenience:

```bash
alias dm='devmem run'

# Then use naturally
dm "make build"
dm "cargo test"
```

---

## �📦 Building a Standalone Executable

You can package DevMem as a standalone executable using **PyInstaller** or **Shiv**.

### Option 1: PyInstaller (Single Executable)

```bash
# Install PyInstaller
pip install pyinstaller

# Build the executable
pyinstaller --onefile --name devmem devmem/cli.py

# The executable will be in dist/devmem
./dist/devmem --help
```

For a more optimized build with hidden imports:

```bash
pyinstaller --onefile \
  --name devmem \
  --hidden-import=typer \
  --hidden-import=rich \
  --hidden-import=httpx \
  --hidden-import=mcp \
  --collect-submodules=devmem \
  devmem/cli.py
```

### Option 2: Shiv (Python Zipapp)

Shiv creates a self-contained Python zipapp that's faster to build:

```bash
# Install shiv
pip install shiv

# Build the zipapp
shiv -c devmem -o devmem.pyz .

# Run it
./devmem.pyz --help
```

### Option 3: pipx (User Installation)

For installing as a user-level CLI tool:

```bash
# Install pipx if you don't have it
pip install pipx
pipx ensurepath

# Install devmem globally
pipx install .

# Now 'devmem' is available everywhere
devmem --help
```

### Option 4: Build a Wheel for Distribution

```bash
# Install build tools
pip install build

# Build wheel and sdist
python -m build

# The wheel will be in dist/devmem-0.1.0-py3-none-any.whl
# Install it anywhere with:
pip install dist/devmem-0.1.0-py3-none-any.whl
```

---

## 🔧 Configuration

DevMem uses `~/.devmem/config.toml` for configuration:

```toml
[database]
path = "~/.devmem/sessions.db"

[ollama]
base_url = "http://localhost:11434"
model = "llama3"
timeout = 120.0

[embedding]
model = "BAAI/bge-small-en-v1.5"

[mcp]
host = "localhost"
port = 8765
```

Create a config file:

```bash
devmem config --create
```

### Environment Variables

You can also configure via environment variables:

```bash
export DEVMEM_OLLAMA_URL="http://localhost:11434"
export DEVMEM_OLLAMA_MODEL="llama3"
export DEVMEM_DB_PATH="~/.devmem/sessions.db"
```

---

## 🤖 Connecting to AI Agents

### Claude Desktop

Add to your Claude Desktop config (`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS):

```json
{
  "mcpServers": {
    "devmem": {
      "command": "devmem",
      "args": ["serve"]
    }
  }
}
```

### Cursor

Add to your Cursor MCP settings:

```json
{
  "mcpServers": {
    "devmem": {
      "command": "/path/to/devmem",
      "args": ["serve"]
    }
  }
}
```

If using a virtual environment:

```json
{
  "mcpServers": {
    "devmem": {
      "command": "/path/to/devmem/.venv/bin/devmem",
      "args": ["serve"]
    }
  }
}
```

---

## 📋 CLI Commands Reference

| Command | Description |
|---------|-------------|
| `devmem init` | Initialize the database |
| `devmem run <cmd>` | Wrap and capture a terminal command |
| `devmem sync` | Process pending sessions with Ollama |
| `devmem sync --dry-run` | Preview what would be processed |
| `devmem serve` | Start the MCP server |
| `devmem status` | Show database statistics |
| `devmem search <query>` | Search memories |
| `devmem search <query> -p <path>` | Search within a specific project |
| `devmem config` | Show current configuration |
| `devmem config --create` | Create default config file |
| `devmem --version` | Show version |

---

## 🏗️ Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   devmem run    │────▶│   Raw Logs DB   │────▶│   devmem sync   │
│   (PTY Wrapper) │     │   (SQLite)      │     │   (Ollama LLM)  │
└─────────────────┘     └─────────────────┘     └────────┬────────┘
                                                         │
                                                         ▼
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   AI Agents     │◀────│  devmem serve   │◀────│   Insights DB   │
│ (Claude/Cursor) │     │  (MCP Server)   │     │   (sqlite-vec)  │
└─────────────────┘     └─────────────────┘     └─────────────────┘
```

---

## 🧪 Development

### Running Tests

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Run with coverage
pytest --cov=devmem
```

### Code Quality

```bash
# Linting
ruff check devmem/

# Type checking
mypy devmem/
```

---

## 🐛 Troubleshooting

### "Ollama is not running"

```bash
# Start Ollama
ollama serve

# Check if it's running
curl http://localhost:11434/api/tags
```

### "sqlite-vec not available"

```bash
# Install sqlite-vec
pip install sqlite-vec

# Verify
python -c "import sqlite_vec; print('OK')"
```

### "fastembed not found"

```bash
# Install with AI dependencies
pip install -e ".[ai]"

# Or just fastembed
pip install fastembed
```

### Slow CLI startup

Make sure you're not importing heavy modules at the top level. DevMem uses lazy imports to keep startup under 100ms.

---

## 📄 License

MIT
