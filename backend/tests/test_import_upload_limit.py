"""A statement upload is refused at 5 MB without reading the rest of it."""
import pytest
from fastapi import HTTPException

from app.api import imports


class EndlessFile:
    """Acts like an upload that never ends; remembers how much was asked for."""

    def __init__(self):
        self.asked = []

    def read(self, size=-1):
        self.asked.append(size)
        if size is None or size < 0:
            raise AssertionError("read the whole upload")
        return b"x" * size


class Upload:
    def __init__(self, file):
        self.file = file
        self.filename = "big.csv"


def test_a_huge_upload_is_refused_after_reading_just_past_the_limit():
    endless = EndlessFile()
    with pytest.raises(HTTPException) as caught:
        imports.preview(Upload(endless), session=None)
    assert caught.value.status_code == 400
    assert endless.asked == [imports.MAX_UPLOAD_BYTES + 1]
