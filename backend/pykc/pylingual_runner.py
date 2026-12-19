"""Run the upstream CLI unchanged, retaining its machine-readable quality result."""
import importlib
import json
import os


def main():
    cli = importlib.import_module("pylingual.main")
    original = cli.decompile

    def checked_decompile(*args, **kwargs):
        result = original(*args, **kwargs)
        checks = result.equivalence_results
        passed = sum(bool(check.success) for check in checks)
        summary = {"checked": len(checks), "passed": passed,
                   "quality": ("equivalent" if passed == len(checks) else "partial") if checks else "unverified"}
        with open(os.environ["PYKC_QUALITY_PATH"], "w", encoding="utf-8") as stream:
            json.dump(summary, stream)
        return result

    cli.decompile = checked_decompile
    cli.main()


if __name__ == "__main__":
    main()
