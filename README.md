# Bookstore

A Python application for managing bookstore inventory, catalog searches, and sales operations, paired with an automated unit test suite.

## Table of Contents

- [Features](#features)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Installation & Setup](#installation--setup)
- [How to Use](#how-to-use)
  - [1. Running the Application](#1-running-the-application)
  - [2. Typical Workflow](#2-typical-workflow)
  - [3. Command-Line Options (If Supported)](#3-command-line-options-if-supported)
  - [4. Using as an Imported Python Module](#4-using-as-an-imported-python-module)
  - [5. Data Storage & Persistence](#5-data-storage--persistence)
- [Running Tests](#running-tests)
- [Troubleshooting](#troubleshooting)

---

## Features

- **Catalog Management:** Add new books with details such as title, author, ISBN, price, and stock quantity.
- **Search & Filtering:** Look up books by title, author, category, or ISBN.
- **Inventory & Sales Tracking:** Update stock levels, process purchases/orders, and prevent overselling out-of-stock items.
- **Automated Testing:** Includes unit tests in `test_bookstore.py` to verify core logic and edge cases.

---

## Project Structure

```text
bookstore/
├── bookstore.py        # Main application entry point and core bookstore logic
├── test_bookstore.py   # Automated unit tests for bookstore functionality
├── .gitignore          # Excludes __pycache__, virtual environments, and editor files
└── README.md           # Project overview and complete usage guide
```

---

## Prerequisites

- **Python 3.14+** (compatible with Python 3.10 or newer)
- A terminal or command prompt (PowerShell, Command Prompt, Terminal, or VS Code integrated terminal)

Verify your Python installation before starting:

```bash
python --version
```

*(On Windows, you can also use `py --version` if `python` is not in your PATH.)*

---

## Installation & Setup

1. **Navigate to the project folder:**
   ```bash
   cd path/to/bookstore
   ```

2. **Create a virtual environment (recommended):**
   ```bash
   python -m venv .venv
   ```

3. **Activate the virtual environment:**
   - **Windows (PowerShell):**
     ```powershell
     .venv\Scripts\Activate.ps1
     ```
   - **Windows (Command Prompt):**
     ```cmd
     .venv\Scripts\activate.bat
     ```
   - **macOS / Linux:**
     ```bash
     source .venv/bin/activate
     ```

4. **Install dependencies (if a `requirements.txt` file is present):**
   ```bash
   pip install -r requirements.txt
   ```
   *(If the project uses only Python's standard library, no extra packages are required.)*

---

## How to Use

### 1. Running the Application

Start the program from the root project directory:

```bash
python bookstore.py
```

### 2. Typical Workflow

If `bookstore.py` runs an interactive menu in the terminal, follow the on-screen prompts:

1. **Add a Book:** Select the add option and enter the requested fields (e.g., title, author, ISBN, price, and initial stock).
2. **View Catalog:** List all available books along with current prices and stock counts.
3. **Search Books:** Enter a keyword, author name, or ISBN to locate matching titles.
4. **Update Stock or Price:** Select an existing book to restock inventory or adjust pricing.
5. **Process a Sale / Order:** Specify the book and quantity purchased to automatically deduct from inventory and calculate the total.
6. **Exit:** Choose the exit option (or press `Ctrl + C`) to close the application safely.

### 3. Command-Line Options (If Supported)

If your version of `bookstore.py` accepts CLI flags or subcommands, view all available arguments with:

```bash
python bookstore.py --help
```

Common CLI usage patterns:

```bash
# List all books in inventory
python bookstore.py list

# Add a new book
python bookstore.py add --title "Clean Code" --author "Robert C. Martin" --price 39.99 --stock 10

# Search by title or author
python bookstore.py search "Clean Code"
```

*(Update or remove this section if your script is strictly menu-driven or library-only.)*

### 4. Using as an Imported Python Module

You can import classes and functions from `bookstore.py` into your own Python scripts:

```python
import bookstore

# Example: Initialize the bookstore and perform operations
# (Replace class/function names below with the exact definitions in bookstore.py)
store = bookstore.Bookstore()

# Add books to the catalog
store.add_book(title="The Pragmatic Programmer", author="Andrew Hunt", price=45.00, stock=5)

# Search for a book
results = store.search("Pragmatic")
print(results)

# Sell or update stock
store.sell_book(title="The Pragmatic Programmer", quantity=1)
```

### 5. Data Storage & Persistence

- **In-Memory Storage:** If `bookstore.py` stores records in Python lists or dictionaries without file I/O, data resets each time the script restarts.
- **File / Database Storage:** If your implementation saves to a local file (such as `books.json`, `inventory.csv`, or `bookstore.db`), keep that file in the project root directory and back it up before running destructive operations.

---

## Running Tests

Run the full test suite from the project root directory using Python's built-in `unittest` runner:

```bash
python -m unittest test_bookstore.py
```

For detailed output showing each individual test case and its pass/fail status:

```bash
python -m unittest -v test_bookstore.py
```

If you have `pytest` installed, you can also run:

```bash
pytest -v
```

---

## Troubleshooting

- **`python` is not recognized:** Try running `py bookstore.py` (Windows) or `python3 bookstore.py` (macOS/Linux).
- **`ModuleNotFoundError: No module named 'bookstore'`:** Ensure your terminal is inside the main project directory (where `bookstore.py` is located) before running `bookstore.py` or `test_bookstore.py`.
- **Old behavior after renaming or deleting files:** Delete the `__pycache__` folder in your project directory and re-run your script so Python generates fresh `.pyc` bytecode files.