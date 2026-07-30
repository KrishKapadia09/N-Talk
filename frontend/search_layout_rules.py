with open("src/App.css", "r", encoding="utf-8") as f:
    content = f.read()

# Let's search for select rules that contain layout properties
import re
rules = re.findall(r"([^{}]+)\s*\{([^}]+)\}", content)

suspicious = []
for sel, body in rules:
    sel = sel.strip()
    body = body.strip()
    # Check if the selector is a generic tag selector (e.g., div, section, a, p, img, input, button)
    # or if it has generic style properties that restrict widths
    if (sel.startswith("div") or sel == "*" or sel.startswith("section") or sel.startswith("form") or sel == "html" or sel == "body") and "width" in body:
        suspicious.append((sel, body))
    if "max-width" in body or "width:" in body or "display: flex" in body or "display: grid" in body:
        if sel in ["*", "div", "section", "form", "main", "aside"]:
            suspicious.append((sel, body))

if suspicious:
    print("Found suspicious generic layout rules in App.css:")
    for sel, body in suspicious:
        print(f"Selector: {sel}\nStyles:\n{body}\n")
else:
    print("No suspicious generic layout rules found.")
