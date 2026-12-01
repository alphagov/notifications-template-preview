import base64
import io
import logging
import re
import uuid
from io import BytesIO
from unittest.mock import ANY, MagicMock, call

import pymupdf
import pypdf
import pytest
from flask import url_for
from pypdf.errors import PdfReadError
from reportlab.lib.colors import black, grey, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app.precompiled import (
    A4_WIDTH,
    ADDRESS_BOUNDING_BOX,
    NOTIFY_TAG_BOUNDING_BOX,
    NOTIFY_TAG_TEXT,
    NotifyCanvas,
    _no_intersect_with_notify_tag_bbox,
    _warn_if_filesize_has_grown,
    add_address_to_precompiled_letter,
    add_notify_tag_to_letter,
    check_notify_tag_area,
    extract_address_block,
    get_invalid_pages_with_message,
    is_notify_tag_present,
    log_metadata_for_letter,
    redact_target_bounding_box,
    rewrite_address_block,
)
from tests.pdf_consts import (
    a3_size,
    a5_size,
    address_block_repeated_on_second_page,
    address_margin,
    address_where_paragraphs_do_not_match_visual_order,
    address_with_large_space_in_a_line,
    address_with_multiple_unusual_coordinates,
    address_with_unusual_coordinates,
    already_has_notify_tag,
    bad_postcode,
    blank_page,
    blank_with_2_line_address,
    blank_with_8_line_address,
    blank_with_address,
    content_up_to_boundary_edges,
    example_dwp_pdf,
    hackney_sample,
    international_bfpo,
    invalid_address_character,
    invalid_address_line_1,
    invalid_address_line_2,
    landscape_oriented_page,
    landscape_rotated_page,
    multi_page_pdf,
    no_colour,
    no_fixed_abode,
    no_resources_on_last_page,
    non_uk_address,
    not_pdf,
    notify_encroachment_in_notify_tag_bounding_box,
    notify_tag_encroachment_outside_notify_tag_bbox,
    notify_tag_on_first_page,
    notify_tags_on_page_2_and_4,
    pdf_with_no_metadata,
    portrait_rotated_page,
    repeated_address_block,
    valid_letter,
)


@pytest.mark.parametrize(
    "endpoint, kwargs",
    [
        ("precompiled_blueprint.sanitise_precompiled_letter", {}),
        (
            "precompiled_blueprint.overlay_template_png_for_page",
            {"is_first_page": "true"},
        ),
        ("precompiled_blueprint.overlay_template_pdf", {}),
    ],
)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Token not-the-actual-token"}])
def test_endpoints_rejects_if_not_authenticated(client, headers, endpoint, kwargs):
    resp = client.post(url_for(endpoint, **kwargs), data={}, headers=headers)
    assert resp.status_code == 401


def test_add_notify_tag_to_letter(mocker):
    pdf_original = pypdf.PdfReader(BytesIO(multi_page_pdf))

    assert "NOTIFY" not in pdf_original.pages[0].extract_text()

    pdf_page = add_notify_tag_to_letter(BytesIO(multi_page_pdf))

    pdf_new = pypdf.PdfReader(BytesIO(pdf_page.read()))

    assert len(pdf_new.pages) == len(pdf_original.pages)
    assert pdf_new.pages[0].extract_text() != pdf_original.pages[0].extract_text()
    assert "NOTIFY" in pdf_new.pages[0].extract_text()
    assert pdf_new.pages[1].extract_text() == pdf_original.pages[1].extract_text()
    assert pdf_new.pages[2].extract_text() == pdf_original.pages[2].extract_text()
    assert pdf_new.pages[3].extract_text() == pdf_original.pages[3].extract_text()


def test_add_notify_tag_to_letter_correct_margins(mocker):
    pdf_original = pypdf.PdfReader(BytesIO(multi_page_pdf))

    can = NotifyCanvas(white)
    can.drawString = MagicMock(return_value=3)

    mocker.patch("app.precompiled.NotifyCanvas", return_value=can)

    # It fails because we are mocking but by that time the drawString method has been called so just carry on
    try:
        add_notify_tag_to_letter(BytesIO(multi_page_pdf))
    except Exception:
        pass

    mm_from_top_of_the_page = 1.8
    mm_from_left_of_page = 1.8
    font_size = 6

    x = mm_from_left_of_page * mm

    y = float(pdf_original.pages[0].mediabox[3]) - (float(mm_from_top_of_the_page * mm + font_size))

    assert len(can.drawString.call_args_list) == 1
    positional_args = can.drawString.call_args[0]
    assert len(positional_args) == 3
    assert positional_args[0] == pytest.approx(x, 0.01)  # cope with rounding error
    assert positional_args[1] == y
    assert positional_args[2] == "NOTIFY"


def test_get_invalid_pages_blank_page(client):
    packet = io.BytesIO()
    cv = canvas.Canvas(packet, pagesize=A4)
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)
    cv.save()
    packet.seek(0)

    assert get_invalid_pages_with_message(packet) == ("", [])


def test_get_invalid_pages_black_bottom_corner(client):
    packet = io.BytesIO()
    cv = canvas.Canvas(packet, pagesize=A4)
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)
    cv.setStrokeColor(black)
    cv.setFillColor(black)
    cv.rect(0, 0, 10, 10, stroke=1, fill=1)
    cv.save()
    packet.seek(0)

    assert get_invalid_pages_with_message(packet) == (
        "content-outside-printable-area",
        [1],
    )


def test_get_invalid_pages_grey_bottom_corner(client):
    packet = io.BytesIO()
    cv = canvas.Canvas(packet, pagesize=A4)
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)
    cv.setStrokeColor(grey)
    cv.setFillColor(grey)
    cv.rect(0, 0, 10, 10, stroke=1, fill=1)
    cv.save()
    packet.seek(0)

    assert get_invalid_pages_with_message(packet) == (
        "content-outside-printable-area",
        [1],
    )


