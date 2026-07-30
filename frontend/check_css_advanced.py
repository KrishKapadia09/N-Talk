import re

def analyze_css(filepath):
    print(f"Deeply analyzing {filepath}...")
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()
        
    # Strip comments to avoid false positives
    content_clean = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
    
    # 1. Parse media queries and rulesets
    # We will find all rulesets
    # To do this safely, we will trace braces
    braces_level = 0
    current_selector = ""
    current_body = ""
    in_media = False
    current_media = "global"
    
    rules = [] # list of (media, selector, body, start_pos)
    
    # Simple state machine to parse CSS rulesets
    i = 0
    n = len(content_clean)
    selector_start = 0
    body_start = 0
    
    while i < n:
        char = content_clean[i]
        if char == '{':
            if braces_level == 0:
                # We found the opening of a ruleset or media query
                current_selector = content_clean[selector_start:i].strip()
                body_start = i + 1
                if current_selector.startswith("@media"):
                    in_media = True
                    current_media = current_selector
                    braces_level = 1
                else:
                    braces_level = 1
            else:
                braces_level += 1
        elif char == '}':
            braces_level -= 1
            if braces_level == 0:
                if in_media:
                    # Closing of the media query
                    in_media = False
                    current_media = "global"
                else:
                    # Closing of a normal ruleset
                    body = content_clean[body_start:i].strip()
                    rules.append((current_media, current_selector, body))
                selector_start = i + 1
            elif braces_level == 1 and in_media:
                # Closing of a ruleset inside a media query
                body = content_clean[body_start:i].strip()
                rules.append((current_media, current_selector, body))
                selector_start = i + 1
        i += 1

    print(f"Total rulesets found: {len(rules)}")
    
    # 2. Check for duplicate selectors in the same media scope
    selector_by_media = {}
    for media, selector, body in rules:
        # Split selectors if grouped (e.g. .btn-primary, .btn-secondary)
        sub_selectors = [s.strip() for s in selector.split(",") if s.strip()]
        for sub in sub_selectors:
            key = (media, sub)
            if key not in selector_by_media:
                selector_by_media[key] = []
            selector_by_media[key].append(body)
            
    print("\n--- DUPLICATE SELECTORS IN THE SAME SCOPE ---")
    dup_count = 0
    for key, bodies in selector_by_media.items():
        if len(bodies) > 1:
            # Check if their bodies are identical or different
            print(f"Selector '{key[1]}' in scope '{key[0]}' appears {len(bodies)} times:")
            dup_count += 1
            
    if dup_count == 0:
        print("No duplicate selectors found in the same scope.")
        
    # 3. Check for duplicate declarations / properties inside each ruleset
    print("\n--- DUPLICATE PROPERTY DECLARATIONS INSIDE A RULESET ---")
    prop_dup_count = 0
    for media, selector, body in rules:
        # Parse declarations: split by ;
        declarations = [d.strip() for d in body.split(";") if d.strip()]
        props = {}
        for decl in declarations:
            if ":" in decl:
                prop_name, prop_val = decl.split(":", 1)
                prop_name = prop_name.strip().lower()
                prop_val = prop_val.strip()
                if prop_name not in props:
                    props[prop_name] = []
                props[prop_name].append(prop_val)
        
        for p, vals in props.items():
            if len(vals) > 1:
                # If they have different values, it's an override warning. If same, it's redundant.
                print(f"Selector '{selector}' ({media}): property '{p}' declared multiple times: {vals}")
                prop_dup_count += 1
                
    if prop_dup_count == 0:
        print("No duplicate property declarations found inside rulesets.")

if __name__ == "__main__":
    analyze_css("src/App.css")
