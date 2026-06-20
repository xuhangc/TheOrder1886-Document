#!/usr/bin/env python3
"""
Scrape The Order: 1886 Wiki from Fandom and organize into markdown files.
Reference structure: https://github.com/fengmowei/Elden-Ring-Document
"""

import requests
import json
import os
import re
import time
import sys

# Configuration
OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))
WIKI_API = "https://theorder1886.fandom.com/api.php"
GITHUB_API = "https://api.github.com/repos/fengmowei/Elden-Ring-Document/git/trees/main?recursive=1"

SUBDIRS = ["Characters", "Chapters", "Weapons", "Factions", "Locations", "Lore", "Collectibles", "Misc"]

KNOWN_CHARACTERS = [
    "Grayson", "Sir Galahad", "Isabeau", "Lady Igraine",
    "Baron Augustus", "Marquis de Lafayette", "Sebastian Malory",
    "Sir Perceval", "Lakshmi Bai", "Rani Lakshmibai",
    "Devi Nayar", "Nikola Tesla", "Commissioner Doyle",
    "Alastair", "Alastair D'Argyll", "Jacob van Neck",
    "Lord Hastings", "Sir Lucan", "Marchioness de Lafayette"
]

KNOWN_LORE = [
    "King Arthur", "Queen Guinevere", "Le Morte d'Arthur",
    "Holy Grail", "Blackwater", "Black Sight", "The Order",
    "Half-breeds", "Lycans", "Vampires", "Elder Lycans",
    "United India Company", "Rebellion", "Knights of the Round Table"
]


def get_reference_structure():
    """Get Elden Ring Document structure for reference (Part 1)."""
    print("=" * 60)
    print("Part 1: Getting reference structure from Elden Ring Document...")
    print("=" * 60)
    try:
        resp = requests.get(GITHUB_API, timeout=30)
        if resp.status_code == 200:
            tree = resp.json().get("tree", [])
            # Get top-level directories
            dirs = set()
            for item in tree:
                parts = item["path"].split("/")
                if len(parts) > 1:
                    dirs.add(parts[0])
            print(f"Reference repo top-level directories: {sorted(dirs)}")
            return sorted(dirs)
        else:
            print(f"GitHub API returned status {resp.status_code}, skipping reference.")
            return []
    except Exception as e:
        print(f"Error fetching GitHub structure: {e}")
        return []


def get_all_pages():
    """Get all page titles from the wiki (Part 2)."""
    print("\n" + "=" * 60)
    print("Part 2: Getting all wiki pages...")
    print("=" * 60)

    pages = []
    params = {
        "action": "query",
        "list": "allpages",
        "aplimit": "500",
        "format": "json"
    }

    while True:
        try:
            resp = requests.get(WIKI_API, params=params, timeout=30)
            data = resp.json()
            batch = data.get("query", {}).get("allpages", [])
            pages.extend([p["title"] for p in batch])
            print(f"  Fetched {len(pages)} page titles so far...")

            # Check for continuation
            if "continue" in data:
                params["apcontinue"] = data["continue"]["apcontinue"]
                time.sleep(0.3)
            else:
                break
        except Exception as e:
            print(f"  Error fetching page list: {e}")
            break

    print(f"Total pages found: {len(pages)}")
    return pages