def test_get_invalid_pages_blank_multi_page(client):
    packet = io.BytesIO()
    cv = canvas.Canvas(packet, pagesize=A4)
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)
    cv.showPage()
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)
    cv.save()
    packet.seek(0)

    assert get_invalid_pages_with_message(packet) == ("", [])


@pytest.mark.parametrize(
    "x, y, expected_failed",
    [
        # four corners
        (0, 0, True),
        (0, 830, True),
        (590, 0, True),
        (590, 830, True),
        # middle of page
        (200, 400, False),
        # middle of right margin is not okay
        (590, 400, True),
        # middle of left margin is not okay
        (0, 400, True),
    ],
)
def test_get_invalid_pages_second_page(x, y, expected_failed, client):
    packet = io.BytesIO()
    cv = canvas.Canvas(packet, pagesize=A4)
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)
    cv.showPage()
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)
    cv.setStrokeColor(black)
    cv.setFillColor(black)

    cv.rect(x, y, 5, 5, stroke=1, fill=1)

    cv.save()
    packet.seek(0)

    if expected_failed:
        assert get_invalid_pages_with_message(packet) == (
            "content-outside-printable-area",
            [2],
        )
    else:
        assert get_invalid_pages_with_message(packet) == ("", [])


@pytest.mark.parametrize(
    "x, y, page, expected_message",
    [
        (0, 0, 1, ("content-outside-printable-area", [1])),
        (200, 200, 1, ("", [])),
        (590, 830, 1, ("content-outside-printable-area", [1])),
        (0, 200, 1, ("content-outside-printable-area", [1])),
        (0, 830, 1, ("content-outside-printable-area", [1])),
        (200, 0, 1, ("content-outside-printable-area", [1])),
        (590, 0, 1, ("content-outside-printable-area", [1])),
        (590, 200, 1, ("content-outside-printable-area", [1])),
        # under the citizen address block:
        (24.6 * mm, (297 - 90) * mm, 1, ("content-outside-printable-area", [1])),
        (24.6 * mm, (297 - 90) * mm, 2, ("", [])),  # Same place on page 2 should be ok
        (
            24.6 * mm,
            (297 - 39) * mm,
            1,
            ("content-outside-printable-area", [1]),
        ),  # under the logo
        (24.6 * mm, (297 - 39) * mm, 2, ("", [])),  # Same place on page 2 should be ok
        (0, 0, 2, ("content-outside-printable-area", [2])),
        (200, 200, 2, ("", [])),
        (590, 830, 2, ("content-outside-printable-area", [2])),
        (0, 200, 2, ("content-outside-printable-area", [2])),
        (0, 830, 2, ("content-outside-printable-area", [2])),
        (200, 0, 2, ("content-outside-printable-area", [2])),
        (590, 0, 2, ("content-outside-printable-area", [2])),
        (590, 200, 2, ("content-outside-printable-area", [2])),
    ],
)
def test_get_invalid_pages_black_text(client, x, y, page, expected_message):
    packet = io.BytesIO()
    cv = canvas.Canvas(packet, pagesize=A4)
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)

    if page > 1:
        cv.showPage()

    cv.setStrokeColor(black)
    cv.setFillColor(black)
    cv.drawString(x, y, "This is a test string used to detect non white on a page")

    cv.save()
    packet.seek(0)
    assert get_invalid_pages_with_message(packet) == expected_message


def test_get_invalid_pages_address_margin(client):
    packet = io.BytesIO()
    cv = canvas.Canvas(packet, pagesize=A4)
    cv.setStrokeColor(white)
    cv.setFillColor(white)
    cv.rect(0, 0, 1000, 1000, stroke=1, fill=1)

    cv.setStrokeColor(black)
    cv.setFillColor(black)

    # This rectangle is the address margin, but 1 mm smaller on each side to account for aliasing
    cv.rect(121 * mm, 203 * mm, 4 * mm, 64 * mm, stroke=1, fill=1)

    cv.save()
    packet.seek(0)

    assert get_invalid_pages_with_message(packet) == (
        "content-outside-printable-area",
        [1],
    )


@pytest.mark.parametrize(
    "pdf",
    [a3_size, a5_size, landscape_oriented_page, landscape_rotated_page],
    ids=["a3_size", "a5_size", "landscape_oriented_page", "landscape_rotated_page"],
)
def test_get_invalid_pages_not_a4_oriented(pdf, client):
    message, invalid_pages = get_invalid_pages_with_message(BytesIO(pdf))
    assert message == "letter-not-a4-portrait-oriented"
    assert invalid_pages == [1]


def test_get_invalid_pages_is_ok_with_landscape_pages_that_are_rotated(client):
    # the page is orientated landscape but rotated 90º - all the text is sideways but it's still portrait
    message, invalid_pages = get_invalid_pages_with_message(BytesIO(portrait_rotated_page))
    assert message == ""
    assert invalid_pages == []


def test_get_invalid_pages_ignores_notify_tags_on_page_1(client):
    message, invalid_pages = get_invalid_pages_with_message(BytesIO(already_has_notify_tag))
    assert message == ""
    assert invalid_pages == []


def test_get_invalid_pages_content_up_to_boundary_edges(client):
    # This uses a 1 page PDF that has colour filling all of the printable areas to test for unintentional
    # changes to the valid boundaries
    message, invalid_pages = get_invalid_pages_with_message(BytesIO(content_up_to_boundary_edges))
    assert message == ""
    assert invalid_pages == []


