with open("src/App.css", "r", encoding="utf-8") as f:
    for idx, line in enumerate(f, start=1):
        if "btn" in line:
            print(f"{idx}: {line.strip()}")