def fetch_page_content(pages):
    """Batch fetch page content, 50 pages per request (Part 3)."""
    print("\n" + "=" * 60)
    print("Part 3: Fetching page content in batches...")
    print("=" * 60)

    all_content = {}
    total_batches = (len(pages) + 49) // 50

    for i in range(0, len(pages), 50):
        batch = pages[i:i+50]
        batch_num = i // 50 + 1
        titles_str = "|".join(batch)

        params = {
            "action": "query",
            "titles": titles_str,
            "prop": "revisions|categories",
            "rvprop": "content",
            "rvslots": "main",
            "cllimit": "500",
            "format": "json"
        }

        try:
            resp = requests.get(WIKI_API, params=params, timeout=60)
            data = resp.json()

            query_pages = data.get("query", {}).get("pages", {})
            for page_id, page_data in query_pages.items():
                if int(page_id) < 0:
                    continue  # Skip missing pages
                title = page_data.get("title", "Unknown")

                content = ""
                if "revisions" in page_data:
                    rev = page_data["revisions"][0]
                    if "slots" in rev and "main" in rev["slots"]:
                        content = rev["slots"]["main"].get("*", "")
                    elif "*" in rev:
                        content = rev["*"]

                categories = []
                if "categories" in page_data:
                    categories = [c["title"].replace("Category:", "") for c in page_data["categories"]]

                all_content[title] = {
                    "content": content,
                    "categories": categories
                }

            print(f"  Batch {batch_num}/{total_batches}: fetched {len(batch)} pages")
        except Exception as e:
            print(f"  Error in batch {batch_num}: {e}")

        time.sleep(0.5)

    print(f"Total pages with content: {len(all_content)}")
    return all_content