def test_get_invalid_pages_rejects_later_pages_with_notify_tags(client):
    message, invalid_pages = get_invalid_pages_with_message(BytesIO(notify_tags_on_page_2_and_4))
    assert message == "notify-tag-found-in-content"
    assert invalid_pages == [2, 4]


def test_overlay_template_png_for_page_not_encoded(client, auth_header):
    response = client.post(
        url_for("precompiled_blueprint.overlay_template_png_for_page", is_first_page="true"),
        data=None,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    ["params", "expected_first_page"],
    [
        ({"page_number": "1"}, True),
        ({"page_number": "2"}, False),
        ({"is_first_page": "true"}, True),
        ({"is_first_page": "anything_else"}, False),
        ({"is_first_page": ""}, False),
        ({"page_number": 1, "is_first_page": "true"}, True),  # is_first_page takes priority
        ({"page_number": "1", "is_an_attachment": True}, False),  # attachment doesn't mandate address block
    ],
)
def test_overlay_template_png_for_page_checks_if_first_page(client, auth_header, mocker, params, expected_first_page):
    mock_png_from_pdf = mocker.patch("app.precompiled.png_from_pdf", return_value=BytesIO(b"\x00"))
    mock_colour = mocker.patch("app.precompiled._colour_no_print_areas_of_single_page_pdf_in_red")

    response = client.post(
        url_for("precompiled_blueprint.overlay_template_png_for_page", **params),
        data=b"1234",
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 200
    mock_colour.assert_called_once_with(ANY, is_first_page=expected_first_page)
    mock_png_from_pdf.assert_called_once_with(mock_colour.return_value, page_number=1)


def test_overlay_template_png_for_page_errors_if_not_a_pdf(client, auth_header):
    resp = client.post(
        url_for("precompiled_blueprint.overlay_template_png_for_page", is_first_page="true"),
        data=not_pdf,
        headers=auth_header,
    )
    assert resp.status_code == 400


def test_overlay_template_png_for_page_errors_if_multi_page_pdf(client, auth_header):
    resp = client.post(
        url_for("precompiled_blueprint.overlay_template_png_for_page", is_first_page="true"),
        data=multi_page_pdf,
        headers=auth_header,
    )
    assert resp.status_code == 400


def test_overlay_template_pdf_errors_if_no_content(client, auth_header):
    resp = client.post(url_for("precompiled_blueprint.overlay_template_pdf"), headers=auth_header)
    assert resp.status_code == 400
    assert resp.json["message"] == "no data received in POST"


def test_overlay_template_pdf_errors_if_request_args_provided(client, auth_header):
    resp = client.post(
        url_for("precompiled_blueprint.overlay_template_pdf", is_first_page=True),
        data=b"1234",
        headers=auth_header,
    )
    assert resp.status_code == 400
    assert "Did not expect any args" in resp.json["message"]


def test_overlay_template_pdf_colours_pages_in_red(client, auth_header, mocker):
    mock_colour = mocker.patch("app.precompiled._colour_no_print_areas_of_page_in_red")
    resp = client.post(
        url_for("precompiled_blueprint.overlay_template_pdf"),
        data=multi_page_pdf,
        headers=auth_header,
    )
    assert resp.status_code == 200

    assert mock_colour.call_args_list == [call(ANY, is_first_page=True)] + [call(ANY, is_first_page=False)] * 9


def test_precompiled_sanitise_pdf_without_notify_tag(client, auth_header):
    assert not is_notify_tag_present(BytesIO(blank_with_address))

    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter"),
        data=blank_with_address,
        headers={"Content-type": "application/json", **auth_header},
    )
    assert response.status_code == 200
    assert response.json == {
        "message": None,
        "file": ANY,
        "page_count": 1,
        "recipient_address": "Queen Elizabeth\nBuckingham Palace\nLondon\nSW1 1AA",
        "invalid_pages": None,
    }

    pdf = BytesIO(base64.b64decode(response.json["file"].encode()))
    assert is_notify_tag_present(pdf)
    assert extract_address_block(pdf).normalised == ("Queen Elizabeth\nBuckingham Palace\nLondon\nSW1 1AA")


def test_precompiled_sanitise_pdf_for_an_attachment(client, auth_header, mocker):
    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + "?is_an_attachment=true",
        data=blank_with_address,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 200
    assert response.json == {
        "message": None,
        "file": ANY,
        "page_count": 1,
        "recipient_address": None,
        "invalid_pages": None,
    }

    pdf = BytesIO(base64.b64decode(response.json["file"].encode()))
    assert not is_notify_tag_present(pdf)


def test_precompiled_sanitise_pdf_with_notify_tag(client, auth_header):
    assert is_notify_tag_present(BytesIO(notify_tag_on_first_page))

    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter"),
        data=notify_tag_on_first_page,
        headers={"Content-type": "application/json", **auth_header},
    )
    assert response.status_code == 200
    assert response.json == {
        "message": None,
        "file": ANY,
        "page_count": 1,
        "recipient_address": "Queen Elizabeth\nBuckingham Palace\nLondon\nSW1 1AA",
        "invalid_pages": None,
    }

    pdf = BytesIO(base64.b64decode(response.json["file"].encode()))
    assert is_notify_tag_present(pdf)


@pytest.mark.parametrize(
    "query_string",
    (
        "",
        "?is_an_attachment=true",
    ),
)
def test_precompiled_sanitise_pdf_with_colour_outside_boundaries_returns_400(client, auth_header, query_string):
    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + query_string,
        data=no_colour,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 400
    assert response.json == {
        "page_count": 2,
        "recipient_address": None,
        "message": "content-outside-printable-area",
        "invalid_pages": [1, 2],
        "file": None,
    }


def test_precompiled_sanitise_pdf_with_colour_in_address_margin_returns_400(client, auth_header, mocker):
    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter"),
        data=address_margin,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 400
    assert response.json == {
        "page_count": 1,
        "recipient_address": None,
        "message": "content-outside-printable-area",
        "invalid_pages": [1],
        "file": None,
    }


