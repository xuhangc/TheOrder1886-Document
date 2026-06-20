#!/usr/bin/env python3
"""
Scrape The Order: 1886 Wiki from Fandom and organize into markdown files.
Reference structure: https://github.com/fengmowei/Elden-Ring-Document

Improved version: extracts infobox properties and descriptions before stripping templates.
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

# Templates to skip when looking for infobox
SKIP_TEMPLATES = {
    "defaultsort", "stub", "navbox", "reflist", "references",
    "citation needed", "cite", "quote", "main", "see also",
    "clear", "clr", "anchor", "toc", "notoc", "tocright",
    "cleanup", "unreferenced", "dead end", "orphan",
    "wikia", "fandom", "disambig", "disambiguation",
    "itemdescription", "description", "nihongo"
}

# Templates that contain description text
DESCRIPTION_TEMPLATES = {"quote", "itemdescription", "description", "cquote"}


def find_template_end(text, start):
    """
    Find the end of a template starting at position `start` (which points to the first '{').
    Uses brace-counting to handle nested templates.
    Returns the index AFTER the closing '}}', or -1 if not found.
    """
    if start >= len(text) - 1 or text[start:start+2] != '{{':
        return -1

    depth = 0
    i = start
    while i < len(text):
        if i < len(text) - 1 and text[i:i+2] == '{{':
            depth += 1
            i += 2
        elif i < len(text) - 1 and text[i:i+2] == '}}':
            depth -= 1
            i += 2
            if depth == 0:
                return i
        else:
            i += 1
    return -1  # Unmatched


def extract_template_at(text, start):
    """
    Extract the full template string starting at `start`.
    Returns (template_content_without_outer_braces, end_index) or (None, start).
    """
    end = find_template_end(text, start)
    if end == -1:
        return None, start
    # Remove outer {{ and }}
    inner = text[start+2:end-2]
    return inner, end


def parse_template_params(inner):
    """
    Parse template parameters from the inner content (without outer braces).
    Returns (template_name, dict_of_params, list_of_positional_params).
    Handles nested templates by brace-counting when splitting on '|'.
    """
    # Split on '|' respecting nested braces and brackets
    parts = []
    current = []
    depth_brace = 0
    depth_bracket = 0
    for ch in inner:
        if ch == '{':
            depth_brace += 1
            current.append(ch)
        elif ch == '}':
            depth_brace -= 1
            current.append(ch)
        elif ch == '[':
            depth_bracket += 1
            current.append(ch)
        elif ch == ']':
            depth_bracket -= 1
            current.append(ch)
        elif ch == '|' and depth_brace == 0 and depth_bracket == 0:
            parts.append(''.join(current))
            current = []
        else:
            current.append(ch)
    parts.append(''.join(current))

    if not parts:
        return "", {}, []

    template_name = parts[0].strip()
    named_params = {}
    positional_params = []

    for part in parts[1:]:
        if '=' in part:
            # Check it's a real key=value (not inside nested template)
            eq_idx = part.index('=')
            key = part[:eq_idx].strip()
            value = part[eq_idx+1:].strip()
            # Only use as named param if key looks like a parameter name
            if key and re.match(r'^[\w\s\-]+$', key):
                named_params[key] = value
            else:
                positional_params.append(part.strip())
        else:
            positional_params.append(part.strip())

    return template_name, named_params, positional_params


def extract_all_templates(text):
    """
    Find all top-level templates in the text.
    Returns list of (start, end, template_name, named_params, positional_params).
    """
    templates = []
    i = 0
    while i < len(text) - 1:
        if text[i:i+2] == '{{':
            inner, end = extract_template_at(text, i)
            if inner is not None:
                name, params, positional = parse_template_params(inner)
                templates.append((i, end, name, params, positional))
                i = end
            else:
                i += 2
        else:
            i += 1
    return templates


def extract_infobox(templates):
    """
    Find the first template that looks like an infobox.
    Returns dict of properties or empty dict.
    """
    for start, end, name, params, positional in templates:
        name_lower = name.lower().strip()
        # Skip known non-infobox templates
        if name_lower in SKIP_TEMPLATES:
            continue
        # Skip templates with no named params (likely not infoboxes)
        if not params:
            continue
        # Skip very short template names that are just formatting
        if len(name_lower) <= 1:
            continue
        # This looks like an infobox - has named parameters
        return params
    return {}


def extract_descriptions(templates):
    """
    Find Quote/Description templates and extract text content.
    Returns list of description strings.
    """
    descriptions = []
    for start, end, name, params, positional in templates:
        name_lower = name.lower().strip()
        if name_lower in DESCRIPTION_TEMPLATES:
            # Try to get text from named params
            text = params.get("text", "") or params.get("1", "") or params.get("quote", "")
            if not text and positional:
                text = positional[0]
            if text:
                # Clean up the text - remove nested templates simply
                text = re.sub(r'\{\{[^}]*\}\}', '', text)
                text = text.strip()
                if text:
                    descriptions.append(text)
    return descriptions


def get_all_pages():
    """Get all page titles from the wiki."""
    print("Getting all wiki pages...")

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
    """Batch fetch page content, 50 pages per request."""
    print("Fetching page content in batches...")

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
                    continue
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
    """Classify a page into a directory based on title and categories."""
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


def clean_wikitext_value(text):
    """Clean a value extracted from a template parameter for display."""
    if not text:
        return ""
    # Convert wikilinks
    text = re.sub(r'\[\[([^|\]]+)\|([^\]]+)\]\]', r'\2', text)
    text = re.sub(r'\[\[([^\]]+)\]\]', r'\1', text)
    # Remove file/image links
    text = re.sub(r'\[\[(File|Image):[^\]]*\]\]', '', text)
    # Remove remaining templates lightly
    text = re.sub(r'\{\{[^}]*\}\}', '', text)
    # Remove HTML tags
    text = re.sub(r'<br\s*/?>', ', ', text)
    text = re.sub(r'<[^>]+>', '', text)
    # Clean whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def wikitext_to_markdown(text):
    """Convert wikitext body to Markdown (after templates have been extracted)."""
    if not text:
        return ""

    # Remove noinclude, includeonly tags
    text = re.sub(r'<noinclude>.*?</noinclude>', '', text, flags=re.DOTALL)
    text = re.sub(r'<includeonly>.*?</includeonly>', '', text, flags=re.DOTALL)

    # Remove HTML comments
    text = re.sub(r'<!--.*?-->', '', text, flags=re.DOTALL)

    # Remove tabber/gallery tags
    text = re.sub(r'<tabber>.*?</tabber>', '', text, flags=re.DOTALL)
    text = re.sub(r'<gallery[^>]*>.*?</gallery>', '', text, flags=re.DOTALL)

    # Handle <ref> tags - remove them
    text = re.sub(r'<ref[^>]*>.*?</ref>', '', text, flags=re.DOTALL)
    text = re.sub(r'<ref[^/]*/>', '', text)

    # Remove other HTML tags but keep content
    text = re.sub(r'<br\s*/?>', '\n', text)
    text = re.sub(r'<[^>]+>', '', text)

    # Headings
    text = re.sub(r'======\s*(.+?)\s*======', r'###### \1', text)
    text = re.sub(r'=====\s*(.+?)\s*=====', r'##### \1', text)
    text = re.sub(r'====\s*(.+?)\s*====', r'#### \1', text)
    text = re.sub(r'===\s*(.+?)\s*===', r'### \1', text)
    text = re.sub(r'==\s*(.+?)\s*==', r'## \1', text)

    # Bold and italic
    text = re.sub(r"'''(.+?)'''", r'**\1**', text)
    text = re.sub(r"''(.+?)''", r'*\1*', text)

    # Remove File/Image references (before link processing)
    text = re.sub(r'\[\[(File|Image):[^\]]*\]\]', '', text)

    # Remove categories
    text = re.sub(r'\[\[Category:[^\]]*\]\]', '', text)

    # Internal links with display text
    text = re.sub(r'\[\[([^|\]]+)\|([^\]]+)\]\]', r'[\2](\1)', text)
    # Internal links without display text
    text = re.sub(r'\[\[([^\]]+)\]\]', r'[\1](\1)', text)

    # External links
    text = re.sub(r'\[(\S+)\s+([^\]]+)\]', r'[\2](\1)', text)

    # Remove templates (now safe since we already extracted info)
    for _ in range(5):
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

    # Clean up table markup
    text = re.sub(r'\{\|[^}]*\|\}', '', text, flags=re.DOTALL)
    text = re.sub(r'^\{\|.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\|\}.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\|-.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\|.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^!.*$', '', text, flags=re.MULTILINE)

    # Clean up multiple blank lines
    text = re.sub(r'\n{3,}', '\n\n', text)

    # Remove DEFAULTSORT and similar
    text = re.sub(r'__[A-Z]+__', '', text)

    text = text.strip()
    return text


def process_page(title, raw_content, categories):
    """
    Process a single page: extract infobox, descriptions, then convert body.
    Returns the full markdown string for the page.
    """
    md_parts = []

    # Title
    md_parts.append(f"# {title}\n")

    # Categories
    if categories:
        md_parts.append(f"**Categories:** {', '.join(categories)}\n")

    md_parts.append("---\n")

    if not raw_content:
        return "\n".join(md_parts)

    # Extract templates from raw content
    templates = extract_all_templates(raw_content)

    # Extract infobox properties
    infobox = extract_infobox(templates)
    if infobox:
        md_parts.append("## Properties\n")
        md_parts.append("| Property | Value |")
        md_parts.append("|----------|-------|")
        for key, value in infobox.items():
            clean_val = clean_wikitext_value(value)
            if clean_val:  # Only show non-empty values
                # Escape pipe characters in value
                clean_val = clean_val.replace("|", "\\|")
                md_parts.append(f"| {key} | {clean_val} |")
        md_parts.append("")

    # Extract descriptions
    descriptions = extract_descriptions(templates)
    if descriptions:
        md_parts.append("## In-Game Description\n")
        for desc in descriptions:
            clean_desc = clean_wikitext_value(desc)
            if clean_desc:
                md_parts.append(f"> {clean_desc}\n")
        md_parts.append("")

    # Convert body text
    body = wikitext_to_markdown(raw_content)
    if body:
        md_parts.append("## Content\n")
        md_parts.append(body)

    return "\n".join(md_parts)


def sanitize_filename(title):
    """Convert a page title to a safe filename."""
    filename = title.replace(" ", "_")
    filename = re.sub(r'[<>:"/\\|?*]', '', filename)
    filename = filename.strip('_.')
    if not filename:
        filename = "untitled"
    return filename + ".md"


def write_files(all_content):
    """Write all pages as markdown files."""
    print("Writing markdown files...")

    # Create subdirectories
    for d in SUBDIRS:
        os.makedirs(os.path.join(OUTPUT_DIR, d), exist_ok=True)

    file_count = {d: 0 for d in SUBDIRS}
    file_map = {d: [] for d in SUBDIRS}

    for title, data in all_content.items():
        category_dir = classify_page(title, data["categories"])
        filename = sanitize_filename(title)
        filepath = os.path.join(OUTPUT_DIR, category_dir, filename)

        md_content = process_page(title, data["content"], data["categories"])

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
    """Generate README.md."""
    print("Generating README.md...")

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
    print("The Order: 1886 Wiki Scraper (Improved)")
    print("=" * 60)
    print(f"Output directory: {OUTPUT_DIR}")
    print()

    # Get all pages
    pages = get_all_pages()
    if not pages:
        print("ERROR: No pages found. Exiting.")
        sys.exit(1)

    # Fetch content
    all_content = fetch_page_content(pages)
    if not all_content:
        print("ERROR: No content fetched. Exiting.")
        sys.exit(1)

    # Classify and write files
    file_map = write_files(all_content)

    # Generate README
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
