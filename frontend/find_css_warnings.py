import re

def check_css(filepath):
    print(f"Parsing {filepath} to find syntax issues or warnings...")
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    # 1. Check for unclosed braces or mismatched braces
    open_braces = content.count("{")
    close_braces = content.count("}")
    if open_braces != close_braces:
        print(f"WARNING: Brace count mismatch! Open: {open_braces}, Close: {close_braces}")
    else:
        print("Brace count matched.")

    # 2. Check for duplicate selectors
    # Simple regex to extract selectors (anything before { outside of braces)
    selectors = []
    # Strip comments
    clean_content = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
    
    # Mapped rules
    parts = clean_content.split("{")
    for idx, part in enumerate(parts[:-1]):
        # The selector is the text after the last } in the current part
        selector_text = part.split("}")[-1].strip()
        if selector_text and not selector_text.startswith("@"):
            # Split multiple selectors separated by comma
            sub_selectors = [s.strip() for s in selector_text.split(",")]
            for sub in sub_selectors:
                if sub:
                    selectors.append((sub, idx + 1))

    selector_counts = {}
    duplicates = []
    for s, line in selectors:
        if s in selector_counts:
            selector_counts[s].append(line)
            duplicates.append(s)
        else:
            selector_counts[s] = [line]

    if duplicates:
        print(f"Found duplicate selectors in App.css:")
        for s in set(duplicates):
            print(f"  - '{s}' appears at chunks: {selector_counts[s]}")
    else:
        print("No duplicate selectors found!")

if __name__ == "__main__":
    check_css("src/App.css")
