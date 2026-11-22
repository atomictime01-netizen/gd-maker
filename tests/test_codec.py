"""Codec: compressed <-> raw text <-> ordered pairs."""
import base64
import gzip
import zlib

import pytest

from gdmaker.ir import codec

# A header in the shape the 2.209 editor writes, including an empty value and empty pairs.
HEADER = "kS38,1_40_2_125|,kA13,0,kA14,,kA54,0,,,,,,,kA11,0"
TEXT = HEADER + ";1,1,2,225,3,15,155,1;1,8,2,765,3,15;"


def test_split_join_level_is_exact():
    header, objects = codec.split_level(TEXT)
    assert ("kA14", "") in header
    assert header.count(("", "")) == 3          # empty pairs survive (a dict would merge them)
    assert len(objects) == 2
    assert codec.join_level(header, objects) == TEXT


def test_encode_decode_roundtrip():
    enc = codec.encode(TEXT)
    assert ";" not in enc and "," not in enc
    assert codec.decode(enc) == TEXT
    assert codec.decode(TEXT) == TEXT            # raw text passes through


def test_decode_accepts_zlib_and_unpadded_base64():
    z = base64.urlsafe_b64encode(zlib.compress(TEXT.encode())).decode().rstrip("=")
    assert codec.decode(z) == TEXT
    g = base64.urlsafe_b64encode(gzip.compress(TEXT.encode())).decode().rstrip("=")
    assert codec.decode(g) == TEXT


@pytest.mark.parametrize("value, text", [(15.0, "15"), (0.1, "0.1"), (-30.0, "-30"), (465.5, "465.5"),
                                         (1 / 3, repr(1 / 3))])
def test_format_number_is_shortest_exact(value, text):
    assert codec.format_number(value) == text
    assert float(codec.format_number(value)) == value


def test_format_number_rejects_nan():
    with pytest.raises(ValueError):
        codec.format_number(float("nan"))


def test_odd_token_count_gets_empty_value():
    assert codec.split_pairs("1,8,2") == (("1", "8"), ("2", ""))
