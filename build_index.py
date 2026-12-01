"""
Rebuild the notes search index for your modules.
The app does this automatically when you add notes; use this after editing files by hand.

    python build_index.py              # all modules
    python build_index.py <module_id>  # one module
"""
import sys
from memory.long_term_db import init_db, list_modules
from agents.module_builder import rebuild_module_index

if __name__ == "__main__":
    init_db()
    wanted = sys.argv[1:] or None
    for m in list_modules():
        if wanted and m["module_id"] not in wanted:
            continue
        print(f"{m['name']} ({m['module_id']}): {rebuild_module_index(m['module_id'])} chunks")
