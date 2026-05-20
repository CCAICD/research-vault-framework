"""
Link Cleaner for Zotero-BibTeX → Source Markdown Sync.

Cleans extracted Markdown body text from MinerU or other parsers:
- Removes external markdown links (keeps text)
- Removes image references
- Removes wiki-links (keeps display text)
- Strips bare URLs
- Preserves DOI strings
- Removes reference-style link definitions
"""

import re
import logging

logger = logging.getLogger(__name__)

# Patterns for link/image cleaning

# [text](url) -> text
MD_LINK_RE = re.compile(r"\[([^\]]*?)\]\(https?://[^\)]+\)")

# ![alt](url) -> (removed entirely)
MD_IMAGE_RE = re.compile(r"!\[([^\]]*?)\]\([^\)]+\)")

# ![[filename.png]] or ![[filename.png|500]] -> (removed entirely)
WIKI_IMAGE_RE = re.compile(r"!\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")

# [[Note]] or [[Note|display]] -> display (or Note if no display)
WIKI_LINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")

# <a href="url">text</a> -> text
HTML_LINK_RE = re.compile(r'<a\s+[^>]*href\s*=\s*["\'][^"\']*["\'][^>]*>(.*?)</a>', re.IGNORECASE)

# <img ... /> -> (removed entirely)
HTML_IMG_RE = re.compile(r'<img\s+[^>]*/?\s*>', re.IGNORECASE)

# Bare URLs
BARE_URL_RE = re.compile(
    r'(?<!\()(?:https?://|www\.)[^\s<>"\')\]]+',
    re.IGNORECASE,
)

# Reference-style link definitions: [ref]: url
REF_DEF_RE = re.compile(r'^\s*\[([^\]]+)\]:\s*(?:https?://|www\.)\S+\s*$', re.MULTILINE)

# Reference-style usage: [text][ref] -> text
REF_USE_RE = re.compile(r"\[([^\]]*?)\]\[([^\]]*?)\]")

# DOI pattern (preserve these)
DOI_RE = re.compile(r'\b10\.\d{4,}/[^\s]+')


def clean_markdown_body(body: str) -> tuple[str, dict[str, int]]:
    """Clean a Markdown body by removing links, images, and bare URLs.

    Does NOT modify YAML frontmatter (caller must separate first).

    Returns:
        (cleaned_body, stats_dict)
        stats includes counts of each type removed.
    """
    stats: dict[str, int] = {
        "links_removed": 0,
        "images_removed": 0,
        "wiki_images_removed": 0,
        "wiki_links_cleaned": 0,
        "html_links_cleaned": 0,
        "html_images_removed": 0,
        "bare_urls_removed": 0,
        "ref_defs_removed": 0,
        "ref_uses_cleaned": 0,
    }

    original = body
    cleaned = body

    # Step 1: Remove reference definitions first (before cleaning usage)
    defs_removed = 0
    while True:
        match = REF_DEF_RE.search(cleaned)
        if not match:
            break
        cleaned = cleaned[:match.start()] + cleaned[match.end():]
        defs_removed += 1
    stats["ref_defs_removed"] = defs_removed

    # Step 2: Remove markdown images ![](url)
    imgs_before = len(MD_IMAGE_RE.findall(cleaned))
    cleaned = MD_IMAGE_RE.sub("", cleaned)
    stats["images_removed"] = imgs_before

    # Step 3: Remove wiki images ![[file.png]]
    wiki_imgs_before = len(WIKI_IMAGE_RE.findall(cleaned))
    cleaned = WIKI_IMAGE_RE.sub("", cleaned)
    stats["wiki_images_removed"] = wiki_imgs_before

    # Step 4: Remove HTML img tags
    html_imgs_before = len(HTML_IMG_RE.findall(cleaned))
    cleaned = HTML_IMG_RE.sub("", cleaned)
    stats["html_images_removed"] = html_imgs_before

    # Step 5: Clean reference-style usage [text][ref] -> text
    ref_uses = 0
    cleaned = REF_USE_RE.sub(lambda m: m.group(1) or "", cleaned)
    # Count them from original
    stats["ref_uses_cleaned"] = len(REF_USE_RE.findall(original))

    # Step 6: Markdown links [text](url) -> text
    links_before = len(MD_LINK_RE.findall(cleaned))
    cleaned = MD_LINK_RE.sub(r"\1", cleaned)
    stats["links_removed"] = links_before

    # Step 7: Wiki links [[Note]] or [[Note|display]]
    wiki_links_before = len(WIKI_LINK_RE.findall(cleaned))
    cleaned = WIKI_LINK_RE.sub(lambda m: m.group(2) or m.group(1), cleaned)
    stats["wiki_links_cleaned"] = wiki_links_before

    # Step 8: HTML links <a href>text</a> -> text
    html_links_before = len(HTML_LINK_RE.findall(cleaned))
    cleaned = HTML_LINK_RE.sub(r"\1", cleaned)
    stats["html_links_cleaned"] = html_links_before

    # Step 9: Remove bare URLs (but keep DOIs)
    # First, protect DOIs
    doi_placeholders: dict[str, str] = {}
    doi_counter = 0

    def _protect_doi(match: re.Match[str]) -> str:
        nonlocal doi_counter
        placeholder = f"__DOI_PLACEHOLDER_{doi_counter}__"
        doi_placeholders[placeholder] = match.group(0)
        doi_counter += 1
        return placeholder

    cleaned = DOI_RE.sub(_protect_doi, cleaned)

    # Remove bare URLs
    urls_before = len(BARE_URL_RE.findall(cleaned))
    cleaned = BARE_URL_RE.sub("", cleaned)
    stats["bare_urls_removed"] = urls_before

    # Restore DOIs
    for placeholder, doi in doi_placeholders.items():
        cleaned = cleaned.replace(placeholder, doi)

    # Clean up extra blank lines (max 2 consecutive)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

    # Remove trailing whitespace on lines
    cleaned = re.sub(r"[ \t]+$", "", cleaned, flags=re.MULTILINE)

    logger.debug(
        "Link cleaning stats: links=%d, images=%d, wiki_images=%d, "
        "wiki_links=%d, bare_urls=%d, ref_defs=%d",
        stats["links_removed"],
        stats["images_removed"],
        stats["wiki_images_removed"],
        stats["wiki_links_cleaned"],
        stats["bare_urls_removed"],
        stats["ref_defs_removed"],
    )

    return cleaned.strip(), stats


def extract_body_from_full_md(full_md_content: str) -> str:
    """Extract the body from a full.md (MinerU output).

    MinerU full.md includes YAML-like frontmatter for the document metadata.
    We extract only the body portion, excluding MinerU's own metadata block.
    """
    # MinerU full.md might have its own frontmatter or not
    # Handle both cases
    fm_match = re.match(r"^---\s*\n.*?\n---\s*\n", full_md_content, re.DOTALL)
    if fm_match:
        body = full_md_content[fm_match.end():]
    else:
        body = full_md_content

    return body.strip()