def classify_page(title, categories):
    """Classify a page into a directory based on title and categories (Part 4)."""
    title_lower = title.lower()
    cats_lower = [c.lower() for c in categories]
    cats_joined = " ".join(cats_lower)

    # Chapters
    if any(title_lower.startswith(prefix) for prefix in ["prologue:", "chapter ", "epilogue:", "prologue ", "epilogue "]):
        return "Chapters"
    if "chapter" in title_lower and any(c in title_lower for c in ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"]):
        return "Chapters"
    if "chapters" in cats_joined or "missions" in cats_joined or "story" in cats_joined:
        return "Chapters"

    # Characters
    for char in KNOWN_CHARACTERS:
        if char.lower() in title_lower or title_lower in char.lower():
            return "Characters"
    if "characters" in cats_joined or "character" in cats_joined:
        return "Characters"

    # Weapons
    if "weapons" in cats_joined or "weapon" in cats_joined or "firearms" in cats_joined:
        return "Weapons"
    if any(w in title_lower for w in ["rifle", "pistol", "gun", "thermite", "arc", "falchion", "detonator", "monocular"]):
        return "Weapons"

    # Factions
    if "factions" in cats_joined or "faction" in cats_joined or "organizations" in cats_joined:
        return "Factions"
    if any(f in title_lower for f in ["united india company", "the order", "knights of the round", "rebellion"]):
        return "Factions"

    # Locations
    if "locations" in cats_joined or "location" in cats_joined or "places" in cats_joined:
        return "Locations"
    if any(loc in title_lower for loc in ["london", "whitechapel", "mayfair", "westminster", "agamemnon"]):
        return "Locations"

    # Lore
    for lore in KNOWN_LORE:
        if lore.lower() == title_lower:
            return "Lore"
    if "lore" in cats_joined or "mythology" in cats_joined or "history" in cats_joined:
        return "Lore"
    if any(l in title_lower for l in ["half-breed", "lycan", "vampire", "blackwater", "black sight"]):
        return "Lore"

    # Collectibles
    if "collectibles" in cats_joined or "trophies" in cats_joined or "photographs" in cats_joined:
        return "Collectibles"
    if any(c in title_lower for c in ["photograph", "trophy", "collectible", "newspaper", "phonograph"]):
        return "Collectibles"

    return "Misc"


def wikitext_to_markdown(text):
    """Convert wikitext to Markdown (Part 5)."""
    if not text:
        return ""

    # Remove noinclude, includeonly tags
    text = re.sub(r'<noinclude>.*?</noinclude>', '', text, flags=re.DOTALL)
    text = re.sub(r'<includeonly>.*?</includeonly>', '', text, flags=re.DOTALL)

    # Remove HTML comments
    text = re.sub(r'<!--.*?-->', '', text, flags=re.DOTALL)

    # Remove tabber/gallery tags but keep content
    text = re.sub(r'<tabber>.*?</tabber>', '', text, flags=re.DOTALL)
    text = re.sub(r'<gallery[^>]*>.*?</gallery>', '', text, flags=re.DOTALL)

    # Handle <ref> tags - remove them
    text = re.sub(r'<ref[^>]*>.*?</ref>', '', text, flags=re.DOTALL)
    text = re.sub(r'<ref[^/]*/>', '', text)

    # Remove other HTML tags but keep content
    text = re.sub(r'<br\s*/?>', '\n', text)
    text = re.sub(r'<[^>]+>', '', text)

    # Headings (must be done before list processing since # conflicts)
    text = re.sub(r'======\s*(.+?)\s*======', r'###### \1', text)
    text = re.sub(r'=====\s*(.+?)\s*=====', r'##### \1', text)
    text = re.sub(r'====\s*(.+?)\s*====', r'#### \1', text)
    text = re.sub(r'===\s*(.+?)\s*===', r'### \1', text)
    text = re.sub(r'==\s*(.+?)\s*==', r'## \1', text)

    # Bold and italic
    text = re.sub(r"'''(.+?)'''", r'**\1**', text)
    text = re.sub(r"''(.+?)''", r'*\1*', text)

    # Internal links with display text
    text = re.sub(r'\[\[([^|\]]+)\|([^\]]+)\]\]', r'[\2](\1)', text)
    # Internal links without display text
    text = re.sub(r'\[\[([^\]]+)\]\]', r'[\1](\1)', text)

    # External links
    text = re.sub(r'\[(\S+)\s+([^\]]+)\]', r'[\2](\1)', text)

    # Remove File/Image references
    text = re.sub(r'\[\[(File|Image):[^\]]*\]\]', '', text)

    # Remove categories at bottom
    text = re.sub(r'\[\[Category:[^\]]*\]\]', '', text)

    # Remove templates (simplify) - handle nested templates
    # First handle simple templates
    for _ in range(5):  # Multiple passes for nested templates
        new_text = re.sub(r'\{\{[^{}]*\}\}', '', text)
        if new_text == text:
            break
        text = new_text

    # Remove any remaining template fragments
    text = re.sub(r'\{\{[^}]*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^[^{]*\}\}', '', text, flags=re.MULTILINE)

    # Process lists line by line
    lines = text.split('\n')
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith('*'):
            depth = 0
            for ch in stripped:
                if ch == '*':
                    depth += 1
                else:
                    break
            content = stripped[depth:].strip()
            new_lines.append('  ' * (depth - 1) + '- ' + content)
        elif stripped.startswith('#') and not stripped.startswith('##'):
            # Numbered list (but not markdown headings)
            depth = 0
            for ch in stripped:
                if ch == '#':
                    depth += 1
                else:
                    break
            content = stripped[depth:].strip()
            if content and not content.startswith('#'):
                new_lines.append('  ' * (depth - 1) + '1. ' + content)
            else:
                new_lines.append(line)
        else:
            new_lines.append(line)
    text = '\n'.join(new_lines)

    # Clean up: remove table markup (simplified)
    text = re.sub(r'\{\|[^}]*\|\}', '', text, flags=re.DOTALL)
    text = re.sub(r'^\{\|.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\|\}.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\|-.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\|.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^!.*$', '', text, flags=re.MULTILINE)

    # Clean up multiple blank lines
    text = re.sub(r'\n{3,}', '\n\n', text)

    # Remove leading/trailing whitespace
    text = text.strip()

    return text


def sanitize_filename(title):
    """Convert a page title to a safe filename."""
    filename = title.replace(" ", "_")
    filename = re.sub(r'[<>:"/\\|?*]', '', filename)
    filename = filename.strip('_.')
    if not filename:
        filename = "untitled"
    return filename + ".md"


def write_files(all_content):
    """Write all pages as markdown files (Part 6)."""
    print("\n" + "=" * 60)
    print("Part 6: Writing markdown files...")
    print("=" * 60)

    # Create subdirectories
    for d in SUBDIRS:
        os.makedirs(os.path.join(OUTPUT_DIR, d), exist_ok=True)

    file_count = {d: 0 for d in SUBDIRS}
    file_map = {d: [] for d in SUBDIRS}

    for title, data in all_content.items():
        category_dir = classify_page(title, data["categories"])
        filename = sanitize_filename(title)
        filepath = os.path.join(OUTPUT_DIR, category_dir, filename)

        md_content = f"# {title}\n\n"
        if data["categories"]:
            md_content += f"**Categories:** {', '.join(data['categories'])}\n\n"
        md_content += "---\n\n"
        md_content += wikitext_to_markdown(data["content"])

        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(md_content)
            file_count[category_dir] += 1
            file_map[category_dir].append((title, filename))
        except Exception as e:
            print(f"  Error writing {filepath}: {e}")

    for d in SUBDIRS:
        print(f"  {d}/: {file_count[d]} files")

    return file_map


def generate_readme(file_map):
    """Generate README.md (Part 7)."""
    print("\n" + "=" * 60)
    print("Part 7: Generating README.md...")
    print("=" * 60)

    readme = """# The Order: 1886 - Document

A comprehensive collection of information from The Order: 1886 Wiki, organized into categorized markdown files.

> This project is inspired by [Elden-Ring-Document](https://github.com/fengmowei/Elden-Ring-Document).

## About The Order: 1886

The Order: 1886 is an action-adventure video game developed by Ready at Dawn and published by Sony Computer Entertainment for the PlayStation 4. Set in an alternate history London, it follows the Knights of the Round Table as they battle half-breed creatures and uncover a conspiracy.

## Directory Structure

"""

    total_files = 0
    for category in SUBDIRS:
        files = file_map.get(category, [])
        total_files += len(files)
        if files:
            readme += f"### {category}/ ({len(files)} files)\n\n"
            # Sort files alphabetically
            files_sorted = sorted(files, key=lambda x: x[0])
            for title, filename in files_sorted:
                readme += f"- [{title}]({category}/{filename})\n"
            readme += "\n"

    readme += f"""---

## Statistics

- **Total Pages:** {total_files}
"""
    for category in SUBDIRS:
        count = len(file_map.get(category, []))
        if count > 0:
            readme += f"- **{category}:** {count}\n"

    readme += """
## Source

All content is sourced from [The Order: 1886 Wiki](https://theorder1886.fandom.com/wiki/The_Order:_1886_Wiki) on Fandom.

## License

This is a fan-made documentation project. All game content belongs to Ready at Dawn and Sony Interactive Entertainment.
"""

    readme_path = os.path.join(OUTPUT_DIR, "README.md")
    with open(readme_path, 'w', encoding='utf-8') as f:
        f.write(readme)

    print(f"  README.md written with {total_files} total files listed.")
    return total_files


def main():
    print("The Order: 1886 Wiki Scraper")
    print("=" * 60)
    print(f"Output directory: {OUTPUT_DIR}")
    print()

    # Part 1: Reference structure
    ref_dirs = get_reference_structure()

    # Part 2: Get all pages
    pages = get_all_pages()
    if not pages:
        print("ERROR: No pages found. Exiting.")
        sys.exit(1)

    # Part 3: Fetch content
    all_content = fetch_page_content(pages)
    if not all_content:
        print("ERROR: No content fetched. Exiting.")
        sys.exit(1)

    # Parts 4-6: Classify and write files
    file_map = write_files(all_content)

    # Part 7: Generate README
    total = generate_readme(file_map)

    # Final summary
    print("\n" + "=" * 60)
    print("DONE!")
    print("=" * 60)
    print(f"Total files written: {total}")
    print(f"Output directory: {OUTPUT_DIR}")
    print("\nDirectory listing:")
    for d in SUBDIRS:
        dir_path = os.path.join(OUTPUT_DIR, d)
        if os.path.exists(dir_path):
            count = len([f for f in os.listdir(dir_path) if f.endswith('.md')])
            print(f"  {d}/: {count} files")


if __name__ == "__main__":
    main()
