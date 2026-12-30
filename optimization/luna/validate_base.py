import ast
import json
from pathlib import Path
import runpy
import sys


def main():
    folder = Path(sys.argv[1] if len(sys.argv)>1 else ".")
    docs = list((folder/"context").glob("*.md"))
    if not docs or any(not d.read_text().strip() for d in docs):
        raise ValueError("Missing or empty Markdown context")
    src = folder/"retrieve_context.py"
    if not any(isinstance(f, ast.FunctionDef) and f.name=="retrieval_function" for f in ast.parse(src.read_text()).body):
        raise ValueError("Missing retrieval function")
    get = runpy.run_path(str(src))["retrieval_function"]
    rows = json.loads((folder/"data/train.json").read_bytes())["detailed_results"]
    for row in rows:
        text = get(row["patient_symptoms"])
        if not (isinstance(text, str) and text.strip() and text==get(row["patient_symptoms"])):
            raise ValueError("Invalid or unstable retrieval")
    print("Validation passed",len(rows))


if __name__ == "__main__":
    main()
