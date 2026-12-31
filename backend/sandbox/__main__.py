"""Check whether this computer can run extensions: python -m backend.sandbox"""

import sys

from backend.sandbox.machine import check_machine


def main() -> None:
    ready = True
    for check in check_machine(start_browser=True):
        print(f"{'MISSING' if check.problem else 'OK':<8}{check.name}")
        if check.problem:
            ready = False
            print(f"{'':<8}{check.problem}")
    if not ready:
        sys.exit("\nThis computer cannot run extensions yet. File checks still work.")
    print("\nThis computer can run extensions in the sandbox.")


if __name__ == "__main__":
    main()
