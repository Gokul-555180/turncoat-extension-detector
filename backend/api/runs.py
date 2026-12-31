import re
from pathlib import Path
from uuid import uuid4

from flask import current_app, request
from werkzeug.datastructures import FileStorage, MultiDict
from werkzeug.exceptions import NotFound, RequestEntityTooLarge
from werkzeug.formparser import FormDataParser

from backend import config
from backend.api import api
from backend.integrity.archive import check_archive
from backend.integrity.cleanup import delete_run_files, run_folder
from backend.integrity.errors import RejectedUpload, RejectionCode
from backend.integrity.manifest import read_identity
from backend.integrity.uploads import IncomingFile, megabytes, store_upload
from backend.models import FileRole, Mode
from backend.runs import queue_run, read_run

ROLES = {
    Mode.UPDATE: (FileRole.OLD, FileRole.NEW),
    Mode.FIRST_INSTALL: (FileRole.SINGLE,),
}
SHA256 = re.compile(r"[0-9a-f]{64}")
# Room for the form's text fields and separators.
FORM_OVERHEAD_BYTES = 64 * 1024


@api.post("/runs")
def create_run() -> tuple[dict[str, str], int]:
    """Accept the files only if every one of them passes every check."""
    database: Path = current_app.config["DATABASE"]
    upload_dir: Path = current_app.config["UPLOAD_DIR"]
    run_id = uuid4().hex
    folder = run_folder(upload_dir, run_id)
    folder.mkdir(parents=True)
    incoming: list[IncomingFile] = []
    try:
        form, files = _receive(folder, incoming)
        mode = _check_fields(form, files)
        accepted = []
        for role in ROLES[mode]:
            upload = store_upload(
                files[role].stream,
                role,
                files[role].filename or "",
                form[f"{role}_sha256"],
            )
            try:
                check_archive(upload.path)
                identity = read_identity(upload.path)
            except RejectedUpload as rejection:
                # An update check has two files, so say which one it was.
                raise RejectedUpload(
                    rejection.code, f"{upload.original_name}: {rejection.message}"
                ) from None
            accepted.append((upload, identity))
        queue_run(database, run_id, mode, accepted)
    except BaseException:
        # Windows cannot delete a file that is still open.
        try:
            for file in incoming:
                file.close()
        finally:
            delete_run_files(upload_dir, run_id)
        raise
    current_app.config["ON_RUN_QUEUED"]()
    return {"id": run_id, "status": "queued"}, 202


@api.get("/runs/<run_id>")
def get_run(run_id: str) -> dict[str, object]:
    run = read_run(current_app.config["DATABASE"], run_id)
    if run is None:
        raise NotFound("There is no check with this ID.")
    return run


def _receive(
    folder: Path, incoming: list[IncomingFile]
) -> tuple[MultiDict[str, str], MultiDict[str, FileStorage]]:
    def open_file(*_: object, **__: object) -> IncomingFile:
        file = IncomingFile(folder / f"incoming-{len(incoming)}")
        incoming.append(file)
        return file

    parser = FormDataParser(
        stream_factory=open_file,
        max_form_memory_size=FORM_OVERHEAD_BYTES,
        max_content_length=2 * config.MAX_UPLOAD_BYTES + FORM_OVERHEAD_BYTES,
        max_form_parts=10,
        silent=False,
    )
    try:
        _, form, files = parser.parse_from_environ(request.environ)
    except RequestEntityTooLarge:
        raise RejectedUpload(
            RejectionCode.TOO_LARGE,
            "This upload is too large. Each ZIP can be at most"
            f" {megabytes(config.MAX_UPLOAD_BYTES)}.",
        ) from None
    except ValueError:
        raise _invalid("The upload could not be read.") from None
    return form, files


def _check_fields(
    form: MultiDict[str, str], files: MultiDict[str, FileStorage]
) -> Mode:
    try:
        mode = Mode(form.get("mode", ""))
    except ValueError:
        raise _invalid('"mode" must be "update" or "first_install".') from None

    roles = ROLES[mode]
    for role in roles:
        if role not in files:
            raise _invalid(f'The "{role}" ZIP file is missing.')
        if not SHA256.fullmatch(form.get(f"{role}_sha256", "")):
            raise _invalid(f'"{role}_sha256" must be 64 lowercase hexadecimal characters.')
    expected_form = {"mode", *(f"{role}_sha256" for role in roles)}
    # Comparing the counts as well also catches a field that was sent twice.
    if (
        set(form) != expected_form
        or set(files) != set(roles)
        or len(list(form.items(multi=True))) != len(expected_form)
        or len(list(files.items(multi=True))) != len(roles)
    ):
        raise _invalid("The upload has unexpected or repeated fields.")
    return mode


def _invalid(message: str) -> RejectedUpload:
    return RejectedUpload(RejectionCode.INVALID_REQUEST, message)