def test_precompiled_sanitise_pdf_with_colour_in_address_margin_ok_for_attachments(client, auth_header, mocker):
    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + "?is_an_attachment=true",
        data=address_margin,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 200
    assert response.json == {
        "message": None,
        "file": ANY,
        "page_count": 1,
        "recipient_address": None,
        "invalid_pages": None,
    }


@pytest.mark.parametrize(
    "is_an_attachment",
    (
        "",
        "?is_an_attachment=true",
    ),
)
def test_precompiled_sanitise_pdf_that_is_too_long_returns_400(client, auth_header, mocker, is_an_attachment):
    mocker.patch("app.precompiled.pdf_page_count", return_value=11)
    mocker.patch("app.precompiled.is_letter_too_long", return_value=True)
    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + is_an_attachment,
        data=address_margin,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 400
    assert response.json == {
        "page_count": 11,
        "recipient_address": None,
        "message": "letter-too-long",
        "invalid_pages": None,
        "file": None,
    }


@pytest.mark.parametrize(
    "is_an_attachment",
    (
        "",
        "?is_an_attachment=true",
    ),
)
@pytest.mark.parametrize("exception", [KeyError("/Resources"), PdfReadError("error"), Exception()])
def test_precompiled_sanitise_pdf_that_with_an_unknown_error_raised_returns_400(
    client, auth_header, mocker, exception, is_an_attachment
):
    mocker.patch("app.precompiled.get_invalid_pages_with_message", side_effect=exception)

    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + is_an_attachment,
        data=address_margin,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 400
    assert response.json == {
        "page_count": None,
        "recipient_address": None,
        "message": "unable-to-read-the-file",
        "invalid_pages": None,
        "file": None,
    }


def test_sanitise_precompiled_letter_with_missing_address_returns_400(client, auth_header):
    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter"),
        data=blank_page,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 400
    assert response.json == {
        "page_count": 1,
        "recipient_address": None,
        "message": "address-is-empty",
        "invalid_pages": [1],
        "file": None,
    }


@pytest.mark.parametrize("file", (blank_page, bad_postcode))
def test_sanitise_precompiled_letter_with_missing_or_wrong_address_ok_for_an_attachment(client, auth_header, file):
    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + "?is_an_attachment=true",
        data=file,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 200
    assert response.json == {
        "message": None,
        "file": ANY,
        "page_count": 1,
        "recipient_address": None,
        "invalid_pages": None,
    }


