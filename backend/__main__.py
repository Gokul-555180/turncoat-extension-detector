"""Start the backend with: python -m backend"""

import os

from backend import config, create_app


def main() -> None:
    # The port can be changed because macOS often uses 5000 for AirPlay.
    port = int(os.environ.get("TURNCOAT_PORT", config.BACKEND_PORT))
    create_app().run(host=config.HOST, port=port)


if __name__ == "__main__":
    main()
