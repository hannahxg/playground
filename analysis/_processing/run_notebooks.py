"""Execute and save analysis notebooks using the isolated project interpreter."""
from pathlib import Path
import argparse
import os
import sys
import time
import traceback

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_support import configure_runtime, write_json

PROCESSING_DIR = configure_runtime(ANALYSIS_DIR)
os.environ["JUPYTER_PATH"] = str(Path(sys.prefix) / "share/jupyter")
# Keep kernel startup's temporary files in the project as well.
temp_dir = PROCESSING_DIR / "tmp"
temp_dir.mkdir(exist_ok=True)
os.environ["TEMP"] = os.environ["TMP"] = str(temp_dir)

import nbformat
from nbclient import NotebookClient


def install_local_kernel():
    destination = Path(sys.prefix) / "share/jupyter/kernels/playground-project/kernel.json"
    write_json(destination, {
        "argv": [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
        "display_name": "Playground Project (Python 3.12)", "language": "python",
        "metadata": {"debugger": True},
    })


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("notebooks", nargs="*", default=["image_analysis.ipynb", "audio_analysis.ipynb"])
    args = parser.parse_args()
    install_local_kernel()
    for filename in args.notebooks:
        print("Starting", filename, flush=True)
        path = ANALYSIS_DIR / filename
        notebook = nbformat.read(path, as_version=4)
        started = time.monotonic()

        def on_cell_start(cell, cell_index):
            if cell.cell_type == "code":
                print(f"{filename}: running cell {cell_index + 1}/{len(notebook.cells)}", flush=True)

        client = NotebookClient(
            notebook, timeout=1800, kernel_name="playground-project", allow_errors=False,
            resources={"metadata": {"path": str(ANALYSIS_DIR)}},
            on_cell_start=on_cell_start, iopub_timeout=300,
        )
        try:
            client.execute()
        except BaseException as error:
            write_json(PROCESSING_DIR / "reports" / (path.stem + "_execution.json"), {
                "success": False, "error": str(error), "traceback": traceback.format_exc(),
                "seconds": time.monotonic() - started,
            })
            raise
        finally:
            nbformat.write(notebook, path)
        elapsed = time.monotonic() - started
        write_json(PROCESSING_DIR / "reports" / (path.stem + "_execution.json"), {
            "success": True, "seconds": elapsed,
            "executed_code_cells": sum(c.cell_type == "code" for c in notebook.cells),
        })
        print(f"Saved executed {filename} ({elapsed:.1f} s)", flush=True)


if __name__ == "__main__":
    main()