@pytest.mark.parametrize(
    "file, allow_international, expected_error_message",
    (
        (bad_postcode, "", "not-a-real-uk-postcode"),
        (bad_postcode, "true", "not-a-real-uk-postcode-or-country"),
        (non_uk_address, "", "cant-send-international-letters"),
        (blank_with_2_line_address, "", "not-enough-address-lines"),
        (blank_with_8_line_address, "", "too-many-address-lines"),
        (invalid_address_character, "", "invalid-char-in-address"),
        (no_fixed_abode, "", "no-fixed-abode-address"),
        (international_bfpo, "", "has-country-for-bfpo-address"),
        (invalid_address_line_1, "", "invalid-address-line-1-or-2"),
        (invalid_address_line_2, "", "invalid-address-line-1-or-2"),
    ),
)
def test_sanitise_precompiled_letter_with_bad_address_returns_400(
    client,
    auth_header,
    file,
    allow_international,
    expected_error_message,
):
    response = client.post(
        url_for(
            "precompiled_blueprint.sanitise_precompiled_letter",
            allow_international_letters=allow_international,
        ),
        data=file,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 400
    assert response.json == {
        "page_count": 1,
        "recipient_address": None,
        "message": expected_error_message,
        "invalid_pages": [1],
        "file": None,
    }


@pytest.mark.parametrize(
    "file",
    [
        valid_letter,
        pdf_with_no_metadata,
    ],
    ids=["valid_letter", "pdf_with_no_metadata"],
)
def test_log_metadata_for_letter(
    client,
    file,
    mocker,
):
    logger = mocker.patch("app.precompiled.current_app.logger.info")
    log_metadata_for_letter(BytesIO(file), "filename")
    assert logger.called


def test_is_notify_tag_present_finds_notify_tag():
    assert is_notify_tag_present(BytesIO(notify_tag_on_first_page)) is True


def test_is_notify_tag_present():
    assert is_notify_tag_present(BytesIO(blank_page)) is False


def test_is_notify_tag_calls_extract_with_wider_numbers(mocker):
    mock_extract = mocker.patch("app.precompiled._extract_text_from_first_page_of_pdf")
    pdf = MagicMock()

    is_notify_tag_present(pdf)

    mock_extract.assert_called_once_with(pdf, pymupdf.Rect(0.0, 0.0, 15.191 * mm, 6.149 * mm))


@pytest.mark.parametrize(
    ["pdf_data", "address_snippet"],
    [(example_dwp_pdf, "testington"), (valid_letter, "buckingham palace")],
    ids=["example_dwp_pdf", "valid_letter"],
)
def test_rewrite_address_block_end_to_end(pdf_data, address_snippet, client):
    new_pdf, address = rewrite_address_block(
        BytesIO(pdf_data),
        page_count=1,
        allow_international_letters=False,
        filename="file",
    )
    assert address == extract_address_block(new_pdf).raw_address
    assert address_snippet in address.lower()


def test_extract_address_block(client):
    assert extract_address_block(BytesIO(example_dwp_pdf)).raw_address == "\n".join(
        [
            "MR J DOE",
            "13 TEST LANE",
            "TESTINGTON",
            "TS7 1NG",
        ]
    )


def test_extract_address_block_handles_address_with_ligatures_in_different_fonts(client, caplog):
    # "quick maffs defied" should be on the same line. If address lines are grouped by line, this works correctly.
    # If address lines are grouped by y2, the address is not split up correctly.
    assert extract_address_block(BytesIO(address_with_unusual_coordinates)).raw_address == "\n".join(
        [
            "First line",
            "quick maffs defied",  # note that the ﬀ ligature here has been converted into two f characters
            "SE1 1AA",
        ]
    )


def test_extract_address_block_handles_address_with_different_coordinates(client, caplog):
    # If address lines are grouped by y2 this gets split into too many lines.
    # When grouped by line, it is split correctly into 4 lines.
    assert extract_address_block(BytesIO(address_with_multiple_unusual_coordinates)).raw_address == "\n".join(
        [
            "Recipient SURNAME",
            "My Street,",
            "My Town,",
            "SW1A 1AA",
        ]
    )
    assert "Address extraction different when splitting address by y2 vs by line" in caplog.messages


def test_extract_address_block_handles_address_with_a_large_amount_of_whitespace_in_the_line():
    # The PDF has a large space between the words "My" and "Recipient," on the first line.
    # These should still be considered the same line by PyMuPDF, but this is to check if there are line
    # detection differences between versions which affect us.
    assert extract_address_block(BytesIO(address_with_large_space_in_a_line)).raw_address == "\n".join(
        [
            "My Recipient,",
            "My House,",
            "My Street,",
            "My Town,",
            "SW1A 1AA",
        ]
    )


def test_extract_address_block_when_address_paragraphs_do_not_match_visual_order(client):
    # This test documents a current rare edge case where address extraction doesn't behave as we want due.
    # Visually, the address is ordered "normally" with the postcode on the last line and user name on line 1.
    # In the underlying structure of the PDF, which PyMyPDF uses to split up the address, the order is different.
    # Each address line is its own paragraph, and these are ordered differently from the visual order.
    # The address we extract follows the structure of the PDF, not the visual order.
    assert extract_address_block(BytesIO(address_where_paragraphs_do_not_match_visual_order)).raw_address == "\n".join(
        ["County", "My User", "SW1 1AA", "42 The Parkway", "City"]
    )


def test_add_address_to_precompiled_letter_puts_address_on_page():
    address = "\n".join(
        [
            "Queen Elizabeth,",
            "Buckingham Palace",
            "London",
            "SW1 1AA",
        ]
    )
    ret = add_address_to_precompiled_letter(BytesIO(blank_page), address)
    assert extract_address_block(ret).raw_address == address


@pytest.mark.parametrize(
    "pdf,expected_address",
    [
        pytest.param(
            example_dwp_pdf,
            "MR J DOE13 TEST LANETESTINGTONTS7 1NG",
            id="example_dwp_pdf",
        ),
        pytest.param(
            hackney_sample,
            "se alvindgky n egutnceyshktvrai1 Hillman StreetLondonE8 1DY",
            id="hackney_sample",
        ),
    ],
)
def test_redact_target_bounding_box_redacts_address_block(pdf, expected_address, client):
    address = extract_address_block(BytesIO(pdf))
    raw_address = address.raw_address.replace("\n", "")
    assert raw_address == expected_address
    new_pdf = redact_target_bounding_box(BytesIO(example_dwp_pdf), ADDRESS_BOUNDING_BOX)
    assert extract_address_block(new_pdf).raw_address == ""


def test_redact_address_block_preserves_addresses_elsewhere_on_page():
    address = extract_address_block(BytesIO(repeated_address_block))
    assert address.raw_address != ""  # check something is there before we redact

    new_pdf = redact_target_bounding_box(BytesIO(repeated_address_block), ADDRESS_BOUNDING_BOX)
    assert extract_address_block(new_pdf).raw_address == ""

    doc = pymupdf.open("pdf", new_pdf)
    new_page_text = doc[0].get_text()
    assert address.raw_address in new_page_text


def test_redact_target_bounding_box_only_touches_first_page_when_redacting_address_block():
    address = extract_address_block(BytesIO(address_block_repeated_on_second_page))
    assert address.raw_address != ""  # check something is there before we redact

    doc = pymupdf.open("pdf", address_block_repeated_on_second_page)
    second_page_text = doc[1].get_text()

    new_pdf = redact_target_bounding_box(BytesIO(address_block_repeated_on_second_page), ADDRESS_BOUNDING_BOX)
    assert extract_address_block(new_pdf).raw_address == ""

    doc = pymupdf.open("pdf", new_pdf)
    new_second_page_text = doc[1].get_text()

    assert len(doc) == 2
    assert new_second_page_text == second_page_text


def test_sanitise_file_contents_on_pdf_with_no_resources_on_one_of_the_pages_content_outside_bounds(
    client, auth_header
):
    """
    This tests to make sure that pypdf doesn't raise a KeyError when sanitising a PDF that is missing /Resources
    on one of the pages. Resources should be inferrer from one of the parent/previous pages in this case.

    The PDF under test was provided by one of our services when they encountered the error. Ideally the PDF would
    be valid and return a successful response, but some test that this returns a correct response is at least better
    than this call raising an error/500."""
    response = client.post(
        "/precompiled/sanitise",
        data=no_resources_on_last_page,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.json == {
        "recipient_address": None,
        "page_count": 3,
        "message": "content-outside-printable-area",
        "invalid_pages": [1],
        "file": None,
    }


@pytest.mark.parametrize(
    "orig_filesize, new_filesize, expected_lvl, expected_msg",
    [
        (1_000_000, 1_200_000, None, None),
        (
            1_024_000,
            1_638_400,
            logging.WARNING,
            (
                "template-preview post-sanitise filesize too big: filename=foo.pdf, "
                "orig_size=1000KiB, new_size=1600KiB, pct_bigger=60%"
            ),
        ),
        (
            1_024_000,
            2_150_400,
            logging.ERROR,
            (
                "template-preview post-sanitise filesize too big: filename=foo.pdf, "
                "orig_size=1000KiB, new_size=2100KiB, over max_filesize=2MiB"
            ),
        ),
        (
            1_843_200,
            2_150_400,
            logging.ERROR,
            (
                "template-preview post-sanitise filesize too big: filename=foo.pdf, "
                "orig_size=1800KiB, new_size=2100KiB, over max_filesize=2MiB"
            ),
        ),
    ],
)
def test_warn_if_filesize_has_grown(client, caplog, orig_filesize, new_filesize, expected_lvl, expected_msg):
    with caplog.at_level(logging.INFO):
        _warn_if_filesize_has_grown(orig_filesize=orig_filesize, new_filesize=new_filesize, filename="foo.pdf")

    if not expected_msg:
        assert caplog.records == []
    else:
        assert len(caplog.records) == 1
        assert caplog.records[0].levelno == expected_lvl
        assert caplog.records[0].message == expected_msg


@pytest.mark.parametrize(
    "bbox, expected_result",
    [
        # Inside Notify tag area
        (
            (
                NOTIFY_TAG_BOUNDING_BOX.x0 + 0.5,
                NOTIFY_TAG_BOUNDING_BOX.y0 + 0.5,
                NOTIFY_TAG_BOUNDING_BOX.x1 - 1,
                NOTIFY_TAG_BOUNDING_BOX.y1 - 1,
            ),
            False,
        ),
        # Touches the boundary to the right - No intersect with Notify tag area
        (
            (
                NOTIFY_TAG_BOUNDING_BOX.x1,
                NOTIFY_TAG_BOUNDING_BOX.y1,
                (A4_WIDTH * mm) - 2,
                NOTIFY_TAG_BOUNDING_BOX.y1,
            ),
            True,
        ),
        # overlapping Notify tag area to the right
        (
            (
                NOTIFY_TAG_BOUNDING_BOX.x1 - 5,
                NOTIFY_TAG_BOUNDING_BOX.y0 + 1,
                NOTIFY_TAG_BOUNDING_BOX.x1 + 10,
                NOTIFY_TAG_BOUNDING_BOX.y1 - 1,
            ),
            False,
        ),
        # Completely to the right of Notify tag area
        (
            (
                A4_WIDTH * mm - 10,
                NOTIFY_TAG_BOUNDING_BOX.y0 + 1,
                A4_WIDTH * mm - 1,
                NOTIFY_TAG_BOUNDING_BOX.y1 - 1,
            ),
            True,
        ),
        # Touches the bottom boundary - No intersect with Notify tag area
        (
            (
                NOTIFY_TAG_BOUNDING_BOX.x0,
                NOTIFY_TAG_BOUNDING_BOX.y1,
                NOTIFY_TAG_BOUNDING_BOX.x1,
                NOTIFY_TAG_BOUNDING_BOX.y1 + 10,
            ),
            True,
        ),
        # Overlaps bottom boundary
        (
            (
                NOTIFY_TAG_BOUNDING_BOX.x0 + 1,
                NOTIFY_TAG_BOUNDING_BOX.y1 - 1,
                A4_WIDTH * mm - 1,
                NOTIFY_TAG_BOUNDING_BOX.y1 + 10,
            ),
            False,
        ),
        # Completely below the bottom boundaries
        (
            (
                NOTIFY_TAG_BOUNDING_BOX.x0,
                NOTIFY_TAG_BOUNDING_BOX.y1 + 1,
                A4_WIDTH * mm - 1,
                NOTIFY_TAG_BOUNDING_BOX.y1 + 10,
            ),
            True,
        ),
    ],
    ids=[
        "Inside_tag_area",
        "touches_tag_right_boundary",
        "overlapping_tag_right_boundary",
        "no_intersection_with_tag_right_boundary",
        "touches_tag_bottom_boundary",
        "overlapping_tag_bottom_boundary",
        "no_intersection_with_tag_bottom_boundary",
    ],
)
def test__no_intersect_with_notify_tag_bbox(bbox, expected_result):
    """
    The test cases focus on the main boundaries, x0,y0 and y1 in sets of touching, overlapping and completely beyond
    those boundary tests.
    """
    assert _no_intersect_with_notify_tag_bbox(bbox) is expected_result


@pytest.mark.parametrize(
    "encroaching_character",
    # --- Standard Whitespace & Formatting ---
    [
        pytest.param(" ", id=" "),  # standard space
        pytest.param("\t", id="\t"),  # tab character
        pytest.param("\ntext", id="\ntext"),  # newline character
        pytest.param("\r\ntext", id="\r\ntext"),  # carriage return newline
        pytest.param("\u00a0", id="\u00a0"),  # non-breaking space, (PyMuPDF maps to " ")
        pytest.param("\u00ad", id="\u00ad"),  # soft hyphen (PyMuPDF maps to '-')
        # --- Unsupported Unicode Control Characters (PyMuPDF converts to '·') ---
        pytest.param("\u200b", id="\u200b"),  # zero width space
        pytest.param("\u200c", id="\u200c"),  # zero width non-joiner
        pytest.param("\u200d", id="\u200d"),  # zero width joiner
        pytest.param("\ufeff", id="\ufeff"),  # byte order mark
        pytest.param("\u2060", id="\u2060"),  # word joiner
        pytest.param("\u200e", id="\u200e"),  # left-to-right mark
        pytest.param("\u200f", id="\u200f"),  # right-to-left mark
        pytest.param("\u2800", id="\u2800"),  # braille pattern blank
        pytest.param("\u3000", id="\u3000"),  # ideographic space
    ],
)
def test_check_notify_tag_area_works_for_broad_range_of_characters(encroaching_character):
    # create new document from the test blank_with_address pdf and load into memory
    test_encroachment_file = pymupdf.open(stream=already_has_notify_tag, filetype="PDF")
    page = test_encroachment_file[0]
    # insert an invisible character into the usual Notify tag area

    page.insert_text(
        (NOTIFY_TAG_BOUNDING_BOX.x0 + 5, NOTIFY_TAG_BOUNDING_BOX.y0 + 10),
        encroaching_character,
        fontsize=10,
        fontname="helv",
        render_mode=3,  # makes the text "invisible" ie hidden
    )

    test_encroachment_file_data = BytesIO(test_encroachment_file.tobytes())
    test_encroachment_file.close()

    # It is more straight forward to test that an encroachment is triggered
    assert check_notify_tag_area(test_encroachment_file_data) is not None


@pytest.mark.parametrize(
    "valid_pdf_file",
    [
        pytest.param(valid_letter, id="valid_letter"),
        pytest.param(blank_with_address, id="blank_with_address"),
        pytest.param(address_with_multiple_unusual_coordinates, id="address_with_multiple_unusual_coordinates"),
        pytest.param(address_with_large_space_in_a_line, id="address_with_large_space_in_a_line"),
        pytest.param(content_up_to_boundary_edges, id="content_up_to_boundary_edges"),
        pytest.param(portrait_rotated_page, id="portrait_rotated_page"),
        pytest.param(landscape_oriented_page, id="landscape_oriented_page"),
    ],
)
def test_check_notify_tag_area_returns_no_encroachment_for_valid_pdf_files(valid_pdf_file):
    valid_pdf_file_data = BytesIO(valid_pdf_file)
    assert check_notify_tag_area(valid_pdf_file_data) is None


@pytest.mark.parametrize(
    "text, expected_result_type",
    [
        (NOTIFY_TAG_TEXT, type(None)),  # No encroachment returned
        (" Notify", dict),  # encroachment dict returned
        ("Notify ", dict),  # encroachment dict returned
        ("Not ify", dict),  # encroachment dict returned
        ("SomethinsomethingNotify", dict),  # encroachment dict returned
        ("NotifySomethinsomething", dict),  # encroachment dict returned
    ],
)
def test_check_notify_tag_area_only_exempts_NOTIFY_TAG_TEXT(text, expected_result_type):
    # create new document from the test blank_with_address pdf and load into memory
    test_encroachment_file = pymupdf.open(stream=already_has_notify_tag, filetype="PDF")
    page = test_encroachment_file[0]
    # insert an invisible character into the usual Notify tag area

    page.insert_text(
        (NOTIFY_TAG_BOUNDING_BOX.x0 + 5, NOTIFY_TAG_BOUNDING_BOX.y0 + 10),
        text,
        fontsize=10,
        fontname="helv",
        render_mode=3,
    )

    test_encroachment_file_data = BytesIO(test_encroachment_file.tobytes())
    test_encroachment_file.close()
    result = check_notify_tag_area(test_encroachment_file_data)
    assert isinstance(result, expected_result_type)


@pytest.mark.parametrize(
    "encroaching_character, returned_dict",
    [
        pytest.param(
            " ",
            {
                "char": " ",
                "unicode": "U+0020",
                "origin": (5.0, 10.0),
                "bbox": (5.0, 2.0, 7.7, 12.0),
                "color": "000000",
            },
            id="white space",
        ),
        pytest.param(
            "\u200b",
            {
                "char": "\xb7",
                "unicode": "U+00B7",
                "origin": (5.0, 10.0),
                "bbox": pytest.approx((5.0, 3.7664785385131836, 7.779999732971191, 13.766478538513184)),
                "color": "000000",
            },
            id="zero width space",
        ),
        pytest.param(
            "text",
            {
                "char": "t",
                "unicode": "U+0074",
                "origin": (5.0, 10.0),
                "bbox": pytest.approx((5.0, 3.7664785385131836, 7.779999732971191, 13.766478538513184)),
                "color": "000000",
            },
            id="hidden_text",
        ),
    ],
)
def test_sanitise_precompiled_letter_with_invisible_characters_encroaching_on_notify_tag_area_logging(
    client, auth_header, caplog, encroaching_character, returned_dict
):
    filename = str(uuid.uuid4())
    query_string = "?upload_id=" + filename
    test_encroachment_file = pymupdf.open(stream=already_has_notify_tag, filetype="PDF")
    page = test_encroachment_file[0]

    # insert an invisible character into the usual Notify tag area
    page.insert_text(
        (NOTIFY_TAG_BOUNDING_BOX.x0 + 5, NOTIFY_TAG_BOUNDING_BOX.y0 + 10),
        encroaching_character,
        fontsize=10,
        fontname="helv",
        render_mode=3,
    )

    test_encroachment_file_data = BytesIO(test_encroachment_file.tobytes())
    test_encroachment_file.close()

    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + query_string,
        data=test_encroachment_file_data,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 200

    normalised_logged_message = [
        # origin and bbox coordinates are randomised during the test runs
        re.sub(
            r"'origin': \([^)]*\), 'bbox': \([^)]*\)",
            "'origin': <origin>, 'bbox': <bbox>",
            message,
        )
        for message in caplog.messages
        if message.endswith("encroaching on the Notify tag area.")
        or message.startswith(
            (
                "Begin sanitisation of the NOTIFY_TAG_BOUNDING_BOX",
                "Finished sanitisation of the NOTIFY_TAG_BOUNDING_BOX",
            )
        )
    ]

    message = (
        f"precompiled pdf:({filename}) has character:"
        "({"
        f"'char': {returned_dict['char']!r}, "
        f"'unicode': {returned_dict['unicode']!r}, "
        f"'origin': <origin>, "
        f"'bbox': <bbox>, "
        f"'color': {returned_dict['color']!r}"
        "}), "
        "encroaching on the Notify tag area."
    )

    assert len(normalised_logged_message) == 3
    assert message == normalised_logged_message[0]


@pytest.mark.parametrize(
    "text, render_mode, notify_tag_check",
    [
        ("x", 3, False),  # The presence of the X causes is_notify_tag_present to fail
        (" ", 3, True),
        ("\u200b", 3, False),  # The presence of the \u200b causes is_notify_tag_present to fail
    ],
)
def test_sanitisation_of_notify_tag_bounding_box(text, render_mode, notify_tag_check):
    test_encroachment_file = pymupdf.open(stream=example_dwp_pdf, filetype="PDF")
    page = test_encroachment_file[0]

    # insert an invisible character into the usual Notify tag area
    page.insert_text(
        (NOTIFY_TAG_BOUNDING_BOX.x0 + 5, NOTIFY_TAG_BOUNDING_BOX.y0 + 10),
        text,
        fontsize=10,
        fontname="helv",
        render_mode=render_mode,
    )

    test_encroachment_file_data = BytesIO(test_encroachment_file.tobytes())
    test_encroachment_file.close()

    assert check_notify_tag_area(test_encroachment_file_data) is not None
    redacted_file_data = redact_target_bounding_box(test_encroachment_file_data, NOTIFY_TAG_BOUNDING_BOX)
    assert check_notify_tag_area(redacted_file_data) is None


def test_notify_tag_encroachment_fix(client, auth_header, mocker, caplog):
    filename = str(uuid.uuid4())
    query_string = "?upload_id=" + filename
    test_encroachment_file = pymupdf.open(stream=notify_encroachment_in_notify_tag_bounding_box, filetype="PDF")

    test_encroachment_file_data = BytesIO(test_encroachment_file.tobytes())
    test_encroachment_file.close()

    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + query_string,
        data=test_encroachment_file_data,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 200
    notify_tag_encroachment_error_messages = [
        message
        for message in caplog.messages
        if message.endswith("encroaching on the Notify tag area.")
        or message.startswith(
            (
                "Begin sanitisation of the NOTIFY_TAG_BOUNDING_BOX",
                "Finished sanitisation of the NOTIFY_TAG_BOUNDING_BOX",
            )
        )
    ]

    assert (
        f"precompiled pdf:({filename}) has character:"
        "({"
        f"'char': ' ', "
        f"'unicode': 'U+0020', "
        f"'origin': (5.0, 10.0), "
        f"'bbox': (5.0, -0.75, 7.78000020980835, 12.989999771118164), "
        f"'color': '000000'"
        "}), "
        "encroaching on the Notify tag area."
    ) == notify_tag_encroachment_error_messages[0]
    assert (
        f"Begin sanitisation of the NOTIFY_TAG_BOUNDING_BOX to fix encroachment on precompiled pdf:({filename})"
    ) == notify_tag_encroachment_error_messages[1]
    assert notify_tag_encroachment_error_messages[2].startswith("Finished sanitisation of the NOTIFY_TAG_BOUNDING_BOX")


def test_notify_tag_encroachment_fix_redacts_notify_tag_bbox_for_coordinates_that_triggered_incident(
    client, auth_header, mocker, caplog
):
    # This test is on a PDF that replicates the same encroachment that caused a DVLA incident, the coordinates are
    # outside the NOTIFY_TAG_BOUNDING_BOX which means the encroaching text is not being redacted at this time, but the
    # NOTIFY_TAG_BOUNDING_BOX will be redacted. Another iteration of the fix will expand beyond the
    # NOTIFY_TAG_BOUNDING_BOX and redact the encroaching text. The OSG area being redacted has to be redacted in
    # small increments as more and more letters will be affected with each expansion.

    filename = str(uuid.uuid4())
    query_string = "?upload_id=" + filename
    test_encroachment_file = pymupdf.open(stream=notify_tag_encroachment_outside_notify_tag_bbox, filetype="PDF")

    test_encroachment_file_data = BytesIO(test_encroachment_file.tobytes())
    test_encroachment_file.close()

    response = client.post(
        url_for("precompiled_blueprint.sanitise_precompiled_letter") + query_string,
        data=test_encroachment_file_data,
        headers={"Content-type": "application/json", **auth_header},
    )

    assert response.status_code == 200
    notify_tag_encroachment_error_messages = [
        message
        for message in caplog.messages
        if message.endswith("encroaching on the Notify tag area.")
        or message.startswith(
            (
                "Begin sanitisation of the NOTIFY_TAG_BOUNDING_BOX",
                "Finished sanitisation of the NOTIFY_TAG_BOUNDING_BOX",
            )
        )
    ]

    assert (
        f"precompiled pdf:({filename}) has character:"
        "({"
        f"'char': 'F', "
        f"'unicode': 'U+0046', "
        f"'origin': (42.599998474121094, 10.44000244140625), "
        f"'bbox': (42.599998474121094, -0.8474979400634766, 49.015499114990234, 13.57950210571289), "
        f"'color': 'FFFFFF'"
        "}), "
        "encroaching on the Notify tag area."
    ) == notify_tag_encroachment_error_messages[0]
    assert (
        f"Begin sanitisation of the NOTIFY_TAG_BOUNDING_BOX to fix encroachment on precompiled pdf:({filename})"
    ) == notify_tag_encroachment_error_messages[1]
    assert notify_tag_encroachment_error_messages[2].startswith("Finished sanitisation of the NOTIFY_TAG_BOUNDING_BOX")
