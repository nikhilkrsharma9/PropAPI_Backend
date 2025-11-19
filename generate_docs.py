# generate_docs.py
import os
import subprocess

import django
from django.core.management import call_command

# 🔴 CHANGE THIS to your actual settings module
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "prop.settings")

django.setup()

DOCS_DIR = os.path.join(os.path.dirname(__file__), "docs")
HTML_DIR = os.path.join(DOCS_DIR, "html")

os.makedirs(DOCS_DIR, exist_ok=True)
os.makedirs(HTML_DIR, exist_ok=True)


def run_graph_models():
    """
    Generate architecture.png (Django models diagram).
    Requires: django-extensions + graphviz.
    """
    print("▶ Generating architecture.png with graph_models...")
    call_command("graph_models", "-a", "-o", os.path.join(DOCS_DIR, "architecture.png"))
    print("✅ architecture.png created.")


def run_spectacular():
    """
    Generate OpenAPI schema (API documentation).
    Requires: drf-spectacular configured in settings.
    """
    try:
        print("▶ Generating OpenAPI schema with spectacular...")
        call_command("spectacular", "--file", os.path.join(DOCS_DIR, "schema.yaml"))
        print("✅ schema.yaml created.")
    except Exception as e:
        print(f"⚠ spectacular failed (maybe not configured): {e}")


def run_pdoc():
    """
    Generate HTML docs for all Python modules using pdoc.
    This scans the current project folder.
    """
    print("▶ Generating HTML code documentation with pdoc...")
    # `.` = current folder; change if you want to limit to one package
    subprocess.run(
        ["pdoc", "-o", HTML_DIR, "prop"],
        check=False,  # don't crash the whole script if this fails
        shell=False,
    )
    print(f"✅ HTML docs generated in: {HTML_DIR}")


if __name__ == "__main__":
    print("=== Generating full project documentation ===")
    run_graph_models()
    run_spectacular()
    run_pdoc()
    print("🎉 Done. Open docs/html/index.html in your browser.")
